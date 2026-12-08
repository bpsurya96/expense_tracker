"""Structured OCR result models preserving page numbers and text bounding boxes."""

from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field


class OCRLine(BaseModel):
    text: str
    confidence: float = 0.0
    bbox: Optional[List[List[float]]] = None  # [[x1,y1], [x2,y2], [x3,y3], [x4,y4]]
    x_min: Optional[float] = None
    y_min: Optional[float] = None
    x_max: Optional[float] = None
    y_max: Optional[float] = None


class OCRPageResult(BaseModel):
    page_number: int
    source_path: Optional[str] = None
    text: str = ""
    avg_confidence: float = 0.0
    lines: List[OCRLine] = Field(default_factory=list)
    rotation_ccw: int = 0
    error: Optional[str] = None


class OCRResult(BaseModel):
    ok: bool
    status: str = "Unavailable"  # Ready, Disabled, Unavailable, Empty, Error
    engine: str = "paddleocr"
    model_name: str = ""
    device: str = "cpu"
    pages: List[OCRPageResult] = Field(default_factory=list)
    full_text: str = ""
    avg_confidence: float = 0.0
    elapsed_ms: int = 0
    error: Optional[str] = None

    def has_usable_text(self, min_chars: int = 20) -> bool:
        return self.ok and len((self.full_text or "").strip()) >= min_chars
