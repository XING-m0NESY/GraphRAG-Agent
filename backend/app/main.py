from __future__ import annotations
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from app.config import settings
from app.db import store
from app.routers import documents, index, kg, qa, rag, system


def _scan_output_kgs() -> int:
    """Scan output directory and register any KGs not yet in memory store."""
    output_dir = settings.output_path
    count = 0
    existing_ids = {k["kg_id"] for k in store.list_kgs()}
    for d in sorted(output_dir.iterdir(), reverse=True):
        if not d.is_dir():
            continue
        kg_id = d.name if d.name.startswith("kg_") else f"kg_{d.name}"
        if kg_id in existing_ids:
            continue
        nodes_path = d / "nodes.json"
        if not nodes_path.exists():
            continue
        try:
            nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
            edges_path = d / "edges.json"
            edges = json.loads(edges_path.read_text(encoding="utf-8")) if edges_path.exists() else []
            et: dict[str, int] = {}
            for n in nodes:
                t = n.get("entity_type") or n.get("attributes", {}).get("entity_type", "Unknown")
                et[t] = et.get(t, 0) + 1
            rl = list({e.get("relation", "") for e in edges})
            grounded = sum(1 for n in nodes if any(p.get("grounded") for p in n.get("provenance", [])))
            gp = round(grounded / max(len(nodes), 1) * 100, 1)
            meta = {
                "kg_id": kg_id,
                "kg_name": d.name,
                "source_file_id": None,
                "source_filename": None,
                "output_dir": str(d),
                "node_count": len(nodes),
                "edge_count": len(edges),
                "document_count": 1,
                "entity_type_distribution": et,
                "entity_types": et,
                "relation_types": rl,
                "grounded_percent": gp,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            store.save_kg(kg_id, meta)
            count += 1
        except Exception:
            pass
    return count


@asynccontextmanager
async def lifespan(application: FastAPI):
    n = _scan_output_kgs()
    if n:
        print(f"[startup] Auto-registered {n} KG(s) from output directory")
    yield


app = FastAPI(
    title="GraphRAG-Agent API",
    version="1.0.0",
    description="多模态 RAG 问答系统后端 API",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(documents.router, prefix="/api/v1")
app.include_router(index.router,     prefix="/api/v1")
app.include_router(kg.router,        prefix="/api/v1")
app.include_router(qa.router,        prefix="/api/v1")
app.include_router(rag.router,       prefix="/api/v1")
app.include_router(system.router,    prefix="/api/v1")


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse(url="/docs")
