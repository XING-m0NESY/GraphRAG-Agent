from __future__ import annotations
from datetime import datetime
from typing import Literal
from pydantic import BaseModel


JobState = Literal["pending", "parsing", "extracting", "building", "done", "failed"]


class IndexingOptions(BaseModel):
    model_version: str = "vlm"
    language: str = "ch"
    enable_table: bool = True
    enable_formula: bool = True
    is_ocr: bool = False
    page_ranges: str | None = None
    extraction_passes: int = 1
    kg_name: str | None = None


class IndexingProgress(BaseModel):
    current_step: str | None = None
    step_detail: str | None = None
    steps_completed: int = 0
    steps_total: int = 4
    percent: float = 0.0


class JobError(BaseModel):
    step: str
    message: str
    occurred_at: datetime


class KGSummaryBrief(BaseModel):
    node_count: int
    edge_count: int
    entity_types: dict[str, int]
    relation_types: list[str]
    grounded_percent: float


class IndexingJob(BaseModel):
    job_id: str
    file_id: str
    state: JobState
    progress: IndexingProgress
    options: IndexingOptions
    kg_id: str | None = None
    kg_summary: KGSummaryBrief | None = None
    error: JobError | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class CreateJobRequest(BaseModel):
    file_id: str
    options: IndexingOptions = IndexingOptions()
