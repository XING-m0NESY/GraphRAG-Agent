"""RAG Service — hybrid BM25 + semantic retrieval (RRF), generation via DeepSeek."""
from __future__ import annotations
import json
import pickle
from pathlib import Path
from typing import AsyncGenerator

import numpy as np
from rank_bm25 import BM25Okapi
import jieba

from app.config import settings
from app.db import store

# ---------- local embedding model (lazy-loaded) ----------

_embed_model = None

def _get_embed_model():
    global _embed_model
    if _embed_model is None:
        from sentence_transformers import SentenceTransformer
        _embed_model = SentenceTransformer(settings.EMBEDDING_MODEL_NAME)
    return _embed_model


# ---------- chunking ----------

def _chunk_text(text: str, chunk_size: int = 512, overlap: int = 64) -> list[str]:
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunks.append(text[start:end])
        start += chunk_size - overlap
    return [c for c in chunks if c.strip()]


# ---------- embedding ----------

def _embed(texts: list[str]) -> list[list[float]]:
    model = _get_embed_model()
    return model.encode(texts, convert_to_numpy=True).tolist()


# ---------- tokenization ----------

def _tokenize(text: str) -> list[str]:
    return list(jieba.cut(text))


# ---------- index build ----------

def build_rag_index(kg_id: str, pages: list[dict], kg_dir: Path) -> None:
    """Build ChromaDB vector index + BM25 index from pages."""
    import chromadb

    rag_dir = kg_dir / "rag"
    rag_dir.mkdir(parents=True, exist_ok=True)

    all_chunks: list[dict] = []
    for page in pages:
        text = page.get("text", "")
        if not text.strip():
            continue
        page_idx = page.get("page_idx", 0)
        doc_id = f"page_{page_idx:04d}"
        for i, chunk_text in enumerate(_chunk_text(text)):
            all_chunks.append({
                "chunk_id": f"{doc_id}_chunk_{i:03d}",
                "text": chunk_text,
                "doc_id": doc_id,
                "page_idx": page_idx,
            })

    if not all_chunks:
        return

    (rag_dir / "chunks.json").write_text(
        json.dumps(all_chunks, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # --- ChromaDB (cosine similarity) ---
    chroma_path = str(rag_dir / "chroma")
    chroma_client = chromadb.PersistentClient(path=chroma_path)
    try:
        chroma_client.delete_collection(kg_id)
    except Exception:
        pass
    collection = chroma_client.create_collection(
        kg_id, metadata={"hnsw:space": "cosine"}
    )

    batch_size = 100
    for i in range(0, len(all_chunks), batch_size):
        batch = all_chunks[i : i + batch_size]
        embeddings = _embed([c["text"] for c in batch])
        collection.add(
            ids=[c["chunk_id"] for c in batch],
            documents=[c["text"] for c in batch],
            embeddings=embeddings,
            metadatas=[{"doc_id": c["doc_id"], "page_idx": c["page_idx"]} for c in batch],
        )

    # --- BM25 ---
    tokenized = [_tokenize(c["text"]) for c in all_chunks]
    bm25 = BM25Okapi(tokenized)
    with open(rag_dir / "bm25.pkl", "wb") as f:
        pickle.dump({"bm25": bm25, "chunk_ids": [c["chunk_id"] for c in all_chunks]}, f)


# ---------- retrieval ----------

def _load_chunk_map(kg_dir: Path) -> dict[str, dict]:
    data = json.loads((kg_dir / "rag" / "chunks.json").read_text(encoding="utf-8"))
    return {c["chunk_id"]: c for c in data}


def _rrf_merge(ranked_lists: list[list[str]], k: int = 60) -> list[str]:
    scores: dict[str, float] = {}
    for lst in ranked_lists:
        for rank, doc_id in enumerate(lst):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores, key=lambda x: -scores[x])


def hybrid_search(kg_id: str, query: str, kg_dir: Path, top_k: int = 5) -> list[dict]:
    """BM25 + semantic search fused with RRF. Returns top-k chunks."""
    import chromadb

    chunk_map = _load_chunk_map(kg_dir)
    n_chunks = len(chunk_map)
    fetch = min(top_k * 3, n_chunks)

    # semantic
    query_emb = _embed([query])[0]
    chroma_client = chromadb.PersistentClient(path=str(kg_dir / "rag" / "chroma"))
    collection = chroma_client.get_collection(kg_id)
    sem_results = collection.query(query_embeddings=[query_emb], n_results=fetch)
    sem_ids: list[str] = sem_results["ids"][0] if sem_results["ids"] else []

    # BM25
    with open(kg_dir / "rag" / "bm25.pkl", "rb") as f:
        bm25_data = pickle.load(f)
    bm25: BM25Okapi = bm25_data["bm25"]
    chunk_ids: list[str] = bm25_data["chunk_ids"]
    scores = bm25.get_scores(_tokenize(query))
    bm25_ids = [chunk_ids[i] for i in np.argsort(scores)[::-1][:fetch]]

    merged = _rrf_merge([bm25_ids, sem_ids])[:top_k]
    return [chunk_map[cid] for cid in merged if cid in chunk_map]


def _kg_dir(kg_id: str) -> Path:
    meta = store.get_kg(kg_id)
    if not meta:
        raise KeyError(f"KG 不存在：{kg_id}")
    return Path(meta["output_dir"])


# ---------- generation ----------

RAG_SYSTEM_PROMPT = """你是一个文档问答助手。根据下方检索到的原文片段回答用户问题，给出中文答案。
规则：
1. 只使用检索片段中的信息
2. 如果片段中没有相关信息，如实告知
3. 给出结构化中文 Markdown 答案，标注来源页码"""


def _build_context(chunks: list[dict]) -> str:
    parts = []
    for i, c in enumerate(chunks):
        parts.append(f"[片段 {i + 1}]（第 {c['page_idx'] + 1} 页）\n{c['text']}")
    return "\n\n".join(parts)


def _chunks_to_evidence(chunks: list[dict]) -> list[dict]:
    return [
        {
            "document_id": c["doc_id"],
            "page_idx": c["page_idx"],
            "bbox": [],
            "alignment_status": None,
            "grounded": True,
            "source_text": c["text"][:500],
        }
        for c in chunks
    ]


def run_rag_sync(kg_id: str, question: str) -> tuple[str, list[dict]]:
    """Synchronous RAG QA. Returns (answer, evidence)."""
    from openai import OpenAI
    kg_dir = _kg_dir(kg_id)
    chunks = hybrid_search(kg_id, question, kg_dir)
    context = _build_context(chunks)

    client = OpenAI(api_key=settings.DEEPSEEK_API_KEY, base_url=settings.DEEPSEEK_BASE_URL)
    resp = client.chat.completions.create(
        model=settings.DEEPSEEK_MODEL_ID,
        messages=[
            {"role": "system", "content": RAG_SYSTEM_PROMPT},
            {"role": "user", "content": f"检索到的相关片段：\n{context}\n\n问题：{question}"},
        ],
        temperature=settings.LLM_TEMPERATURE,
    )
    answer = resp.choices[0].message.content or ""
    return answer, _chunks_to_evidence(chunks)


async def run_rag_stream(kg_id: str, question: str) -> AsyncGenerator[dict, None]:
    """Async generator yielding SSE-style event dicts."""
    import asyncio

    loop = asyncio.get_event_loop()
    kg_dir = _kg_dir(kg_id)

    # retrieval (blocking → run in executor)
    chunks = await loop.run_in_executor(None, lambda: hybrid_search(kg_id, question, kg_dir))
    evidence = _chunks_to_evidence(chunks)

    yield {
        "event": "rag_retrieval",
        "data": {
            "chunks": [
                {"chunk_id": c["chunk_id"], "doc_id": c["doc_id"],
                 "page_idx": c["page_idx"], "text": c["text"][:300]}
                for c in chunks
            ]
        },
    }

    context = _build_context(chunks)
    from openai import OpenAI
    client = OpenAI(api_key=settings.DEEPSEEK_API_KEY, base_url=settings.DEEPSEEK_BASE_URL)

    stream = await loop.run_in_executor(
        None,
        lambda: client.chat.completions.create(
            model=settings.DEEPSEEK_MODEL_ID,
            messages=[
                {"role": "system", "content": RAG_SYSTEM_PROMPT},
                {"role": "user", "content": f"检索到的相关片段：\n{context}\n\n问题：{question}"},
            ],
            temperature=settings.LLM_TEMPERATURE,
            stream=True,
        ),
    )

    full_answer = ""
    for chunk in stream:
        token = chunk.choices[0].delta.content or ""
        if token:
            full_answer += token
            yield {"event": "answer_token", "data": {"token": token}}

    yield {"event": "answer_done", "data": {"full_answer": full_answer, "evidence": evidence, "agent_steps_count": 0}}
    yield {"event": "done", "data": {}}


# ---------- inspector helpers ----------

def get_chunks(kg_id: str, page: int = 1, page_size: int = 20, keyword: str = "") -> dict:
    """Return paginated chunk list for the RAG inspector."""
    kg_dir = _kg_dir(kg_id)
    chunks_path = kg_dir / "rag" / "chunks.json"
    if not chunks_path.exists():
        return {"items": [], "total": 0, "page": page, "page_size": page_size, "has_index": False}

    all_chunks: list[dict] = json.loads(chunks_path.read_text(encoding="utf-8"))
    if keyword:
        kw = keyword.lower()
        all_chunks = [c for c in all_chunks if kw in c.get("text", "").lower()]

    total = len(all_chunks)
    start = (page - 1) * page_size
    items = [
        {
            "chunk_id": c["chunk_id"],
            "doc_id": c["doc_id"],
            "page_idx": c["page_idx"],
            "text_preview": c["text"][:200],
            "char_count": len(c["text"]),
        }
        for c in all_chunks[start : start + page_size]
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size, "has_index": True}


def retrieve_with_scores(kg_id: str, query: str, top_k: int = 5) -> dict:
    """Run hybrid retrieval and return per-chunk BM25 / semantic / RRF scores."""
    import chromadb

    kg_dir = _kg_dir(kg_id)
    chunk_map = _load_chunk_map(kg_dir)
    n_chunks = len(chunk_map)
    fetch = min(top_k * 4, n_chunks)

    # --- semantic ---
    query_emb = _embed([query])[0]
    chroma_client = chromadb.PersistentClient(path=str(kg_dir / "rag" / "chroma"))
    collection = chroma_client.get_collection(kg_id)
    sem_res = collection.query(query_embeddings=[query_emb], n_results=fetch)
    sem_ids: list[str] = sem_res["ids"][0] if sem_res["ids"] else []
    sem_dists: list[float] = sem_res["distances"][0] if sem_res["distances"] else []
    # cosine distance → similarity (0-1)
    sem_sim_map = {cid: round(max(0.0, 1.0 - dist), 4) for cid, dist in zip(sem_ids, sem_dists)}
    sem_rank_map = {cid: rank for rank, cid in enumerate(sem_ids)}

    # --- BM25 ---
    with open(kg_dir / "rag" / "bm25.pkl", "rb") as f:
        bm25_data = pickle.load(f)
    bm25: BM25Okapi = bm25_data["bm25"]
    chunk_ids: list[str] = bm25_data["chunk_ids"]
    raw_scores = bm25.get_scores(_tokenize(query))
    sorted_indices = np.argsort(raw_scores)[::-1]
    bm25_ids = [chunk_ids[i] for i in sorted_indices[:fetch]]
    bm25_raw = [float(raw_scores[i]) for i in sorted_indices[:fetch]]
    max_score = max(bm25_raw) if bm25_raw else 1.0
    bm25_norm_map = {cid: round(s / max(max_score, 1e-9), 4) for cid, s in zip(bm25_ids, bm25_raw)}
    bm25_rank_map = {cid: rank for rank, cid in enumerate(bm25_ids)}

    # --- RRF ---
    k = 60
    candidates = list(set(bm25_ids) | set(sem_ids))
    rrf_scores: dict[str, float] = {}
    for cid in candidates:
        s = 0.0
        if cid in bm25_rank_map:
            s += 1.0 / (k + bm25_rank_map[cid] + 1)
        if cid in sem_rank_map:
            s += 1.0 / (k + sem_rank_map[cid] + 1)
        rrf_scores[cid] = s

    rrf_sorted = sorted(rrf_scores, key=lambda x: -rrf_scores[x])
    selected_ids = set(rrf_sorted[:top_k])

    results = []
    for cid in rrf_sorted[: top_k * 2]:
        c = chunk_map.get(cid, {})
        results.append({
            "chunk_id": cid,
            "doc_id": c.get("doc_id", ""),
            "page_idx": c.get("page_idx", 0),
            "text_preview": c.get("text", "")[:250],
            "bm25_score": bm25_norm_map.get(cid, 0.0),
            "bm25_rank": bm25_rank_map.get(cid, -1),
            "semantic_score": sem_sim_map.get(cid, 0.0),
            "semantic_rank": sem_rank_map.get(cid, -1),
            "rrf_score": round(rrf_scores.get(cid, 0.0), 6),
            "selected": cid in selected_ids,
        })

    return {
        "query": query,
        "total_chunks": n_chunks,
        "top_k": top_k,
        "results": results,
    }
