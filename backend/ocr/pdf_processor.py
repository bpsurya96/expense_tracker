"""
PDF & Image Page Processor for Receipt Media
Renders PDF pages to images within configured page limits and extracts embedded PDF text.
Supports JPEG, PNG, WebP, and multipage PDFs.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from PIL import Image, ImageOps


def detect_media_format(filename: str, content: bytes, mime_type: Optional[str] = None) -> str:
    """Identify receipt media format ('jpeg', 'png', 'webp', or 'pdf') using magic bytes + metadata."""
    head = content[:16]
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"

    ext = Path(filename or "").suffix.lower()
    if ext == ".pdf" or (mime_type and "pdf" in mime_type.lower()):
        return "pdf"
    if ext == ".png" or (mime_type and "png" in mime_type.lower()):
        return "png"
    if ext == ".webp" or (mime_type and "webp" in mime_type.lower()):
        return "webp"
    if ext in (".jpg", ".jpeg") or (mime_type and ("jpeg" in mime_type.lower() or "jpg" in mime_type.lower())):
        return "jpeg"
    raise ValueError(
        f"Unsupported file format '{ext or filename}'. Supported formats: JPEG, PNG, WebP, PDF."
    )


def render_pdf_bytes_to_pages(
    pdf_bytes: bytes,
    work_dir: Path,
    file_index: int = 1,
    max_pdf_pages: int = 6,
    max_dimension: int = 1280,
) -> Dict[str, Any]:
    """
    Extract embedded PDF text and render PDF pages as JPEG images page by page
    within `max_pdf_pages`.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    rendered_paths: List[str] = []
    page_texts: List[Dict[str, Any]] = []
    total_pages = 0
    truncated = False

    try:
        import fitz  # PyMuPDF

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        try:
            total_pages = len(doc)
            page_count = min(total_pages, max_pdf_pages)
            truncated = total_pages > max_pdf_pages
            for p_idx in range(page_count):
                page = doc[p_idx]
                txt = (page.get_text("text") or "").strip()
                if txt:
                    page_texts.append({"page_number": p_idx + 1, "text": txt})
                pix = page.get_pixmap(dpi=160)
                img_bytes = pix.tobytes("png")
                out_path = work_dir / f"pdf_{file_index}_p{p_idx + 1}.jpg"
                with Image.open(io.BytesIO(img_bytes)) as img:
                    rgb = img.convert("RGB")
                    rgb.thumbnail((max_dimension, max_dimension))
                    rgb.save(str(out_path), format="JPEG", quality=88)
                rendered_paths.append(str(out_path))
        finally:
            doc.close()

        combined = "\n\n".join(
            f"[Page {p['page_number']}]\n{p['text']}" for p in page_texts
        ).strip()
        return {
            "page_image_paths": rendered_paths,
            "page_texts": page_texts,
            "combined_text": combined,
            "total_pages": total_pages,
            "processed_pages": len(rendered_paths),
            "truncated": truncated,
        }
    except ImportError:
        pass

    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes))
        total_pages = len(reader.pages)
        page_count = min(total_pages, max_pdf_pages)
        truncated = total_pages > max_pdf_pages
        for p_idx in range(page_count):
            txt = (reader.pages[p_idx].extract_text() or "").strip()
            if txt:
                page_texts.append({"page_number": p_idx + 1, "text": txt})
        combined = "\n\n".join(
            f"[Page {p['page_number']}]\n{p['text']}" for p in page_texts
        ).strip()
        return {
            "page_image_paths": rendered_paths,
            "page_texts": page_texts,
            "combined_text": combined,
            "total_pages": total_pages,
            "processed_pages": page_count,
            "truncated": truncated,
        }
    except Exception as exc:
        raise ValueError(f"Could not read PDF receipt: {exc}")


def normalize_image_for_processing(
    image_bytes: bytes,
    out_path: Path,
    max_dimension: int = 1280,
) -> Path:
    """Validate, EXIF-transpose, resize within max_dimension, and save as clean RGB JPEG."""
    try:
        with Image.open(io.BytesIO(image_bytes)) as raw_img:
            transposed = ImageOps.exif_transpose(raw_img)
            rgb_img = transposed.convert("RGB")
            rgb_img.thumbnail((max_dimension, max_dimension))
            rgb_img.save(str(out_path), format="JPEG", quality=88)
        return out_path
    except Exception as exc:
        raise ValueError(f"Unreadable or corrupted image file: {exc}")


def rotate_image_in_place(image_path: Path, rotation_ccw: int) -> None:
    """Rotate a working receipt JPEG in-place by 90/180/270 degrees counter-clockwise."""
    deg = int(rotation_ccw or 0) % 360
    if deg not in (90, 180, 270) or not image_path.is_file():
        return
    with Image.open(image_path) as raw_img:
        rotated = raw_img.rotate(deg, expand=True).convert("RGB")
        rotated.save(str(image_path), format="JPEG", quality=90)
