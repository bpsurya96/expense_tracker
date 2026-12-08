"""
Standalone PaddleOCR 3.x Worker CLI
Executed INSIDE the isolated `.venv-ocr` Python environment via subprocess:
    .venv-ocr/bin/python -m backend.ocr.worker_cli --health
    .venv-ocr/bin/python -m backend.ocr.worker_cli --images page1.jpg page2.jpg --device cpu --model PP-OCRv6_small

Never imported directly by the main backend process so main `.venv` requires zero Paddle dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple

# Prevent PaddlePaddle 3.3.x CPU oneDNN PIR crash & slow remote model-hoster checks
os.environ.setdefault("FLAGS_use_mkldnn", "0")
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")


def _init_paddle_ocr(device: str, model_name: str) -> Tuple[Any, str, str]:
    """
    Initialize PaddleOCR 3.x with CPU default (`enable_mkldnn=False` to avoid PIR oneDNN bug)
    and configurable PP-OCRv6 small / PP-OCRv5 mobile tier.
    """
    from paddleocr import PaddleOCR

    dev = "gpu" if device == "gpu" else "cpu"
    want_v6 = "v6" in (model_name or "").lower()
    want_v5 = "v5" in (model_name or "").lower()
    want_mobile = "small" in (model_name or "").lower() or "mobile" in (model_name or "").lower()
    cpu_safe_flags: Dict[str, Any] = {"enable_mkldnn": False} if dev == "cpu" else {}

    # Candidate configurations ordered from requested tier -> lightweight mobile -> safe default
    attempts: List[Tuple[str, Dict[str, Any]]] = []
    if want_v6:
        attempts.append((
            "PP-OCRv6_small",
            {
                "ocr_version": "PP-OCRv6",
                "use_doc_orientation_classify": False,
                "use_doc_unwarping": False,
                "use_textline_orientation": False,
                "device": dev,
                **cpu_safe_flags,
            },
        ))
    if want_mobile or want_v5 or want_v6:
        attempts.append((
            "PP-OCRv5_mobile",
            {
                "text_detection_model_name": "PP-OCRv5_mobile_det",
                "text_recognition_model_name": "PP-OCRv5_mobile_rec",
                "use_doc_orientation_classify": False,
                "use_doc_unwarping": False,
                "use_textline_orientation": False,
                "device": dev,
                **cpu_safe_flags,
            },
        ))
        attempts.append((
            "PP-OCRv5",
            {
                "ocr_version": "PP-OCRv5",
                "use_doc_orientation_classify": False,
                "use_doc_unwarping": False,
                "use_textline_orientation": False,
                "device": dev,
                **cpu_safe_flags,
            },
        ))

    attempts.append((
        model_name or "default",
        {
            "use_doc_orientation_classify": False,
            "use_doc_unwarping": False,
            "use_textline_orientation": False,
            "device": dev,
            **cpu_safe_flags,
        },
    ))
    attempts.append(("default", {"lang": "en", "device": dev, **cpu_safe_flags}))

    last_err: Optional[Exception] = None
    for resolved_label, kwargs in attempts:
        try:
            instance = PaddleOCR(**kwargs)
            return instance, resolved_label, dev
        except Exception as exc:
            last_err = exc
            continue
    raise RuntimeError(f"Failed to initialize PaddleOCR: {last_err}")


def _extract_lines_from_paddle_output(raw_res: Any) -> List[Dict[str, Any]]:
    """
    Normalize both PaddleOCR 3.x `predict()` dict-like results and legacy 2.x list results
    into [{text, confidence, bbox, x_min, y_min, x_max, y_max}].
    """
    lines: List[Dict[str, Any]] = []
    if not raw_res:
        return lines

    def _add_line(txt: str, conf: float, poly: Any) -> None:
        clean_txt = str(txt or "").strip()
        if not clean_txt:
            return
        bbox_pts: Optional[List[List[float]]] = None
        xs: List[float] = []
        ys: List[float] = []
        try:
            if poly is not None:
                pts = poly.tolist() if hasattr(poly, "tolist") else list(poly)
                parsed_pts = []
                for pt in pts:
                    if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        fx, fy = float(pt[0]), float(pt[1])
                        parsed_pts.append([round(fx, 1), round(fy, 1)])
                        xs.append(fx)
                        ys.append(fy)
                if parsed_pts:
                    bbox_pts = parsed_pts
        except Exception:
            bbox_pts = None

        lines.append({
            "text": clean_txt,
            "confidence": round(float(conf or 0.0), 4),
            "bbox": bbox_pts,
            "x_min": round(min(xs), 1) if xs else None,
            "y_min": round(min(ys), 1) if ys else None,
            "x_max": round(max(xs), 1) if xs else None,
            "y_max": round(max(ys), 1) if ys else None,
        })

    # PaddleOCR 3.x predict() returns list of Result objects / dicts with rec_texts, rec_scores, rec_polys/dt_polys
    if isinstance(raw_res, list):
        for page_item in raw_res:
            data = None
            if isinstance(page_item, dict):
                data = page_item.get("res", page_item)
            elif hasattr(page_item, "json") and isinstance(getattr(page_item, "json", None), dict):
                data = page_item.json.get("res", page_item.json)
            elif hasattr(page_item, "get"):
                data = page_item

            if isinstance(data, dict) and "rec_texts" in data:
                texts = data.get("rec_texts") or []
                scores = data.get("rec_scores") or []
                polys = data.get("rec_polys") or data.get("dt_polys") or []
                for idx, txt in enumerate(texts):
                    conf = scores[idx] if idx < len(scores) else 0.0
                    poly = polys[idx] if idx < len(polys) else None
                    _add_line(txt, conf, poly)
            elif isinstance(page_item, list):
                # Legacy 2.x nested list: [[[box, (text, conf)], ...]]
                for entry in page_item:
                    if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                        poly = entry[0]
                        txt_pair = entry[1]
                        if isinstance(txt_pair, (list, tuple)) and len(txt_pair) >= 2:
                            _add_line(txt_pair[0], txt_pair[1], poly)
    return lines


def _format_lines_preserving_layout(lines: List[Dict[str, Any]]) -> str:
    """
    Reconstruct horizontal receipt rows from OCR bounding boxes, compensating for
    mild camera tilt so item descriptions, quantities, rates, and amounts stay on the same line.
    """
    if not lines:
        return ""

    indexed: List[Tuple[int, Dict[str, Any]]] = list(enumerate(lines))
    with_coords = [
        (idx, l)
        for idx, l in indexed
        if l.get("x_min") is not None and l.get("y_min") is not None and l.get("x_max") is not None and l.get("y_max") is not None
    ]
    if len(with_coords) < 2:
        return "\n".join(str(l.get("text") or "").strip() for l in lines if str(l.get("text") or "").strip())

    # Estimate mild global tilt slope (dy/dx) from wide single-line bounding boxes
    slopes: List[float] = []
    heights: List[float] = []
    for _, l in with_coords:
        heights.append(max(4.0, float(l["y_max"]) - float(l["y_min"])))
        bbox = l.get("bbox")
        if isinstance(bbox, list) and len(bbox) >= 2:
            dx = float(bbox[1][0]) - float(bbox[0][0])
            dy = float(bbox[1][1]) - float(bbox[0][1])
            if dx >= 40.0:
                slopes.append(max(-0.35, min(0.35, dy / dx)))

    slopes.sort()
    heights.sort()
    median_slope = slopes[len(slopes) // 2] if slopes else 0.0
    median_height = heights[len(heights) // 2] if heights else 20.0
    row_tol = max(8.0, 0.55 * median_height)

    aligned: List[Tuple[float, float, int, Dict[str, Any]]] = []
    for idx, l in indexed:
        if l.get("x_min") is not None and l.get("y_min") is not None:
            xc = 0.5 * (float(l["x_min"]) + float(l["x_max"]))
            yc = 0.5 * (float(l["y_min"]) + float(l["y_max"]))
            y_aligned = yc - median_slope * xc
            aligned.append((y_aligned, float(l["x_min"]), idx, l))
        else:
            # Fallback if a box lacks geometry
            last_y = aligned[-1][0] + row_tol * 2 if aligned else 0.0
            aligned.append((last_y, 0.0, idx, l))

    aligned.sort(key=lambda t: (t[0], t[1], t[2]))

    rows: List[Tuple[float, List[Tuple[float, str]]]] = []
    for y_al, x_min, _, l in aligned:
        txt = str(l.get("text") or "").strip()
        if not txt:
            continue
        if rows and abs(y_al - rows[-1][0]) <= row_tol:
            row_list = rows[-1][1]
            # Update running average y for stability
            new_y = (rows[-1][0] * len(row_list) + y_al) / (len(row_list) + 1)
            row_list.append((x_min, txt))
            rows[-1] = (new_y, row_list)
        else:
            rows.append((y_al, [(x_min, txt)]))

    formatted_rows = []
    for _, row_items in rows:
        row_items.sort(key=lambda it: it[0])
        formatted_rows.append("  ".join(txt for _, txt in row_items))
    return "\n".join(formatted_rows).strip()


def run_health_check(device: str, model_name: str) -> Dict[str, Any]:
    try:
        import paddle
        import paddleocr
    except Exception as exc:
        return {
            "ok": False,
            "status": "Unavailable",
            "error": f"PaddleOCR import failed: {exc}",
            "paddle_version": None,
            "paddleocr_version": None,
        }

    return {
        "ok": True,
        "status": "Ready",
        "paddle_version": getattr(paddle, "__version__", "unknown"),
        "paddleocr_version": getattr(paddleocr, "__version__", "unknown"),
        "device": device,
        "configured_model": model_name,
    }


def _measure_box_orientation(lines: List[Dict[str, Any]]) -> Tuple[int, int, float]:
    """Return (vertical_boxes, horizontal_boxes, avg_confidence) from extracted OCR lines."""
    vert = 0
    horiz = 0
    confs: List[float] = []
    for ln in lines:
        c = float(ln.get("confidence") or 0.0)
        if c > 0:
            confs.append(c)
        if len(str(ln.get("text") or "").strip()) < 2:
            continue
        x_min, y_min = ln.get("x_min"), ln.get("y_min")
        x_max, y_max = ln.get("x_max"), ln.get("y_max")
        if None in (x_min, y_min, x_max, y_max):
            continue
        dx = float(x_max) - float(x_min)
        dy = float(y_max) - float(y_min)
        if dy > 1.3 * max(1.0, dx):
            vert += 1
        elif dx > 1.3 * max(1.0, dy):
            horiz += 1
    avg_conf = round(sum(confs) / len(confs), 4) if confs else 0.0
    return vert, horiz, avg_conf


def _run_paddle_single(ocr: Any, img_path: str) -> Tuple[List[Dict[str, Any]], int, int, float]:
    if hasattr(ocr, "predict"):
        raw = ocr.predict(img_path)
    else:
        raw = ocr.ocr(img_path)
    lines = _extract_lines_from_paddle_output(raw)
    vert, horiz, avg_conf = _measure_box_orientation(lines)
    return lines, vert, horiz, avg_conf


def _detect_and_orient_page(
    ocr: Any,
    img_path: str,
) -> Tuple[List[Dict[str, Any]], float, int]:
    """
    Run OCR on a receipt image and automatically recover 90/180/270 rotation
    when bounding boxes are vertical or upside-down confidence is low.
    """
    lines, vert, horiz, avg_conf = _run_paddle_single(ocr, img_path)
    best_lines = lines
    best_conf = avg_conf
    best_rot = 0

    candidate_angles: List[int] = []
    if vert > horiz and vert >= 3:
        candidate_angles = [90, 270]
    elif horiz >= vert and len(lines) >= 4 and 0.0 < avg_conf < 0.85:
        candidate_angles = [180]

    if candidate_angles:
        try:
            from PIL import Image

            with tempfile.TemporaryDirectory() as tmp_dir:
                with Image.open(img_path) as src_img:
                    for deg in candidate_angles:
                        rot_path = os.path.join(tmp_dir, f"rot_{deg}.jpg")
                        src_img.rotate(deg, expand=True).convert("RGB").save(rot_path, format="JPEG", quality=90)
                        c_lines, c_vert, c_horiz, c_conf = _run_paddle_single(ocr, rot_path)
                        if deg in (90, 270):
                            better_upright = c_horiz >= c_vert and len(c_lines) >= max(2, int(len(lines) * 0.6))
                            if better_upright and (
                                best_rot == 0 or c_conf > best_conf or (abs(c_conf - best_conf) < 0.02 and len(c_lines) > len(best_lines))
                            ):
                                best_lines, best_conf, best_rot = c_lines, c_conf, deg
                        elif deg == 180:
                            if c_conf > best_conf + 0.05 and len(c_lines) >= int(len(lines) * 0.7):
                                best_lines, best_conf, best_rot = c_lines, c_conf, deg
        except Exception:
            pass

    return best_lines, best_conf, best_rot


def run_ocr(image_paths: List[str], device: str, model_name: str) -> Dict[str, Any]:
    t0 = time.time()
    try:
        ocr, resolved_model, resolved_device = _init_paddle_ocr(device, model_name)
    except Exception as exc:
        return {
            "ok": False,
            "status": "Error",
            "engine": "paddleocr",
            "model_name": model_name,
            "device": device,
            "pages": [],
            "full_text": "",
            "avg_confidence": 0.0,
            "elapsed_ms": int((time.time() - t0) * 1000),
            "error": str(exc),
        }

    pages: List[Dict[str, Any]] = []
    all_texts: List[str] = []
    confidences: List[float] = []

    for page_num, img_path in enumerate(image_paths, 1):
        if not os.path.isfile(img_path):
            pages.append({
                "page_number": page_num,
                "source_path": img_path,
                "text": "",
                "avg_confidence": 0.0,
                "lines": [],
                "rotation_ccw": 0,
                "error": f"Image file not found: {img_path}",
            })
            continue
        try:
            lines, avg_conf, rotation_ccw = _detect_and_orient_page(ocr, img_path)
            page_text = _format_lines_preserving_layout(lines)
            page_confs = [l["confidence"] for l in lines if l["confidence"] > 0]
            confidences.extend(page_confs)
            if page_text:
                all_texts.append(f"[Page {page_num}]\n{page_text}" if len(image_paths) > 1 else page_text)
            pages.append({
                "page_number": page_num,
                "source_path": img_path,
                "text": page_text,
                "avg_confidence": avg_conf,
                "lines": lines,
                "rotation_ccw": rotation_ccw,
                "error": None,
            })
        except Exception as exc:
            pages.append({
                "page_number": page_num,
                "source_path": img_path,
                "text": "",
                "avg_confidence": 0.0,
                "lines": [],
                "rotation_ccw": 0,
                "error": str(exc),
            })

    full_text = "\n\n".join(all_texts).strip()
    overall_conf = round(sum(confidences) / len(confidences), 4) if confidences else 0.0
    page_errors = [p["error"] for p in pages if p.get("error")]
    if full_text:
        status = "Ready"
        err_msg = None
    elif page_errors:
        status = "Error"
        err_msg = "; ".join(page_errors[:2])
    else:
        status = "Empty"
        err_msg = "PaddleOCR extracted no text from the provided image(s)."
    return {
        "ok": bool(full_text),
        "status": status,
        "engine": "paddleocr",
        "model_name": resolved_model,
        "device": resolved_device,
        "pages": pages,
        "full_text": full_text,
        "avg_confidence": overall_conf,
        "elapsed_ms": int((time.time() - t0) * 1000),
        "error": err_msg,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated PaddleOCR worker CLI")
    parser.add_argument("--health", action="store_true")
    parser.add_argument("--images", nargs="*", default=[])
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--model", default="PP-OCRv6_small")
    args = parser.parse_args(argv)

    if args.health:
        out = run_health_check(args.device, args.model)
    else:
        out = run_ocr(args.images, args.device, args.model)
    sys.stdout.write(json.dumps(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
