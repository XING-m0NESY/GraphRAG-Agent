"""GraphRAG-Agent 后端服务 — 单文件启动版（端口 5000）

连接已有组件：
  - mineru_mvp/mineru_client.py   文档解析
  - kg_pipeline/run_pipeline.py   知识图谱构建
  - kg_pipeline/agentic_rag_mvp.py Agentic-RAG 问答
"""
from __future__ import annotations

import json
import os
import sys
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ── 路径：让 backend 能 import 同级的 mineru_mvp / kg_pipeline ────────────────
ROOT = Path(__file__).resolve().parent.parent        # C:\GraphRAG-Agent
sys.path.insert(0, str(ROOT / "mineru_mvp"))
sys.path.insert(0, str(ROOT / "kg_pipeline"))

from dotenv import load_dotenv
load_dotenv(ROOT / "kg_pipeline" / ".env")
load_dotenv(ROOT / "mineru_mvp" / ".env")
load_dotenv(Path(__file__).parent / ".env")          # backend/.env（可选覆盖）

from fastapi import FastAPI, UploadFile, File, Form, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse, RedirectResponse
import aiofiles

# ── 常量 ─────────────────────────────────────────────────────────────────────
UPLOAD_DIR = Path(__file__).parent / "uploads"
OUTPUT_DIR = Path(__file__).parent / "output"
UPLOAD_DIR.mkdir(exist_ok=True)
OUTPUT_DIR.mkdir(exist_ok=True)

ALLOWED_EXT = {".pdf", ".docx", ".pptx", ".txt", ".md", ".png", ".jpg", ".jpeg"}
DIRECT_EXT  = {".txt", ".md"}

# ── 内存状态 ──────────────────────────────────────────────────────────────────
_lock     = threading.Lock()
_files:   dict[str, dict] = {}
_jobs:    dict[str, dict] = {}
_kgs:     dict[str, dict] = {}
_sessions:dict[str, dict] = {}
_turns:   dict[str, list] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resp(data: Any = None, code: int = 0, msg: str = "ok") -> dict:
    return {"code": code, "msg": msg, "data": data, "trace_id": str(uuid.uuid4())}


# ── FastAPI ───────────────────────────────────────────────────────────────────
app = FastAPI(title="GraphRAG-Agent API", version="1.0.0", docs_url="/docs", redoc_url="/redoc")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ════════════════════════════════════════════════════════════════════════════
# 0. 系统
# ════════════════════════════════════════════════════════════════════════════

@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url="/docs")


@app.get("/api/v1/system/health")
async def health():
    return _resp({
        "status": "healthy",
        "version": "1.0.0",
        "allowed_extensions": sorted(ALLOWED_EXT),
        "kg_pipeline_dir": str(ROOT / "kg_pipeline"),
        "output_dir": str(OUTPUT_DIR),
    })


@app.get("/api/v1/system/supported-formats")
async def supported_formats():
    return _resp({"formats": [
        {"extension": e, "parse_via": "direct" if e in DIRECT_EXT else "mineru"}
        for e in sorted(ALLOWED_EXT)
    ]})


# ════════════════════════════════════════════════════════════════════════════
# 1. 文档管理
# ════════════════════════════════════════════════════════════════════════════

@app.post("/api/v1/documents/upload")
async def upload_file(
    file: UploadFile = File(...),
    display_name: str = Form(default=""),
    tags: str = Form(default="[]"),
    auto_index: bool = Form(default=False),
    language: str = Form(default="ch"),
    is_ocr: bool = Form(default=False),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(422, f"不支持的文件格式：{ext}。支持：{', '.join(sorted(ALLOWED_EXT))}")

    file_id = "f_" + uuid.uuid4().hex[:8]
    dest = UPLOAD_DIR / file_id
    dest.mkdir()
    file_path = dest / f"original{ext}"

    async with aiofiles.open(file_path, "wb") as f:
        content = await file.read()
        await f.write(content)

    try:
        tag_list = json.loads(tags)
    except Exception:
        tag_list = []

    record = {
        "file_id": file_id,
        "display_name": display_name or file.filename,
        "original_filename": file.filename,
        "file_path": str(file_path),
        "file_size_bytes": len(content),
        "mime_type": file.content_type or "application/octet-stream",
        "extension": ext,
        "tags": tag_list,
        "upload_status": "ready",
        "language": language,
        "is_ocr": is_ocr,
        "created_at": _now(),
        "updated_at": _now(),
        "index_jobs": [],
    }
    with _lock:
        _files[file_id] = record

    return _resp({**record, "index_job_id": None})


@app.post("/api/v1/documents/upload/batch")
async def upload_batch(files: list[UploadFile] = File(...), auto_index: bool = Form(default=False)):
    uploaded, failed = [], []
    for f in files:
        ext = Path(f.filename or "").suffix.lower()
        if ext not in ALLOWED_EXT:
            failed.append({"original_filename": f.filename, "error": f"不支持格式 {ext}"})
            continue
        file_id = "f_" + uuid.uuid4().hex[:8]
        dest = UPLOAD_DIR / file_id
        dest.mkdir()
        file_path = dest / f"original{ext}"
        content = await f.read()
        async with aiofiles.open(file_path, "wb") as fp:
            await fp.write(content)
        record = {
            "file_id": file_id, "display_name": f.filename,
            "original_filename": f.filename, "file_path": str(file_path),
            "file_size_bytes": len(content), "mime_type": f.content_type or "",
            "extension": ext, "tags": [], "upload_status": "ready",
            "created_at": _now(), "updated_at": _now(), "index_jobs": [],
        }
        with _lock:
            _files[file_id] = record
        uploaded.append({"file_id": file_id, "original_filename": f.filename, "upload_status": "ready"})
    return _resp({"uploaded": uploaded, "failed": failed,
                  "total_uploaded": len(uploaded), "total_failed": len(failed)})


@app.get("/api/v1/documents/{file_id}")
async def get_file(file_id: str):
    rec = _files.get(file_id)
    if not rec:
        raise HTTPException(404, f"文件不存在：{file_id}")
    return _resp(rec)


@app.get("/api/v1/documents")
async def list_files(page: int = 1, page_size: int = 20):
    items = list(_files.values())
    total = len(items)
    start = (page - 1) * page_size
    return _resp({"items": items[start:start + page_size], "total": total, "page": page, "page_size": page_size})


@app.delete("/api/v1/documents/{file_id}")
async def delete_file(file_id: str):
    if file_id not in _files:
        raise HTTPException(404, f"文件不存在：{file_id}")
    with _lock:
        del _files[file_id]
    return _resp({"file_id": file_id, "deleted": True})


# ════════════════════════════════════════════════════════════════════════════
# 2. 索引流水线
# ════════════════════════════════════════════════════════════════════════════

def _run_indexing(job_id: str):
    """后台 Worker：执行完整 MinerU→LangExtract→KG 流水线"""
    job = _jobs[job_id]
    file_rec = _files.get(job["file_id"])
    if not file_rec:
        job.update({"state": "failed", "error": {"step": "init", "message": "file_id 不存在", "occurred_at": _now()}})
        return

    def _update(state: str, step: str, completed: int, detail: str = ""):
        job.update({
            "state": state,
            "progress": {"current_step": step, "step_detail": detail,
                         "steps_completed": completed, "steps_total": 4,
                         "percent": completed / 4 * 100},
            "started_at": job.get("started_at") or _now(),
        })

    try:
        ext = file_rec["extension"]
        file_path = file_rec["file_path"]
        kg_id = "kg_" + datetime.now().strftime("%Y%m%d_%H%M%S")
        kg_dir = ROOT / "kg_pipeline" / "output" / kg_id.replace("kg_", "")
        kg_dir.mkdir(parents=True, exist_ok=True)

        if ext in DIRECT_EXT:
            # ① 直接读文本，跳过 MinerU
            _update("parsing", "direct_read", 1, f"直接读取 {ext} 文件")
            raw_text = Path(file_path).read_text(encoding="utf-8", errors="replace")

            # 构造单页 content_list
            content_list = [{"type": "text", "text": raw_text, "page_idx": 0,
                             "bbox": [0, 0, 595, 842]}]
            cl_path = kg_dir / "direct_content_list.json"
            cl_path.write_text(json.dumps(content_list, ensure_ascii=False), encoding="utf-8")
        else:
            # ① MinerU 解析
            _update("parsing", "mineru_parsing", 0, "调用 MinerU Cloud API…")
            import mineru_client as mc
            cfg = mc.MinerUConfig()
            opts = job.get("options", {})
            batch_id, upload_url = mc.apply_upload_url(
                cfg, Path(file_path).name,
                page_ranges=opts.get("page_ranges"),
            )
            mc.upload_file(upload_url, file_path)

            def on_tick(entry):
                _update("parsing", "mineru_parsing", 0, f"state={entry.get('state')}")

            result = mc.poll_batch_result(cfg, batch_id, Path(file_path).name, on_tick=on_tick)
            if result.get("state") != "done":
                raise RuntimeError(f"MinerU 解析失败：{result.get('err_msg')}")

            import zipfile, tempfile
            zip_url = result["full_zip_url"]
            zip_path = kg_dir / "result.zip"
            mc.download_zip(zip_url, str(zip_path))
            extracted = kg_dir / "extracted"
            extracted.mkdir()
            with zipfile.ZipFile(zip_path) as zf:
                zf.extractall(extracted)

            cl_files = list(extracted.rglob("*content_list.json"))
            if not cl_files:
                raise RuntimeError("MinerU 产物中未找到 content_list.json")
            cl_path = cl_files[0]
            _update("parsing", "mineru_parsing", 1, "MinerU 解析完成")

        # ② LangExtract 抽取
        _update("extracting", "langextract", 1, "LangExtract 实体抽取中…")

        import run_pipeline as rp
        import langextract as lx
        from langextract.core.tokenizer import UnicodeTokenizer

        docs, _ = rp.load_and_build(str(cl_path))
        model_cfg = rp.build_model_config()
        annotated = lx.extract(
            text_or_documents=docs,
            prompt_description=rp.PROMPT_DESCRIPTION,
            examples=rp.EXAMPLES,
            config=model_cfg,
            tokenizer=UnicodeTokenizer(),
            use_schema_constraints=False,
            show_progress=False,
        )
        _update("extracting", "langextract", 2, f"抽取完成，文档数={len(annotated)}")

        # ③ KG 构建
        _update("building", "kg_building", 2, "构建知识图谱…")
        from kg_builder import build_graph
        from kg_model import NetworkXBackend

        graph_data = build_graph(annotated)
        backend = NetworkXBackend(kg_dir)
        backend.save(graph_data, docs)
        _update("building", "kg_building", 3, "KG 已落盘")

        # ④ 读取 KG 摘要写入 store
        nodes = json.loads((kg_dir / "nodes.json").read_text(encoding="utf-8"))
        edges = json.loads((kg_dir / "edges.json").read_text(encoding="utf-8"))
        entity_types: dict = {}
        for n in nodes:
            et = n.get("attributes", {}).get("entity_type", "Unknown")
            entity_types[et] = entity_types.get(et, 0) + 1
        relation_types = list({e.get("relation", "") for e in edges})
        grounded = sum(1 for n in nodes if any(p.get("grounded") for p in n.get("provenance", [])))
        grounded_pct = round(grounded / max(len(nodes), 1) * 100, 1)

        kg_meta = {
            "kg_id": kg_id,
            "kg_name": job.get("options", {}).get("kg_name") or file_rec.get("display_name", kg_id),
            "source_file_id": file_rec["file_id"],
            "source_filename": file_rec["original_filename"],
            "output_dir": str(kg_dir),
            "node_count": len(nodes),
            "edge_count": len(edges),
            "document_count": 1,
            "entity_type_distribution": entity_types,
            "relation_types": relation_types,
            "grounded_percent": grounded_pct,
            "created_at": _now(),
        }
        with _lock:
            _kgs[kg_id] = kg_meta

        job.update({
            "state": "done",
            "kg_id": kg_id,
            "completed_at": _now(),
            "progress": {"current_step": "done", "steps_completed": 4, "steps_total": 4, "percent": 100},
            "kg_summary": {
                "node_count": len(nodes), "edge_count": len(edges),
                "entity_types": entity_types, "relation_types": relation_types,
                "grounded_percent": grounded_pct,
            },
        })
        # 关联到文件
        with _lock:
            _files[file_rec["file_id"]]["index_jobs"].append({
                "job_id": job_id, "state": "done",
                "kg_id": kg_id, "created_at": job["created_at"],
                "completed_at": job["completed_at"],
            })

    except Exception as exc:
        step = job.get("progress", {}).get("current_step", "unknown")
        job.update({
            "state": "failed",
            "error": {"step": step, "message": str(exc), "occurred_at": _now()},
        })


@app.post("/api/v1/index/jobs")
async def create_job(body: dict, background_tasks: BackgroundTasks):
    file_id = body.get("file_id")
    if not file_id or file_id not in _files:
        raise HTTPException(404, f"文件不存在：{file_id}")

    job_id = "job_" + uuid.uuid4().hex[:8]
    options = body.get("options", {})
    job = {
        "job_id": job_id,
        "file_id": file_id,
        "state": "pending",
        "progress": {"current_step": None, "step_detail": None,
                     "steps_completed": 0, "steps_total": 4, "percent": 0},
        "options": options,
        "kg_id": None,
        "kg_summary": None,
        "error": None,
        "created_at": _now(),
        "started_at": None,
        "completed_at": None,
    }
    with _lock:
        _jobs[job_id] = job

    background_tasks.add_task(_run_indexing, job_id)
    return _resp(job)


@app.get("/api/v1/index/jobs/{job_id}")
async def get_job(job_id: str):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, f"任务不存在：{job_id}")
    return _resp(job)


@app.get("/api/v1/index/jobs")
async def list_jobs(state: str = "", page: int = 1, page_size: int = 20):
    items = [j for j in _jobs.values() if not state or j["state"] == state]
    total = len(items)
    start = (page - 1) * page_size
    return _resp({"items": items[start:start + page_size], "total": total, "page": page, "page_size": page_size})


@app.delete("/api/v1/index/jobs/{job_id}")
async def cancel_job(job_id: str):
    job = _jobs.get(job_id)
    if not job:
        raise HTTPException(404, f"任务不存在：{job_id}")
    if job["state"] in ("pending",):
        job["state"] = "failed"
        job["error"] = {"step": "cancelled", "message": "用户取消", "occurred_at": _now()}
    return _resp({"job_id": job_id, "cancelled": True, "state": job["state"]})


# ════════════════════════════════════════════════════════════════════════════
# 3. 知识图谱
# ════════════════════════════════════════════════════════════════════════════

def _load_kg_files(kg_id: str) -> tuple[list, list, dict]:
    """返回 (nodes, edges, docs)"""
    meta = _kgs.get(kg_id)
    if not meta:
        raise HTTPException(404, f"KG 不存在：{kg_id}")
    kg_dir = Path(meta["output_dir"])
    nodes = json.loads((kg_dir / "nodes.json").read_text(encoding="utf-8"))
    edges = json.loads((kg_dir / "edges.json").read_text(encoding="utf-8"))
    docs: dict[str, str] = {}
    docs_file = kg_dir / "documents.jsonl"
    if docs_file.exists():
        for line in docs_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                docs[d["document_id"]] = d["text"]
    return nodes, edges, docs


@app.get("/api/v1/kg")
async def list_kgs(page: int = 1, page_size: int = 20):
    items = list(_kgs.values())

    # 扫描 kg_pipeline/output 目录，自动注册已存在但未在内存的 KG
    kg_output_root = ROOT / "kg_pipeline" / "output"
    if kg_output_root.exists():
        for d in sorted(kg_output_root.iterdir(), reverse=True):
            if not d.is_dir():
                continue
            kg_id = "kg_" + d.name
            if kg_id in _kgs:
                continue
            if not (d / "nodes.json").exists():
                continue
            try:
                nodes = json.loads((d / "nodes.json").read_text(encoding="utf-8"))
                edges = json.loads((d / "edges.json").read_text(encoding="utf-8"))
                entity_types: dict = {}
                for n in nodes:
                    et = n.get("attributes", {}).get("entity_type", "Unknown")
                    entity_types[et] = entity_types.get(et, 0) + 1
                relation_types = list({e.get("relation", "") for e in edges})
                meta = {
                    "kg_id": kg_id,
                    "kg_name": d.name,
                    "source_file_id": None,
                    "source_filename": None,
                    "output_dir": str(d),
                    "node_count": len(nodes),
                    "edge_count": len(edges),
                    "document_count": 1,
                    "entity_type_distribution": entity_types,
                    "relation_types": relation_types,
                    "grounded_percent": 0.0,
                    "created_at": _now(),
                }
                with _lock:
                    _kgs[kg_id] = meta
            except Exception:
                pass
    items = list(_kgs.values())
    total = len(items)
    start = (page - 1) * page_size
    return _resp({"items": items[start:start + page_size], "total": total, "page": page, "page_size": page_size})


@app.get("/api/v1/kg/{kg_id}/summary")
async def kg_summary(kg_id: str):
    meta = _kgs.get(kg_id)
    if not meta:
        # 尝试从磁盘加载
        await list_kgs()
        meta = _kgs.get(kg_id)
    if not meta:
        raise HTTPException(404, f"KG 不存在：{kg_id}")
    return _resp(meta)


@app.get("/api/v1/kg/{kg_id}/nodes")
async def kg_nodes(kg_id: str, entity_type: str = "", page: int = 1, page_size: int = 50):
    nodes, _, _ = _load_kg_files(kg_id)
    if entity_type:
        nodes = [n for n in nodes if n.get("attributes", {}).get("entity_type", "") == entity_type]
    total = len(nodes)
    start = (page - 1) * page_size
    return _resp({"items": nodes[start:start + page_size], "total": total, "page": page, "page_size": page_size})


@app.get("/api/v1/kg/{kg_id}/edges")
async def kg_edges(kg_id: str, relation: str = "", page: int = 1, page_size: int = 50):
    _, edges, _ = _load_kg_files(kg_id)
    if relation:
        edges = [e for e in edges if e.get("relation", "") == relation]
    total = len(edges)
    start = (page - 1) * page_size
    return _resp({"items": edges[start:start + page_size], "total": total, "page": page, "page_size": page_size})


@app.get("/api/v1/kg/{kg_id}/search")
async def kg_search(kg_id: str, q: str, limit: int = 6):
    nodes, _, _ = _load_kg_files(kg_id)
    results = []
    q_lower = q.lower()
    for n in nodes:
        score = 0
        if q_lower in n.get("label", "").lower():           score += 3
        if q_lower in n.get("node_id", "").lower():         score += 2
        if q_lower in n.get("attributes", {}).get("entity_type", "").lower(): score += 1
        if score > 0:
            results.append({**n, "match_score": score})
    results.sort(key=lambda x: x["match_score"], reverse=True)
    return _resp({"query": q, "matched_count": len(results), "items": results[:limit]})


@app.get("/api/v1/kg/{kg_id}/nodes/{node_id}/relations")
async def kg_node_relations(kg_id: str, node_id: str):
    _, edges, _ = _load_kg_files(kg_id)
    out_edges = [e for e in edges if e.get("source_node_id") == node_id]
    in_edges  = [e for e in edges if e.get("target_node_id") == node_id]
    # 找 label
    nodes, _, _ = _load_kg_files(kg_id)
    node = next((n for n in nodes if n["node_id"] == node_id), None)
    label = node["label"] if node else node_id
    return _resp({
        "node_id": node_id, "label": label,
        "out_edges": out_edges, "in_edges": in_edges,
        "out_edge_count": len(out_edges), "in_edge_count": len(in_edges),
    })


@app.get("/api/v1/kg/{kg_id}/path")
async def kg_path(kg_id: str, from_node: str, to_node: str):
    meta = _kgs.get(kg_id)
    if not meta:
        raise HTTPException(404, f"KG 不存在：{kg_id}")
    try:
        import networkx as nx
        kg_dir = Path(meta["output_dir"])
        G = nx.read_graphml(str(kg_dir / "graph.graphml"))
        path = nx.shortest_path(G.to_undirected(), from_node, to_node)
        hops = []
        for i in range(len(path) - 1):
            src, dst = path[i], path[i + 1]
            rels = [d.get("relation", "") for _, _, d in G.edges(src, data=True) if _ == src]
            hops.append({"from_node_id": src, "from_label": G.nodes[src].get("label", src),
                         "relation": rels[0] if rels else "",
                         "to_node_id": dst, "to_label": G.nodes[dst].get("label", dst)})
        return _resp({"from_node_id": from_node, "to_node_id": to_node,
                      "path_length": len(hops), "hops": hops})
    except Exception as e:
        return _resp({"from_node_id": from_node, "to_node_id": to_node,
                      "path_length": None, "hops": [], "message": str(e)})


@app.get("/api/v1/kg/{kg_id}/source/{document_id}")
async def kg_source(kg_id: str, document_id: str):
    _, _, docs = _load_kg_files(kg_id)
    if document_id not in docs:
        raise HTTPException(404, f"document_id 不存在：{document_id}。可用：{list(docs.keys())}")
    meta = _kgs[kg_id]
    kg_dir = Path(meta["output_dir"])
    docs_file = kg_dir / "documents.jsonl"
    page_idx = 0
    try:
        page_idx = int(document_id.replace("page_", ""))
    except Exception:
        pass
    return _resp({"kg_id": kg_id, "document_id": document_id, "page_idx": page_idx, "text": docs[document_id]})


@app.delete("/api/v1/kg/{kg_id}")
async def delete_kg(kg_id: str):
    if kg_id not in _kgs:
        raise HTTPException(404, f"KG 不存在：{kg_id}")
    with _lock:
        del _kgs[kg_id]
    return _resp({"kg_id": kg_id, "deleted": True})


# ════════════════════════════════════════════════════════════════════════════
# 4. 问答
# ════════════════════════════════════════════════════════════════════════════

# Agent 实例缓存  {kg_id: agent}
_agent_cache: dict[str, Any] = {}


def _get_agent(kg_id: str):
    if kg_id in _agent_cache:
        return _agent_cache[kg_id]

    meta = _kgs.get(kg_id)
    if not meta:
        raise HTTPException(404, f"KG 不存在：{kg_id}")

    # 设置 agentic_rag_mvp 使用的 KG 目录
    kg_dir = Path(meta["output_dir"])
    import agentic_rag_mvp as rag
    rag._KG_DIR = kg_dir
    rag._loaded = False  # 强制重新加载

    agent = rag.build_agent()
    _agent_cache[kg_id] = agent
    return agent


@app.post("/api/v1/qa/sessions")
async def create_session(body: dict):
    kg_id = body.get("kg_id", "")
    if kg_id not in _kgs:
        # 触发自动扫描
        await list_kgs()
    if kg_id not in _kgs:
        raise HTTPException(404, f"KG 不存在：{kg_id}")

    session_id = "sess_" + uuid.uuid4().hex[:8]
    session = {
        "session_id": session_id,
        "kg_id": kg_id,
        "session_name": body.get("session_name") or f"会话 {session_id}",
        "created_at": _now(),
        "turn_count": 0,
    }
    with _lock:
        _sessions[session_id] = session
        _turns[session_id] = []
    return _resp(session)


@app.post("/api/v1/qa/sessions/{session_id}/ask")
async def ask(session_id: str, body: dict):
    session = _sessions.get(session_id)
    if not session:
        raise HTTPException(404, f"会话不存在：{session_id}")

    question = body.get("question", "").strip()
    if not question:
        raise HTTPException(400, "question 不能为空")

    stream = body.get("stream", False)
    kg_id = session["kg_id"]

    if stream:
        return StreamingResponse(
            _stream_ask(session_id, kg_id, question),
            media_type="text/event-stream",
        )

    # 同步
    import time
    t0 = time.time()
    try:
        agent = _get_agent(kg_id)
        import agentic_rag_mvp as rag
        answer = rag.ask(agent, question)
    except Exception as e:
        answer = f"[错误] {e}"

    latency = int((time.time() - t0) * 1000)
    turn_id = "turn_" + uuid.uuid4().hex[:6]
    turn = {
        "session_id": session_id,
        "turn_id": turn_id,
        "question": question,
        "answer": answer,
        "evidence": [],
        "agent_steps": [],
        "model_id": os.getenv("DEEPSEEK_MODEL_ID", "deepseek-chat"),
        "kg_id": kg_id,
        "created_at": _now(),
        "latency_ms": latency,
    }
    with _lock:
        _turns.setdefault(session_id, []).append(turn)
        _sessions[session_id]["turn_count"] += 1
    return _resp(turn)


async def _stream_ask(session_id: str, kg_id: str, question: str):
    import time, asyncio
    turn_id = "turn_" + uuid.uuid4().hex[:6]
    yield f"event: session_start\ndata: {json.dumps({'session_id': session_id, 'turn_id': turn_id, 'kg_id': kg_id}, ensure_ascii=False)}\n\n"

    t0 = time.time()
    try:
        agent = _get_agent(kg_id)
        import agentic_rag_mvp as rag

        # 在线程池中运行同步 agent
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(None, rag.ask, agent, question)
        answer = result
    except Exception as e:
        answer = f"[错误] {e}"

    latency = int((time.time() - t0) * 1000)

    # 按字符流式输出
    for char in answer:
        yield f"event: answer_token\ndata: {json.dumps({'token': char}, ensure_ascii=False)}\n\n"
        await asyncio.sleep(0)

    done_data = json.dumps({
        "turn_id": turn_id, "full_answer": answer,
        "evidence": [], "agent_steps_count": 0, "latency_ms": latency,
    }, ensure_ascii=False)
    yield f"event: answer_done\ndata: {done_data}\n\n"
    yield "event: done\ndata: {}\n\n"

    turn = {
        "session_id": session_id, "turn_id": turn_id,
        "question": question, "answer": answer,
        "evidence": [], "agent_steps": [],
        "model_id": os.getenv("DEEPSEEK_MODEL_ID", "deepseek-chat"),
        "kg_id": kg_id, "created_at": _now(), "latency_ms": latency,
    }
    with _lock:
        _turns.setdefault(session_id, []).append(turn)
        _sessions[session_id]["turn_count"] += 1


@app.get("/api/v1/qa/sessions/{session_id}/turns")
async def get_turns(session_id: str, page: int = 1, page_size: int = 20):
    if session_id not in _sessions:
        raise HTTPException(404, f"会话不存在：{session_id}")
    turns = _turns.get(session_id, [])
    total = len(turns)
    start = (page - 1) * page_size
    return _resp({
        "session_id": session_id,
        "kg_id": _sessions[session_id]["kg_id"],
        "items": turns[start:start + page_size],
        "total": total, "page": page, "page_size": page_size,
    })


@app.get("/api/v1/qa/sessions/{session_id}/turns/{turn_id}")
async def get_turn(session_id: str, turn_id: str):
    turns = _turns.get(session_id, [])
    turn = next((t for t in turns if t["turn_id"] == turn_id), None)
    if not turn:
        raise HTTPException(404, f"turn 不存在：{turn_id}")
    return _resp(turn)


@app.get("/api/v1/qa/sessions")
async def list_sessions(kg_id: str = "", page: int = 1, page_size: int = 20):
    items = [s for s in _sessions.values() if not kg_id or s["kg_id"] == kg_id]
    total = len(items)
    start = (page - 1) * page_size
    return _resp({"items": items[start:start + page_size], "total": total, "page": page, "page_size": page_size})


@app.delete("/api/v1/qa/sessions/{session_id}")
async def delete_session(session_id: str):
    if session_id not in _sessions:
        raise HTTPException(404, f"会话不存在：{session_id}")
    with _lock:
        _sessions.pop(session_id, None)
        _turns.pop(session_id, None)
    return _resp({"session_id": session_id, "deleted": True})


# ════════════════════════════════════════════════════════════════════════════
# 启动入口
# ════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=5000, reload=True)
