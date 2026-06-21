from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from app.dependencies import verify_api_key
from app.models.common import ApiResponse
from app.db import store
from app.services import kg_service

router = APIRouter(prefix="/kg", tags=["kg"])


def _get_kg_meta(kg_id: str) -> dict:
    meta = store.get_kg(kg_id)
    if not meta:
        raise HTTPException(404, f"KG 不存在：{kg_id}。请先运行索引任务。")
    return meta


@router.get("")
async def list_kgs(page: int = 1, page_size: int = 20, _: str = Depends(verify_api_key)):
    items = store.list_kgs()
    total = len(items)
    start = (page - 1) * page_size
    return ApiResponse.ok({"items": items[start : start + page_size], "total": total, "page": page, "page_size": page_size})


@router.get("/{kg_id}/summary")
async def kg_summary(kg_id: str, _: str = Depends(verify_api_key)):
    meta = _get_kg_meta(kg_id)
    return ApiResponse.ok(meta)


@router.get("/{kg_id}/nodes")
async def kg_nodes(
    kg_id: str,
    entity_type: str = "",
    page: int = 1,
    page_size: int = 50,
    _: str = Depends(verify_api_key),
):
    _get_kg_meta(kg_id)
    try:
        result = kg_service.get_nodes(kg_id, entity_type, page, page_size)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return ApiResponse.ok(result)


@router.get("/{kg_id}/edges")
async def kg_edges(
    kg_id: str,
    relation: str = "",
    source_node_id: str = "",
    target_node_id: str = "",
    page: int = 1,
    page_size: int = 50,
    _: str = Depends(verify_api_key),
):
    _get_kg_meta(kg_id)
    try:
        result = kg_service.get_edges(kg_id, relation, source_node_id, target_node_id, page, page_size)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return ApiResponse.ok(result)


@router.get("/{kg_id}/search")
async def kg_search(
    kg_id: str,
    q: str,
    limit: int = 6,
    _: str = Depends(verify_api_key),
):
    _get_kg_meta(kg_id)
    try:
        result = kg_service.search_entities(kg_id, q, limit)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return ApiResponse.ok(result)


@router.get("/{kg_id}/nodes/{node_id}/relations")
async def kg_node_relations(kg_id: str, node_id: str, _: str = Depends(verify_api_key)):
    _get_kg_meta(kg_id)
    try:
        result = kg_service.get_node_relations(kg_id, node_id)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return ApiResponse.ok(result)


@router.get("/{kg_id}/path")
async def kg_path(
    kg_id: str,
    from_node: str,
    to_node: str,
    _: str = Depends(verify_api_key),
):
    _get_kg_meta(kg_id)
    try:
        result = kg_service.find_path(kg_id, from_node, to_node)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return ApiResponse.ok(result)


@router.get("/{kg_id}/source/{document_id}")
async def kg_source(kg_id: str, document_id: str, _: str = Depends(verify_api_key)):
    _get_kg_meta(kg_id)
    try:
        result = kg_service.get_source(kg_id, document_id)
    except (FileNotFoundError, KeyError) as e:
        raise HTTPException(404, str(e))
    return ApiResponse.ok(result)


@router.delete("/{kg_id}")
async def delete_kg(kg_id: str, _: str = Depends(verify_api_key)):
    _get_kg_meta(kg_id)
    active_sessions = [
        s for s in store.list_sessions()
        if s.get("kg_id") == kg_id
    ]
    if active_sessions:
        return ApiResponse.err(409, f"KG 被 {len(active_sessions)} 个活跃会话使用，请先删除会话")
    kg_service.invalidate_cache(kg_id)
    store.delete_kg(kg_id)
    return ApiResponse.ok({"kg_id": kg_id, "deleted": True})
