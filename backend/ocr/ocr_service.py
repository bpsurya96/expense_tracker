"""
Optional PaddleOCR Service Wrapper
Invokes the separate OCR Python virtual environment via subprocess JSON IPC.
Never requires PaddleOCR/PaddlePaddle in the main backend Python environment.
Falls back gracefully when disabled or unavailable so Vision AI continues working.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.core.config import settings
from backend.ocr.ocr_config import OCRConfig, get_ocr_config
from backend.ocr.ocr_result import OCRResult
from backend.ocr.pdf_processor import detect_media_format, normalize_image_for_processing, render_pdf_bytes_to_pages


class OCRService:
    def __init__(self, config: Optional[OCRConfig] = None):
        self._explicit_config = config

    @property
    def config(self) -> OCRConfig:
        return self._explicit_config or get_ocr_config()

    def check_health(self) -> Dict[str, Any]:
        cfg = self.config
        if not cfg.enabled:
            return {
                "enabled": False,
                "available": False,
                "status": "Disabled",
                "device": cfg.device,
                "model_name": cfg.model_name,
                "python_path": str(cfg.python_path),
                "message": "PaddleOCR is disabled in settings.",
                "setup_command": "./scripts/setup_ocr_env.sh",
            }
        if not cfg.is_env_available():
            return {
                "enabled": True,
                "available": False,
                "status": "OCR environment unavailable",
                "device": cfg.device,
                "model_name": cfg.model_name,
                "python_path": str(cfg.python_path),
                "message": f"Separate OCR Python environment not found at {cfg.python_path}.",
                "setup_command": "./scripts/setup_ocr_env.sh",
            }
        try:
            proc = subprocess.run(
                [
                    str(cfg.python_path),
                    "-m",
                    "backend.ocr.worker_cli",
                    "--health",
                    "--device",
                    cfg.device,
                    "--model",
                    cfg.model_name,
                ],
                cwd=str(settings.REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=min(cfg.timeout_seconds, 15.0),
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return {
                    "enabled": True,
                    "available": False,
                    "status": "Error",
                    "device": cfg.device,
                    "model_name": cfg.model_name,
                    "python_path": str(cfg.python_path),
                    "message": (proc.stderr or proc.stdout or "OCR health check failed").strip()[:400],
                    "setup_command": "./scripts/setup_ocr_env.sh",
                }
            data = json.loads(proc.stdout.strip().splitlines()[-1])
            return {
                "enabled": True,
                "available": bool(data.get("ok")),
                "status": data.get("status") or ("Ready" if data.get("ok") else "Error"),
                "device": cfg.device,
                "model_name": cfg.model_name,
                "python_path": str(cfg.python_path),
                "paddle_version": data.get("paddle_version"),
                "paddleocr_version": data.get("paddleocr_version"),
                "message": data.get("error") or "PaddleOCR environment is ready.",
                "setup_command": None if data.get("ok") else "./scripts/setup_ocr_env.sh",
            }
        except Exception as exc:
            return {
                "enabled": True,
                "available": False,
                "status": "Error",
                "device": cfg.device,
                "model_name": cfg.model_name,
                "python_path": str(cfg.python_path),
                "message": str(exc),
                "setup_command": "./scripts/setup_ocr_env.sh",
            }

    def extract_text_from_images(self, image_paths: List[str]) -> OCRResult:
        cfg = self.config
        if not cfg.enabled:
            return OCRResult(
                ok=False,
                status="Disabled",
                model_name=cfg.model_name,
                device=cfg.device,
                error="PaddleOCR is disabled.",
            )
        valid_paths = [p for p in image_paths if p and Path(p).is_file()]
        if not valid_paths:
            return OCRResult(
                ok=False,
                status="Error",
                model_name=cfg.model_name,
                device=cfg.device,
                error="No readable receipt images provided for OCR.",
            )
        if not cfg.is_env_available():
            return OCRResult(
                ok=False,
                status="Unavailable",
                model_name=cfg.model_name,
                device=cfg.device,
                error=f"Separate OCR Python environment not found at {cfg.python_path}.",
            )

        try:
            proc = subprocess.run(
                [
                    str(cfg.python_path),
                    "-m",
                    "backend.ocr.worker_cli",
                    "--device",
                    cfg.device,
                    "--model",
                    cfg.model_name,
                    "--images",
                    *valid_paths,
                ],
                cwd=str(settings.REPO_ROOT),
                capture_output=True,
                text=True,
                timeout=cfg.timeout_seconds,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return OCRResult(
                    ok=False,
                    status="Error",
                    model_name=cfg.model_name,
                    device=cfg.device,
                    error=(proc.stderr or proc.stdout or f"OCR worker exited with code {proc.returncode}").strip()[:500],
                )
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            return OCRResult.model_validate(payload)
        except subprocess.TimeoutExpired:
            return OCRResult(
                ok=False,
                status="Error",
                model_name=cfg.model_name,
                device=cfg.device,
                error=f"PaddleOCR timed out after {cfg.timeout_seconds:.0f}s.",
            )
        except Exception as exc:
            return OCRResult(
                ok=False,
                status="Error",
                model_name=cfg.model_name,
                device=cfg.device,
                error=str(exc),
            )

    def extract_text_from_file(self, file_path: Path) -> OCRResult:
        """Extract OCR text from an image (JPEG/PNG/WebP) or PDF file safely."""
        if not file_path.is_file():
            return OCRResult(ok=False, status="Error", error=f"File not found: {file_path}")
        cfg = self.config
        if not cfg.enabled:
            return OCRResult(ok=False, status="Disabled", model_name=cfg.model_name, device=cfg.device)
        try:
            content = file_path.read_bytes()
            fmt = detect_media_format(file_path.name, content)
            with tempfile.TemporaryDirectory() as tmp:
                work_dir = Path(tmp)
                if fmt == "pdf":
                    pdf_res = render_pdf_bytes_to_pages(
                        content,
                        work_dir,
                        max_pdf_pages=cfg.max_pages,
                        max_dimension=cfg.max_image_dimension,
                    )
                    ocr_res = self.extract_text_from_images(pdf_res["page_image_paths"])
                    if not ocr_res.ok and pdf_res["combined_text"]:
                        # Embedded digital PDF text still useful even if OCR worker unavailable
                        return OCRResult(
                            ok=True,
                            status="PDFTextFallback",
                            engine="pymupdf",
                            model_name="embedded_pdf_text",
                            device="cpu",
                            full_text=pdf_res["combined_text"],
                            avg_confidence=0.95,
                        )
                    return ocr_res
                norm_img = normalize_image_for_processing(
                    content,
                    work_dir / "ocr_page_1.jpg",
                    max_dimension=cfg.max_image_dimension,
                )
                return self.extract_text_from_images([str(norm_img)])
        except Exception as exc:
            return OCRResult(
                ok=False,
                status="Error",
                model_name=cfg.model_name,
                device=cfg.device,
                error=str(exc),
            )


shared_ocr_service = OCRService()
