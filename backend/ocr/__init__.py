"""
Optional PaddleOCR integration package.
Runs OCR in an isolated Python virtual environment so main backend dependencies stay lightweight.
"""

from backend.ocr.ocr_config import OCRConfig, get_ocr_config
from backend.ocr.ocr_result import OCRLine, OCRPageResult, OCRResult
from backend.ocr.ocr_service import OCRService, shared_ocr_service

__all__ = [
    "OCRConfig",
    "get_ocr_config",
    "OCRLine",
    "OCRPageResult",
    "OCRResult",
    "OCRService",
    "shared_ocr_service",
]
