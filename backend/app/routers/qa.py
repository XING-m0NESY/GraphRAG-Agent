from __future__ import annotations
import json
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.dependencies import verify_api_key
from app.models.common import ApiResponse
from app.models.qa import AskRequest, CreateSessionRequest
from app.db import store
from app.services import qa_service, rag_service

router = APIRouter(prefix="/qa", tags=["qa"])


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.post("/sessions")
async def create_session(body: CreateSessionRequest, _: str = Depends(verify_api_key)):
    if body.system_prompt_override:
        # Detect emoji (U+1F000 and above)
        for ch in body.system_prompt_override:
            if ord(ch) >= 0x1F000:
                return ApiResponse.err(422, "system_prompt_override 不得含 emoji 字符（U+1F000 以上）")

    if not store.get_kg(body.kg_id):
        raise HTTPException(404, f"KG 不存在：{body.kg_id}")

    session_id = "sess_" + uuid.uuid4().hex[:8]
    mode = body.mode if body.mode in ("graphrag", "rag") else "graphrag"
    session = {
        "session_id": session_id,
        "kg_id": body.kg_id,
        "session_name": body.session_name or f"会话 {session_id}",
        "system_prompt_override": body.system_prompt_override,
        "mode": mode,
        "created_at": _now(),
        "turn_count": 0,
    }
    store.save_session(session_id, session)
    return ApiResponse.ok(session)


@router.post("/sessions/{session_id}/ask")
async def ask(session_id: str, body: AskRequest, _: str = Depends(verify_api_key)):
    session = store.get_session(session_id)
    if not session:
        raise HTTPException(404, f"会话不存在：{session_id}")

    question = body.question.strip()
    if not question:
        return ApiResponse.err(400, "question 不能为空")

    kg_id = session["kg_id"]
    sys_prompt = session.get("system_prompt_override")
    mode = session.get("mode", "graphrag")

    if body.stream:
        async def sse_gen():
            turn_id = "turn_" + uuid.uuid4().hex[:6]
            data = json.dumps({"session_id": session_id, "turn_id": turn_id, "kg_id": kg_id, "mode": mode}, ensure_ascii=False)
            yield f"event: session_start\ndata: {data}\n\n"
            t0 = time.time()
            full_answer = ""
            agent_steps_count = 0
            evidence = []
            try:
                if mode == "rag":
                    stream_gen = rag_service.run_rag_stream(kg_id, question)
                else:
                    stream_gen = qa_service.run_agent_stream(kg_id, question, sys_prompt)
                async for evt in stream_gen:
                    yield f"event: {evt['event']}\ndata: {json.dumps(evt['data'], ensure_ascii=False)}\n\n"
                    if evt["event"] == "answer_token":
                        full_answer += evt["data"].get("token", "")
                    elif evt["event"] == "answer_done":
                        full_answer = evt["data"].get("full_answer", full_answer)
                        agent_steps_count = evt["data"].get("agent_steps_count", 0)
                        evidence = evt["data"].get("evidence", [])
            except Exception as e:
                err_data = json.dumps({"code": 503, "message": str(e)}, ensure_ascii=False)
                yield f"event: error\ndata: {err_data}\n\n"

            latency = int((time.time() - t0) * 1000)
            turn = {
                "session_id": session_id, "turn_id": turn_id,
                "question": question, "answer": full_answer,
                "evidence": evidence, "agent_steps": [],
                "model_id": "deepseek-chat", "kg_id": kg_id, "mode": mode,
                "created_at": _now(), "latency_ms": latency,
            }
            store.add_turn(session_id, turn)

        return StreamingResponse(sse_gen(), media_type="text/event-stream")

    # Sync mode
    t0 = time.time()
    turn_id = "turn_" + uuid.uuid4().hex[:6]
    try:
        if mode == "rag":
            answer, evidence = rag_service.run_rag_sync(kg_id, question)
            agent_steps = []
        else:
            answer, agent_steps, evidence = qa_service.run_agent_sync(kg_id, question, sys_prompt)
    except Exception as e:
        return ApiResponse.err(503, f"问答服务异常：{e}")

    latency = int((time.time() - t0) * 1000)
    turn = {
        "session_id": session_id,
        "turn_id": turn_id,
        "question": question,
        "answer": answer,
        "evidence": evidence,
        "agent_steps": agent_steps,
        "model_id": "deepseek-chat",
        "kg_id": kg_id,
        "mode": mode,
        "created_at": _now(),
        "latency_ms": latency,
    }
    store.add_turn(session_id, turn)
    return ApiResponse.ok(turn)


@router.get("/sessions/{session_id}/turns")
async def get_turns(session_id: str, page: int = 1, page_size: int = 20, _: str = Depends(verify_api_key)):
    session = store.get_session(session_id)
    if not session:
        raise HTTPException(404, f"会话不存在：{session_id}")
    turns = store.get_turns(session_id)
    total = len(turns)
    start = (page - 1) * page_size
    return ApiResponse.ok({
        "session_id": session_id,
        "kg_id": session["kg_id"],
        "items": turns[start : start + page_size],
        "total": total, "page": page, "page_size": page_size,
    })


@router.get("/sessions/{session_id}/turns/{turn_id}")
async def get_turn(session_id: str, turn_id: str, _: str = Depends(verify_api_key)):
    turns = store.get_turns(session_id)
    turn = next((t for t in turns if t["turn_id"] == turn_id), None)
    if not turn:
        raise HTTPException(404, f"turn 不存在：{turn_id}")
    return ApiResponse.ok(turn)


@router.get("/sessions")
async def list_sessions(
    kg_id: str = "",
    page: int = 1,
    page_size: int = 20,
    _: str = Depends(verify_api_key),
):
    items = store.list_sessions()
    if kg_id:
        items = [s for s in items if s.get("kg_id") == kg_id]
    total = len(items)
    start = (page - 1) * page_size
    return ApiResponse.ok({"items": items[start : start + page_size], "total": total, "page": page, "page_size": page_size})


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str, _: str = Depends(verify_api_key)):
    if not store.get_session(session_id):
        raise HTTPException(404, f"会话不存在：{session_id}")
    store.delete_session(session_id)
    return ApiResponse.ok({"session_id": session_id, "deleted": True})
