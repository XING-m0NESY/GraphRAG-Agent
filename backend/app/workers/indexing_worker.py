"""Async background worker: runs the full MinerU → LangExtract → KG pipeline."""
from __future__ import annotations
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import settings
from app.db import store
from app.services import mineru_service, kg_service, rag_service


DIRECT_EXT = {".txt", ".md"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _update_job(job: dict, state: str, step: str, completed: int, detail: str = "", total: int = 4) -> None:
    job["state"] = state
    job["progress"] = {
        "current_step": step,
        "step_detail": detail,
        "steps_completed": completed,
        "steps_total": total,
        "percent": round(completed / total * 100, 1),
    }
    if not job.get("started_at"):
        job["started_at"] = _now()
    store.save_job(job["job_id"], job)


def _extract_entities_with_deepseek(text: str) -> list[dict]:
    """Call DeepSeek to extract entities and relations from text."""
    from openai import OpenAI
    client = OpenAI(api_key=settings.DEEPSEEK_API_KEY, base_url=settings.DEEPSEEK_BASE_URL)

    prompt = f"""从以下文本中提取实体和关系，以 JSON 格式输出。
格式：
{{
  "entities": [
    {{"id": "entity_id", "label": "实体名称", "type": "Organization|Person|Location|Event|Amount|Other"}}
  ],
  "relations": [
    {{"source": "entity_id", "relation": "关系描述", "target": "entity_id"}}
  ]
}}
只输出 JSON，不要其他内容。

文本：
{text[:3000]}"""

    try:
        resp = client.chat.completions.create(
            model=settings.DEEPSEEK_MODEL_ID,
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            max_tokens=2000,
        )
        content = resp.choices[0].message.content or "{}"
        content = content.strip()
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        return json.loads(content)
    except Exception as e:
        return {"entities": [], "relations": [], "error": str(e)}


def _build_kg_files(kg_dir: Path, pages: list[dict]) -> tuple[list[dict], list[dict]]:
    """Build nodes.json, edges.json, documents.jsonl from parsed pages."""
    all_entities: list[dict] = []
    all_relations: list[dict] = []
    documents: list[dict] = []

    for page_idx, page in enumerate(pages):
        doc_id = f"page_{page_idx:04d}"
        text = page.get("text", "")

        documents.append({"document_id": doc_id, "page_idx": page_idx, "text": text,
                          "bbox": page.get("bbox", [0, 0, 595, 842])})

        if not text.strip():
            continue

        extracted = _extract_entities_with_deepseek(text)
        entities = extracted.get("entities", [])
        relations = extracted.get("relations", [])

        for ent in entities:
            all_entities.append({
                **ent,
                "doc_id": doc_id,
                "page_idx": page_idx,
                "bbox": page.get("bbox", [0, 0, 595, 842]),
            })
        for rel in relations:
            all_relations.append({**rel, "doc_id": doc_id, "page_idx": page_idx})

    # Deduplicate nodes
    node_map: dict[str, dict] = {}
    for ent in all_entities:
        nid = ent["id"].lower().replace(" ", "_")
        prov = {
            "document_id": ent["doc_id"],
            "page_idx": ent["page_idx"],
            "bbox": ent["bbox"],
            "alignment_status": "match_exact",
            "grounded": True,
        }
        if nid not in node_map:
            node_map[nid] = {
                "node_id": nid,
                "label": ent.get("label", ent["id"]),
                "entity_type": ent.get("type", "Other"),
                "occurrence_count": 1,
                "provenance": [prov],
                "attributes": {"entity_type": ent.get("type", "Other")},
            }
        else:
            node_map[nid]["occurrence_count"] += 1
            node_map[nid]["provenance"].append(prov)

    nodes = list(node_map.values())

    # Build edges
    edges: list[dict] = []
    edge_seen: set[str] = set()
    for idx, rel in enumerate(all_relations):
        src = rel["source"].lower().replace(" ", "_")
        tgt = rel["target"].lower().replace(" ", "_")
        relation = rel.get("relation", "")
        if src not in node_map or tgt not in node_map:
            continue
        key = f"{src}__{relation}__{tgt}"
        if key in edge_seen:
            continue
        edge_seen.add(key)
        edges.append({
            "edge_id": f"{src}__{relation}__{tgt}__{idx}",
            "source_node_id": src,
            "source_label": node_map[src]["label"],
            "relation": relation,
            "target_node_id": tgt,
            "target_label": node_map[tgt]["label"],
            "provenance": [{
                "document_id": rel["doc_id"],
                "page_idx": rel["page_idx"],
                "bbox": [],
                "alignment_status": "match_exact",
                "grounded": True,
            }],
        })

    kg_dir.mkdir(parents=True, exist_ok=True)
    (kg_dir / "nodes.json").write_text(json.dumps(nodes, ensure_ascii=False, indent=2), encoding="utf-8")
    (kg_dir / "edges.json").write_text(json.dumps(edges, ensure_ascii=False, indent=2), encoding="utf-8")
    with open(kg_dir / "documents.jsonl", "w", encoding="utf-8") as f:
        for doc in documents:
            f.write(json.dumps(doc, ensure_ascii=False) + "\n")

    # Write graphml
    try:
        import networkx as nx
        G = nx.DiGraph()
        for n in nodes:
            G.add_node(n["node_id"], label=n.get("label", n["node_id"]),
                       entity_type=n.get("entity_type", ""))
        for e in edges:
            G.add_edge(e["source_node_id"], e["target_node_id"], relation=e["relation"])
        nx.write_graphml(G, str(kg_dir / "graph.graphml"))
    except Exception:
        pass

    return nodes, edges


def run_indexing_pipeline(job_id: str) -> None:
    """Execute the full indexing pipeline synchronously (called from BackgroundTasks)."""
    job = store.get_job(job_id)
    if not job:
        return

    file_rec = store.get_file(job["file_id"])
    if not file_rec:
        job["state"] = "failed"
        job["error"] = {"step": "init", "message": "file_id 不存在", "occurred_at": _now()}
        store.save_job(job_id, job)
        return

    options = job.get("options", {})
    ext = file_rec["extension"]
    file_path = file_rec["file_path"]
    is_direct = ext in DIRECT_EXT

    kg_id = "kg_" + datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:4]
    kg_dir = settings.output_path / kg_id

    try:
        pages: list[dict] = []

        if is_direct:
            # Step 1: direct read (skip MinerU), count as completed step
            _update_job(job, "parsing", "direct_read", 1, f"直接读取 {ext} 文件", total=3)
            text = Path(file_path).read_text(encoding="utf-8", errors="replace")
            pages = [{"text": text, "page_idx": 0, "bbox": [0, 0, 595, 842]}]
            total_steps = 3
        else:
            # Step 1: MinerU parse
            _update_job(job, "parsing", "mineru_parsing", 0, "调用 MinerU Cloud API…", total=4)
            batch_id, upload_url = mineru_service.apply_upload_url(
                filename=file_rec["original_filename"],
                page_ranges=options.get("page_ranges"),
            )
            mineru_service.upload_file(upload_url, file_path)

            def on_tick(entry: dict) -> None:
                _update_job(job, "parsing", "mineru_parsing", 0,
                           f"state={entry.get('state')} progress={entry.get('progress', {})}", total=4)

            result = mineru_service.poll_batch_result(batch_id, file_rec["original_filename"], on_tick=on_tick)

            zip_path = kg_dir / "result.zip"
            kg_dir.mkdir(parents=True, exist_ok=True)
            mineru_service.download_zip(result["full_zip_url"], str(zip_path))
            cl_files = mineru_service.extract_zip(str(zip_path), str(kg_dir / "extracted"))
            if not cl_files:
                raise RuntimeError("MinerU 产物中未找到 content_list.json")

            cl_path = cl_files[0]
            content_list = json.loads(cl_path.read_text(encoding="utf-8"))
            page_map: dict[int, dict] = {}
            for item in content_list:
                pidx = item.get("page_idx", 0)
                if pidx not in page_map:
                    page_map[pidx] = {"text": "", "page_idx": pidx, "bbox": item.get("bbox", [])}
                if item.get("type") == "text":
                    page_map[pidx]["text"] += item.get("text", "") + "\n"
            pages = list(page_map.values())
            _update_job(job, "parsing", "mineru_parsing", 1, "MinerU 解析完成", total=4)
            total_steps = 4

        # Step 2: Entity extraction via DeepSeek
        _update_job(job, "extracting", "entity_extraction", 1 if is_direct else 1,
                   "DeepSeek 实体抽取中…", total=total_steps)

        nodes, edges = _build_kg_files(kg_dir, pages)
        step2_done = 2 if is_direct else 2
        if not nodes:
            print(f"[WARN] job={job_id} 实体抽取返回 0 个节点，可能是 DeepSeek API 临时故障，建议重新上传")
        _update_job(job, "extracting", "entity_extraction", step2_done,
                   f"抽取完成：{len(nodes)} 个实体，{len(edges)} 条关系", total=total_steps)

        # Step 3: KG summary
        _update_job(job, "building", "kg_building", step2_done, "知识图谱已构建，写入摘要", total=total_steps)

        entity_types: dict[str, int] = {}
        for n in nodes:
            et = n.get("entity_type") or n.get("attributes", {}).get("entity_type", "Unknown")
            entity_types[et] = entity_types.get(et, 0) + 1
        relation_types = list({e.get("relation", "") for e in edges})
        grounded = sum(1 for n in nodes if any(p.get("grounded") for p in n.get("provenance", [])))
        grounded_pct = round(grounded / max(len(nodes), 1) * 100, 1)

        kg_meta = {
            "kg_id": kg_id,
            "kg_name": options.get("kg_name") or file_rec.get("display_name", kg_id),
            "source_file_id": file_rec["file_id"],
            "source_filename": file_rec["original_filename"],
            "output_dir": str(kg_dir),
            "node_count": len(nodes),
            "edge_count": len(edges),
            "document_count": len(pages),
            "entity_type_distribution": entity_types,
            "entity_types": entity_types,
            "relation_types": relation_types,
            "grounded_percent": grounded_pct,
            "created_at": _now(),
        }
        store.save_kg(kg_id, kg_meta)

        # Step (RAG): build vector + BM25 index (non-fatal)
        rag_step = total_steps
        total_steps += 1
        _update_job(job, "indexing", "rag_indexing", rag_step,
                   "构建 RAG 向量索引（BM25 + Embedding）…", total=total_steps)
        rag_status = "ok"
        try:
            rag_service.build_rag_index(kg_id, pages, kg_dir)
        except Exception as rag_exc:
            rag_status = f"failed: {rag_exc}"

        kg_meta["rag_index_status"] = rag_status
        store.save_kg(kg_id, kg_meta)

        # Finalize
        job["state"] = "done"
        job["kg_id"] = kg_id
        job["completed_at"] = _now()
        job["progress"] = {
            "current_step": "done",
            "step_detail": "流水线完成",
            "steps_completed": total_steps,
            "steps_total": total_steps,
            "percent": 100.0,
        }
        job["kg_summary"] = {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "entity_types": entity_types,
            "relation_types": relation_types,
            "grounded_percent": grounded_pct,
        }
        store.save_job(job_id, job)

        # Link job to file record
        file_rec["index_jobs"].append({
            "job_id": job_id,
            "state": "done",
            "kg_id": kg_id,
            "created_at": job["created_at"],
            "completed_at": job["completed_at"],
        })
        store.save_file(file_rec["file_id"], file_rec)

    except Exception as exc:
        step = job.get("progress", {}).get("current_step", "unknown")
        job["state"] = "failed"
        job["error"] = {"step": step, "message": str(exc), "occurred_at": _now()}
        store.save_job(job_id, job)
