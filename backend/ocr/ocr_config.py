"""Configuration for the optional isolated PaddleOCR service."""

from dataclasses import dataclass
from pathlib import Path

from backend.core.config import settings


@dataclass(frozen=True)
class OCRConfig:
    enabled: bool
    device: str
    model_name: str
    python_path: Path
    timeout_seconds: float
    max_pages: int
    max_image_dimension: int

    def is_env_available(self) -> bool:
        return self.python_path.exists() and self.python_path.is_file()


def get_ocr_config() -> OCRConfig:
    raw_py = Path(settings.OCR_PYTHON_PATH)
    if not raw_py.is_absolute():
        raw_py = (settings.REPO_ROOT / raw_py).resolve()
    device = (settings.OCR_DEVICE or "cpu").strip().lower()
    if device not in ("cpu", "gpu"):
        device = "cpu"
    return OCRConfig(
        enabled=bool(settings.ENABLE_PADDLEOCR),
        device=device,
        model_name=(settings.OCR_MODEL_NAME or "PP-OCRv6_small").strip(),
        python_path=raw_py,
        timeout_seconds=float(settings.OCR_TIMEOUT_SECONDS or 45.0),
        max_pages=int(settings.RECEIPT_MAX_PAGES or 6),
        max_image_dimension=int(settings.RECEIPT_MAX_IMAGE_DIMENSION or 1280),
    )
