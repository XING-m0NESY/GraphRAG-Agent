from __future__ import annotations
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

import aiofiles

from app.config import settings
from app.db import store

ALLOWED_EXT = {".pdf", ".docx", ".pptx", ".txt", ".md", ".png", ".jpg", ".jpeg"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


async def save_upload(
    filename: str,
    content: bytes,
    content_type: str,
    display_name: str = "",
    tags_json: str = "[]",
    language: str = "ch",
    is_ocr: bool = False,
) -> dict:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        raise ValueError(
            f"不支持的文件格式：{ext}。支持的格式：{', '.join(sorted(e.lstrip('.') for e in ALLOWED_EXT))}"
        )

    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise ValueError(f"文件超过大小限制 {settings.MAX_UPLOAD_SIZE_MB} MB")

    file_id = "f_" + uuid.uuid4().hex[:8]
    dest_dir = settings.upload_path / file_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    file_path = dest_dir / f"original{ext}"

    async with aiofiles.open(file_path, "wb") as f:
        await f.write(content)

    try:
        tag_list = json.loads(tags_json) if tags_json else []
    except Exception:
        tag_list = []

    now = _now()
    record = {
        "file_id": file_id,
        "display_name": display_name or filename,
        "original_filename": filename,
        "file_path": str(file_path),
        "file_size_bytes": len(content),
        "mime_type": content_type or "application/octet-stream",
        "extension": ext,
        "tags": tag_list,
        "language": language,
        "is_ocr": is_ocr,
        "upload_status": "ready",
        "created_at": now,
        "updated_at": now,
        "index_jobs": [],
    }
    store.save_file(file_id, record)
    return record


def get_file(file_id: str) -> dict | None:
    return store.get_file(file_id)


def list_files(
    page: int = 1,
    page_size: int = 20,
    tag: str = "",
    extension: str = "",
    upload_status: str = "",
) -> dict:
    items = store.list_files()
    if tag:
        items = [f for f in items if tag in f.get("tags", [])]
    if extension:
        ext = extension if extension.startswith(".") else f".{extension}"
        items = [f for f in items if f.get("extension") == ext]
    if upload_status:
        items = [f for f in items if f.get("upload_status") == upload_status]
    total = len(items)
    start = (page - 1) * page_size
    return {"items": items[start : start + page_size], "total": total, "page": page, "page_size": page_size}


def delete_file(file_id: str) -> dict:
    rec = store.get_file(file_id)
    if not rec:
        raise KeyError(file_id)
    running_jobs = [
        j for j in store.list_jobs()
        if j.get("file_id") == file_id and j.get("state") in ("parsing", "extracting", "building")
    ]
    if running_jobs:
        raise PermissionError(f"存在运行中的索引任务：{[j['job_id'] for j in running_jobs]}")
    store.delete_file(file_id)
    return {"file_id": file_id, "deleted": True}
