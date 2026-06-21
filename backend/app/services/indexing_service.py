from __future__ import annotations
import uuid
from datetime import datetime, timezone

from app.db import store


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def create_job(file_id: str, options: dict) -> dict:
    if not store.get_file(file_id):
        raise KeyError(f"文件不存在：{file_id}")

    job_id = "job_" + uuid.uuid4().hex[:8]
    job = {
        "job_id": job_id,
        "file_id": file_id,
        "state": "pending",
        "progress": {
            "current_step": None,
            "step_detail": None,
            "steps_completed": 0,
            "steps_total": 4,
            "percent": 0.0,
        },
        "options": options,
        "kg_id": None,
        "kg_summary": None,
        "error": None,
        "created_at": _now(),
        "started_at": None,
        "completed_at": None,
    }
    store.save_job(job_id, job)
    return job


def get_job(job_id: str) -> dict | None:
    return store.get_job(job_id)


def list_jobs(
    state: str = "",
    file_id: str = "",
    page: int = 1,
    page_size: int = 20,
) -> dict:
    items = store.list_jobs()
    if state:
        items = [j for j in items if j.get("state") == state]
    if file_id:
        items = [j for j in items if j.get("file_id") == file_id]
    total = len(items)
    start = (page - 1) * page_size
    return {"items": items[start : start + page_size], "total": total, "page": page, "page_size": page_size}


def cancel_job(job_id: str) -> dict:
    job = store.get_job(job_id)
    if not job:
        raise KeyError(f"任务不存在：{job_id}")
    if job["state"] in ("pending",):
        job["state"] = "failed"
        job["error"] = {"step": "cancelled", "message": "用户取消", "occurred_at": _now()}
        store.save_job(job_id, job)
    return {"job_id": job_id, "cancelled": True, "state": job["state"]}
