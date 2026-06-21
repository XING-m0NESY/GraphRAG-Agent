from __future__ import annotations
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from app.dependencies import verify_api_key
from app.models.common import ApiResponse
from app.models.job import CreateJobRequest
from app.services import indexing_service
from app.workers.indexing_worker import run_indexing_pipeline

router = APIRouter(prefix="/index", tags=["index"])


@router.post("/jobs")
async def create_job(
    body: CreateJobRequest,
    background_tasks: BackgroundTasks,
    _: str = Depends(verify_api_key),
):
    try:
        options_dict = body.options.model_dump()
        job = indexing_service.create_job(body.file_id, options_dict)
    except KeyError as e:
        raise HTTPException(404, str(e))

    background_tasks.add_task(run_indexing_pipeline, job["job_id"])
    return ApiResponse.ok(job)


@router.get("/jobs/{job_id}")
async def get_job(job_id: str, _: str = Depends(verify_api_key)):
    job = indexing_service.get_job(job_id)
    if not job:
        raise HTTPException(404, f"任务不存在：{job_id}")
    return ApiResponse.ok(job)


@router.get("/jobs")
async def list_jobs(
    state: str = "",
    file_id: str = "",
    page: int = 1,
    page_size: int = 20,
    _: str = Depends(verify_api_key),
):
    result = indexing_service.list_jobs(state, file_id, page, page_size)
    return ApiResponse.ok(result)


@router.delete("/jobs/{job_id}")
async def cancel_job(job_id: str, _: str = Depends(verify_api_key)):
    try:
        result = indexing_service.cancel_job(job_id)
    except KeyError as e:
        raise HTTPException(404, str(e))
    return ApiResponse.ok(result)
