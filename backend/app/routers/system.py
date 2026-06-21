from __future__ import annotations
import time
from fastapi import APIRouter
from app.models.common import ApiResponse
from app.config import settings

router = APIRouter(prefix="/system", tags=["system"])
_START_TIME = time.time()

SUPPORTED_FORMATS = [
    {"extension": ".pdf",  "mime_type": "application/pdf", "parse_via": "mineru", "max_size_mb": 100},
    {"extension": ".docx", "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "parse_via": "mineru", "max_size_mb": 100},
    {"extension": ".pptx", "mime_type": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "parse_via": "mineru", "max_size_mb": 100},
    {"extension": ".txt",  "mime_type": "text/plain",    "parse_via": "direct", "max_size_mb": 10},
    {"extension": ".md",   "mime_type": "text/markdown", "parse_via": "direct", "max_size_mb": 10},
    {"extension": ".png",  "mime_type": "image/png",     "parse_via": "mineru_ocr", "max_size_mb": 20},
    {"extension": ".jpg",  "mime_type": "image/jpeg",    "parse_via": "mineru_ocr", "max_size_mb": 20},
    {"extension": ".jpeg", "mime_type": "image/jpeg",    "parse_via": "mineru_ocr", "max_size_mb": 20},
]

ALLOWED_EXTENSIONS = {f["extension"] for f in SUPPORTED_FORMATS}


@router.get("/health")
async def health():
    # Quick reachability checks (non-blocking — just verify config exists)
    mineru_status = "configured" if settings.MINERU_API_TOKEN else "not_configured"
    deepseek_status = "configured" if settings.DEEPSEEK_API_KEY else "not_configured"
    return ApiResponse.ok({
        "status": "healthy",
        "version": "1.0.0",
        "uptime_seconds": int(time.time() - _START_TIME),
        "dependencies": {
            "mineru_api": mineru_status,
            "deepseek_api": deepseek_status,
            "storage": "ok",
        },
    })


@router.get("/supported-formats")
async def supported_formats():
    return ApiResponse.ok({"formats": SUPPORTED_FORMATS})
