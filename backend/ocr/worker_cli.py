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
import time
from typing import Any, Dict, List, Optional, Tuple


def _init_paddle_ocr(device: str, model_name: str) -> Tuple[Any, str, str]:
    """
    Initialize PaddleOCR 3.x with CPU default and configurable PP-OCRv6 small / mobile tier.
    Falls back cleanly across PaddleOCR 3.x parameter variants if a specific tier is unsupported.
    """
    from paddleocr import PaddleOCR

    dev = "gpu" if device == "gpu" else "cpu"
    want_v6 = "v6" in (model_name or "").lower()
    want_v5 = "v5" in (model_name or "").lower()

    # Candidate configurations ordered from requested tier -> safe default
    attempts: List[Tuple[str, Dict[str, Any]]] = []
    if want_v6:
        attempts.append((
            "PP-OCRv6_small",
            {"ocr_version": "PP-OCRv6", "use_doc_orientation_classify": False, "use_doc_unwarping": False, "use_textline_orientation": False, "device": dev},
        ))
        attempts.append((
            "PP-OCRv6",
            {"ocr_version": "PP-OCRv6", "device": dev},
        ))
    if want_v5 or want_v6:
        attempts.append((
            "PP-OCRv5_mobile",
            {"ocr_version": "PP-OCRv5", "use_doc_orientation_classify": False, "use_doc_unwarping": False, "use_textline_orientation": False, "device": dev},
        ))

    attempts.append((
        model_name or "default",
        {"use_doc_orientation_classify": False, "use_doc_unwarping": False, "use_textline_orientation": False, "device": dev},
    ))
    attempts.append(("default", {"lang": "en"}))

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
                "error": f"Image file not found: {img_path}",
            })
            continue
        try:
            if hasattr(ocr, "predict"):
                raw = ocr.predict(img_path)
            else:
                raw = ocr.ocr(img_path)
            lines = _extract_lines_from_paddle_output(raw)
            page_text = "\n".join(l["text"] for l in lines).strip()
            page_confs = [l["confidence"] for l in lines if l["confidence"] > 0]
            avg_conf = round(sum(page_confs) / len(page_confs), 4) if page_confs else 0.0
            confidences.extend(page_confs)
            if page_text:
                all_texts.append(f"[Page {page_num}]\n{page_text}" if len(image_paths) > 1 else page_text)
            pages.append({
                "page_number": page_num,
                "source_path": img_path,
                "text": page_text,
                "avg_confidence": avg_conf,
                "lines": lines,
                "error": None,
            })
        except Exception as exc:
            pages.append({
                "page_number": page_num,
                "source_path": img_path,
                "text": "",
                "avg_confidence": 0.0,
                "lines": [],
                "error": str(exc),
            })

    full_text = "\n\n".join(all_texts).strip()
    overall_conf = round(sum(confidences) / len(confidences), 4) if confidences else 0.0
    status = "Ready" if full_text else "Empty"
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
        "error": None if full_text else "PaddleOCR extracted no text from the provided image(s).",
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
