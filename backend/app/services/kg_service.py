"""KG loading and querying — reads nodes.json / edges.json / documents.jsonl from output dir."""
from __future__ import annotations
import json
import time
from pathlib import Path

import networkx as nx

from app.config import settings
from app.db import store

# KG data cache: {kg_id: {"nodes": [...], "edges": [...], "docs": {...}, "G": nx.Graph, "loaded_at": float}}
_cache: dict[str, dict] = {}


def _cache_valid(kg_id: str) -> bool:
    entry = _cache.get(kg_id)
    if not entry:
        return False
    return (time.time() - entry["loaded_at"]) < settings.KG_CACHE_TTL_SECONDS


def _load(kg_id: str) -> dict:
    if _cache_valid(kg_id):
        return _cache[kg_id]

    meta = store.get_kg(kg_id)
    if not meta:
        raise FileNotFoundError(f"KG 不存在，请先运行索引任务：{kg_id}")

    kg_dir = Path(meta["output_dir"])
    if not kg_dir.exists():
        raise FileNotFoundError(f"KG 产物目录不存在：{kg_dir}")

    nodes_path = kg_dir / "nodes.json"
    edges_path = kg_dir / "edges.json"
    if not nodes_path.exists():
        raise FileNotFoundError(f"nodes.json 缺失：{nodes_path}")

    nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
    edges = json.loads(edges_path.read_text(encoding="utf-8")) if edges_path.exists() else []

    docs: dict[str, str] = {}
    docs_file = kg_dir / "documents.jsonl"
    if docs_file.exists():
        for line in docs_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                docs[d["document_id"]] = d.get("text", "")

    G = nx.DiGraph()
    for n in nodes:
        G.add_node(n["node_id"], label=n.get("label", n["node_id"]), **n.get("attributes", {}))
    for e in edges:
        G.add_edge(e["source_node_id"], e["target_node_id"],
                   relation=e.get("relation", ""), edge_id=e.get("edge_id", ""))

    entry = {"nodes": nodes, "edges": edges, "docs": docs, "G": G, "loaded_at": time.time()}
    _cache[kg_id] = entry
    return entry


def ensure_loaded(kg_id: str) -> None:
    _load(kg_id)


def get_nodes(kg_id: str, entity_type: str = "", page: int = 1, page_size: int = 50) -> dict:
    data = _load(kg_id)
    nodes = data["nodes"]
    if entity_type:
        nodes = [n for n in nodes if n.get("entity_type") == entity_type
                 or n.get("attributes", {}).get("entity_type") == entity_type]
    total = len(nodes)
    start = (page - 1) * page_size
    return {"items": nodes[start : start + page_size], "total": total, "page": page, "page_size": page_size}


def get_edges(
    kg_id: str,
    relation: str = "",
    source_node_id: str = "",
    target_node_id: str = "",
    page: int = 1,
    page_size: int = 50,
) -> dict:
    data = _load(kg_id)
    edges = data["edges"]
    if relation:
        edges = [e for e in edges if e.get("relation") == relation]
    if source_node_id:
        edges = [e for e in edges if e.get("source_node_id") == source_node_id]
    if target_node_id:
        edges = [e for e in edges if e.get("target_node_id") == target_node_id]
    total = len(edges)
    start = (page - 1) * page_size
    return {"items": edges[start : start + page_size], "total": total, "page": page, "page_size": page_size}


def search_entities(kg_id: str, q: str, limit: int = 6) -> dict:
    data = _load(kg_id)
    q_lower = q.lower()
    results = []
    for n in data["nodes"]:
        score = 0
        if q_lower in n.get("label", "").lower():
            score += 3
        if q_lower in n.get("node_id", "").lower():
            score += 2
        et = n.get("entity_type") or n.get("attributes", {}).get("entity_type", "")
        if q_lower in et.lower():
            score += 1
        if score > 0:
            results.append({
                "node_id": n["node_id"],
                "label": n.get("label", n["node_id"]),
                "entity_type": et,
                "occurrence_count": n.get("occurrence_count", 1),
                "match_score": score,
            })
    results.sort(key=lambda x: x["match_score"], reverse=True)
    return {"query": q, "matched_count": len(results), "items": results[:limit]}


def get_node_relations(kg_id: str, node_id: str) -> dict:
    data = _load(kg_id)
    out_edges = [e for e in data["edges"] if e.get("source_node_id") == node_id]
    in_edges = [e for e in data["edges"] if e.get("target_node_id") == node_id]
    node = next((n for n in data["nodes"] if n["node_id"] == node_id), None)
    label = node.get("label", node_id) if node else node_id
    return {
        "node_id": node_id,
        "label": label,
        "out_edges": out_edges,
        "in_edges": in_edges,
        "out_edge_count": len(out_edges),
        "in_edge_count": len(in_edges),
    }


def find_path(kg_id: str, from_node: str, to_node: str) -> dict:
    data = _load(kg_id)
    G = data["G"]
    base = {"from_node_id": from_node, "to_node_id": to_node}
    try:
        path = nx.shortest_path(G.to_undirected(), from_node, to_node)
        hops = []
        for i in range(len(path) - 1):
            src, dst = path[i], path[i + 1]
            edge_data = G.get_edge_data(src, dst) or G.get_edge_data(dst, src) or {}
            hops.append({
                "from_node_id": src,
                "from_label": G.nodes[src].get("label", src),
                "relation": edge_data.get("relation", ""),
                "to_node_id": dst,
                "to_label": G.nodes[dst].get("label", dst),
            })
        return {**base, "path_length": len(hops), "hops": hops}
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return {**base, "path_length": None, "hops": [], "message": "两节点之间不存在连通路径"}


def get_source(kg_id: str, document_id: str) -> dict:
    data = _load(kg_id)
    if document_id not in data["docs"]:
        raise KeyError(f"document_id 不存在：{document_id}")
    try:
        page_idx = int(document_id.replace("page_", ""))
    except Exception:
        page_idx = 0
    return {
        "kg_id": kg_id,
        "document_id": document_id,
        "page_idx": page_idx,
        "text": data["docs"][document_id],
    }


def build_summary_from_files(kg_id: str, kg_dir: Path, name: str | None = None) -> dict:
    """Build and store a KG summary by reading its output files."""
    nodes_path = kg_dir / "nodes.json"
    edges_path = kg_dir / "edges.json"
    nodes = json.loads(nodes_path.read_text(encoding="utf-8")) if nodes_path.exists() else []
    edges = json.loads(edges_path.read_text(encoding="utf-8")) if edges_path.exists() else []

    entity_types: dict[str, int] = {}
    for n in nodes:
        et = n.get("entity_type") or n.get("attributes", {}).get("entity_type", "Unknown")
        entity_types[et] = entity_types.get(et, 0) + 1

    relation_types = list({e.get("relation", "") for e in edges})
    grounded = sum(1 for n in nodes if any(p.get("grounded") for p in n.get("provenance", [])))
    grounded_pct = round(grounded / max(len(nodes), 1) * 100, 1)

    return {
        "node_count": len(nodes),
        "edge_count": len(edges),
        "entity_type_distribution": entity_types,
        "entity_types": entity_types,
        "relation_types": relation_types,
        "grounded_percent": grounded_pct,
    }


def invalidate_cache(kg_id: str) -> None:
    _cache.pop(kg_id, None)
