from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import store
from app.models.common import ApiResponse
from app.services import rag_service

router = APIRouter(prefix="/rag", tags=["rag"])


class RetrieveRequest(BaseModel):
    query: str
    top_k: int = 5


@router.get("/{kg_id}/chunks")
async def list_chunks(kg_id: str, page: int = 1, page_size: int = 20, keyword: str = ""):
    if not store.get_kg(kg_id):
        raise HTTPException(404, f"KG 不存在：{kg_id}")
    result = rag_service.get_chunks(kg_id, page=page, page_size=page_size, keyword=keyword)
    return ApiResponse.ok(result)


@router.post("/{kg_id}/retrieve")
async def retrieve(kg_id: str, body: RetrieveRequest):
    if not store.get_kg(kg_id):
        raise HTTPException(404, f"KG 不存在：{kg_id}")
    if not body.query.strip():
        return ApiResponse.err(400, "query 不能为空")
    try:
        result = rag_service.retrieve_with_scores(kg_id, body.query.strip(), top_k=body.top_k)
    except FileNotFoundError:
        raise HTTPException(404, "RAG 索引不存在，请重新建索引")
    except Exception as e:
        raise HTTPException(500, f"检索失败：{e}")
    return ApiResponse.ok(result)
