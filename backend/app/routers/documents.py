from __future__ import annotations
from fastapi import APIRouter, File, Form, HTTPException, UploadFile, Depends
from app.dependencies import verify_api_key
from app.models.common import ApiResponse
from app.services import document_service

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post("/upload")
async def upload_file(
    file: UploadFile = File(...),
    display_name: str = Form(default=""),
    tags: str = Form(default="[]"),
    auto_index: bool = Form(default=False),
    language: str = Form(default="ch"),
    is_ocr: bool = Form(default=False),
    _: str = Depends(verify_api_key),
):
    content = await file.read()
    try:
        record = await document_service.save_upload(
            filename=file.filename or "unnamed",
            content=content,
            content_type=file.content_type or "",
            display_name=display_name,
            tags_json=tags,
            language=language,
            is_ocr=is_ocr,
        )
    except ValueError as e:
        return ApiResponse.err(422, str(e))

    result = {k: v for k, v in record.items() if k != "file_path"}
    result["index_job_id"] = None
    return ApiResponse.ok(result)


@router.post("/upload/batch")
async def upload_batch(
    files: list[UploadFile] = File(...),
    auto_index: bool = Form(default=False),
    language: str = Form(default="ch"),
    _: str = Depends(verify_api_key),
):
    if len(files) > 10:
        return ApiResponse.err(400, f"批量上传最多 10 个文件，当前 {len(files)} 个")

    uploaded, failed = [], []
    for f in files:
        content = await f.read()
        try:
            record = await document_service.save_upload(
                filename=f.filename or "unnamed",
                content=content,
                content_type=f.content_type or "",
                language=language,
            )
            uploaded.append({
                "file_id": record["file_id"],
                "original_filename": record["original_filename"],
                "upload_status": "ready",
                "index_job_id": None,
            })
        except ValueError as e:
            failed.append({"original_filename": f.filename, "error": str(e)})

    return ApiResponse.ok({
        "uploaded": uploaded,
        "failed": failed,
        "total_uploaded": len(uploaded),
        "total_failed": len(failed),
    })


@router.get("/{file_id}")
async def get_file(file_id: str, _: str = Depends(verify_api_key)):
    rec = document_service.get_file(file_id)
    if not rec:
        raise HTTPException(404, f"文件不存在：{file_id}")
    return ApiResponse.ok({k: v for k, v in rec.items() if k != "file_path"})


@router.get("")
async def list_files(
    page: int = 1,
    page_size: int = 20,
    tag: str = "",
    extension: str = "",
    upload_status: str = "",
    _: str = Depends(verify_api_key),
):
    result = document_service.list_files(page, page_size, tag, extension, upload_status)
    result["items"] = [{k: v for k, v in f.items() if k != "file_path"} for f in result["items"]]
    return ApiResponse.ok(result)


@router.delete("/{file_id}")
async def delete_file(file_id: str, _: str = Depends(verify_api_key)):
    try:
        result = document_service.delete_file(file_id)
    except KeyError:
        raise HTTPException(404, f"文件不存在：{file_id}")
    except PermissionError as e:
        return ApiResponse.err(409, str(e))
    return ApiResponse.ok(result, msg="文件已删除")
