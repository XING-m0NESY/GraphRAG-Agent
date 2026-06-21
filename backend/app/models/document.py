from __future__ import annotations
from datetime import datetime
from typing import Literal
from pydantic import BaseModel


class JobRef(BaseModel):
    job_id: str
    state: str
    kg_id: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class FileInfo(BaseModel):
    file_id: str
    display_name: str
    original_filename: str
    file_size_bytes: int
    mime_type: str
    extension: str
    tags: list[str]
    upload_status: Literal["ready", "error"]
    created_at: datetime
    updated_at: datetime
    index_jobs: list[JobRef] = []


class UploadResponse(BaseModel):
    file_id: str
    display_name: str
    original_filename: str
    file_size_bytes: int
    mime_type: str
    extension: str
    tags: list[str]
    upload_status: Literal["ready", "error"]
    created_at: datetime
    index_job_id: str | None = None


class BatchUploadItem(BaseModel):
    file_id: str | None = None
    original_filename: str
    upload_status: str = "ready"
    index_job_id: str | None = None
    error: str | None = None


class BatchUploadResponse(BaseModel):
    uploaded: list[BatchUploadItem]
    failed: list[BatchUploadItem]
    total_uploaded: int
    total_failed: int
