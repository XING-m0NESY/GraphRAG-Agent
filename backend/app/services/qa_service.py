"""QA Service — ReAct agent using DeepSeek via OpenAI-compatible API."""
from __future__ import annotations
import json
import re
import time
from typing import AsyncGenerator

def _clean_answer(text: str) -> str:
    """Strip DeepSeek DSML / XML tool-call markup that sometimes leaks into content."""
    # Remove entire <|DSML|tool_calls>...</|DSML|tool_calls> blocks
    text = re.sub(
        r'<\s*/?\s*(?:\|+\s*)+DSML\s*(?:\|\s*)+tool_calls[^>]*>.*?<\s*/\s*(?:\|+\s*)+DSML\s*(?:\|\s*)+tool_calls[^>]*>',
        '', text, flags=re.DOTALL | re.IGNORECASE
    )
    # Remove any remaining individual DSML tags (opening or closing)
    text = re.sub(r'<\s*/?\s*(?:\|+\s*)+DSML[^>]*>', '', text, flags=re.DOTALL | re.IGNORECASE)
    # Remove plain tool_calls / invoke / parameter tags
    text = re.sub(r'<\s*/?\s*(?:tool_calls|invoke|parameter)\b[^>]*>', '', text, flags=re.DOTALL | re.IGNORECASE)
    return text.strip()

from openai import OpenAI

from app.config import settings
from app.services import kg_service


SYSTEM_PROMPT = """你是一个知识图谱问答助手。使用提供的工具查询知识图谱，然后给出中文答案。

严格规则（必须遵守）：
1. 【必须】第一步调用 get_graph_summary，获取图谱中真实存在的节点数、实体类型和关系类型
2. 【必须】使用 search_entities 搜索实体时，只使用 get_graph_summary 返回的实际实体类型作为关键词
3. 【禁止】使用 e1/e2/e3 等虚构 node_id，只能使用 search_entities 返回的真实 node_id
4. 获取关系时只对真实存在的 node_id 调用 get_entity_relations
5. 用 lookup_source 查看原文（document_id 格式为 page_NNNN）
6. 最终给出结构化中文 Markdown 答案

如果图谱中节点为 0，直接告知用户"图谱为空，请重新上传文档构建图谱"。"""


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_graph_summary",
            "description": "获取知识图谱概览：节点数、边数、实体类型分布、关系类型列表",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_entities",
            "description": "模糊搜索实体（按 label / node_id / entity_type 打分排序）",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "搜索关键词"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_entity_relations",
            "description": "获取指定节点的出边和入边（所有直接关系）",
            "parameters": {
                "type": "object",
                "properties": {"node_id": {"type": "string", "description": "节点 ID"}},
                "required": ["node_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_path",
            "description": "查询两个节点之间的最短路径",
            "parameters": {
                "type": "object",
                "properties": {
                    "from_node_id": {"type": "string"},
                    "to_node_id": {"type": "string"},
                },
                "required": ["from_node_id", "to_node_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_source",
            "description": "查看原始文档文本（document_id 格式：page_0000）",
            "parameters": {
                "type": "object",
                "properties": {"document_id": {"type": "string"}},
                "required": ["document_id"],
            },
        },
    },
]


def _get_client() -> OpenAI:
    return OpenAI(api_key=settings.DEEPSEEK_API_KEY, base_url=settings.DEEPSEEK_BASE_URL)


def _call_tool(kg_id: str, name: str, args: dict) -> str:
    try:
        if name == "get_graph_summary":
            meta = kg_service._load(kg_id)
            nodes = meta["nodes"]
            edges = meta["edges"]
            et: dict[str, int] = {}
            for n in nodes:
                t = n.get("entity_type") or n.get("attributes", {}).get("entity_type", "Unknown")
                et[t] = et.get(t, 0) + 1
            rels = list({e.get("relation", "") for e in edges})
            return (
                f"知识图谱概览\n  节点总数 : {len(nodes)}\n  边  总数 : {len(edges)}\n"
                f"  实体类型 : {et}\n  关系类型 : {rels}"
            )
        elif name == "search_entities":
            r = kg_service.search_entities(kg_id, args.get("query", ""), limit=6)
            if not r["items"]:
                return "未找到匹配实体"
            lines = [f"找到 {r['matched_count']} 个匹配实体："]
            for item in r["items"]:
                lines.append(f"  • node_id='{item['node_id']}' label='{item['label']}' type='{item['entity_type']}' score={item['match_score']}")
            return "\n".join(lines)
        elif name == "get_entity_relations":
            r = kg_service.get_node_relations(kg_id, args.get("node_id", ""))
            lines = [f"=== 实体 [{r['node_id']}]（{r['label']}）的关系（出边 {r['out_edge_count']} / 入边 {r['in_edge_count']}）"]
            for e in r["out_edges"][:10]:
                lines.append(f"  → {e.get('relation','')} → {e.get('target_node_id','')} ({e.get('target_label','')})")
            for e in r["in_edges"][:10]:
                lines.append(f"  ← {e.get('relation','')} ← {e.get('source_node_id','')} ({e.get('source_label','')})")
            return "\n".join(lines)
        elif name == "find_path":
            r = kg_service.find_path(kg_id, args.get("from_node_id", ""), args.get("to_node_id", ""))
            if r.get("path_length") is None:
                return r.get("message", "无路径")
            hops = r["hops"]
            return " → ".join(f"{h['from_label']}({h['relation']})" for h in hops) + f" → {hops[-1]['to_label']}" if hops else "同一节点"
        elif name == "lookup_source":
            r = kg_service.get_source(kg_id, args.get("document_id", ""))
            return f"[原文 {r['document_id']}]\n{r['text'][:800]}"
        else:
            return f"未知工具：{name}"
    except Exception as e:
        return f"工具调用失败：{e}"


def run_agent_sync(
    kg_id: str, question: str, system_prompt_override: str | None = None
) -> tuple[str, list[dict], list[dict]]:
    """Run the ReAct agent synchronously. Returns (answer, agent_steps, evidence)."""
    kg_service.ensure_loaded(kg_id)
    client = _get_client()
    sys_prompt = system_prompt_override or SYSTEM_PROMPT
    messages: list[dict] = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": question},
    ]

    agent_steps: list[dict] = []
    evidence: list[dict] = []
    step = 0
    max_steps = 10

    while step < max_steps:
        resp = client.chat.completions.create(
            model=settings.DEEPSEEK_MODEL_ID,
            messages=messages,
            tools=TOOLS,
            tool_choice="auto",
            temperature=settings.LLM_TEMPERATURE,
        )
        msg = resp.choices[0].message
        messages.append(msg.model_dump(exclude_unset=True))

        if not msg.tool_calls:
            answer = msg.content or ""
            return answer, agent_steps, evidence

        for tc in msg.tool_calls:
            step += 1
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except Exception:
                args = {}

            agent_steps.append({
                "step": step,
                "tool_name": name,
                "tool_input": json.dumps(args, ensure_ascii=False),
                "tool_output_preview": "",
            })

            output = _call_tool(kg_id, name, args)
            agent_steps[-1]["tool_output_preview"] = output[:300]

            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": output,
            })

            if name == "lookup_source":
                try:
                    doc_id = args.get("document_id", "")
                    src = kg_service.get_source(kg_id, doc_id)
                    evidence.append({
                        "document_id": doc_id,
                        "page_idx": src["page_idx"],
                        "bbox": [],
                        "alignment_status": None,
                        "grounded": True,
                        "source_text": src["text"][:500],
                    })
                except Exception:
                    pass

    answer = messages[-1].get("content", "已达到最大推理步数，无法给出答案") if messages else ""
    return answer, agent_steps, evidence


async def run_agent_stream(
    kg_id: str, question: str, system_prompt_override: str | None = None
) -> AsyncGenerator[dict, None]:
    """Async generator yielding SSE-style event dicts."""
    import asyncio

    loop = asyncio.get_event_loop()

    kg_service.ensure_loaded(kg_id)
    client = _get_client()
    sys_prompt = system_prompt_override or SYSTEM_PROMPT
    messages: list[dict] = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": question},
    ]
    agent_steps: list[dict] = []
    evidence: list[dict] = []
    step = 0
    max_steps = 20
    force_answer_after = 15

    while step < max_steps:
        tc_choice = "none" if step >= force_answer_after else "auto"
        resp = await loop.run_in_executor(
            None,
            lambda: client.chat.completions.create(
                model=settings.DEEPSEEK_MODEL_ID,
                messages=messages,
                tools=TOOLS,
                tool_choice=tc_choice,
                temperature=settings.LLM_TEMPERATURE,
            ),
        )
        msg = resp.choices[0].message
        messages.append(msg.model_dump(exclude_unset=True))

        if not msg.tool_calls:
            answer = _clean_answer(msg.content or "")
            for char in answer:
                yield {"event": "answer_token", "data": {"token": char}}
            yield {"event": "answer_done", "data": {
                "full_answer": answer,
                "evidence": evidence,
                "agent_steps_count": len(agent_steps),
            }}
            yield {"event": "done", "data": {}}
            return

        for tc in msg.tool_calls:
            step += 1
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except Exception:
                args = {}

            yield {"event": "agent_thinking", "data": {
                "step": step, "tool_name": name,
                "tool_input": json.dumps(args, ensure_ascii=False), "status": "calling",
            }}

            output = await loop.run_in_executor(None, lambda: _call_tool(kg_id, name, args))

            yield {"event": "agent_observation", "data": {
                "step": step, "tool_name": name, "tool_output": output,
            }}

            agent_steps.append({
                "step": step,
                "tool_name": name,
                "tool_input": json.dumps(args, ensure_ascii=False),
                "tool_output_preview": output[:300],
            })

            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": output,
            })

            if name == "lookup_source":
                try:
                    doc_id = args.get("document_id", "")
                    src = kg_service.get_source(kg_id, doc_id)
                    evidence.append({
                        "document_id": doc_id,
                        "page_idx": src["page_idx"],
                        "bbox": [],
                        "alignment_status": None,
                        "grounded": True,
                        "source_text": src["text"][:500],
                    })
                except Exception:
                    pass

    # Force a final answer after exhausting steps
    try:
        resp = await loop.run_in_executor(
            None,
            lambda: client.chat.completions.create(
                model=settings.DEEPSEEK_MODEL_ID,
                messages=messages + [{"role": "user", "content": "请根据已收集的信息，直接给出最终答案。"}],
                tools=TOOLS,
                tool_choice="none",
                temperature=settings.LLM_TEMPERATURE,
            ),
        )
        answer = _clean_answer(resp.choices[0].message.content or "") or "已达到最大推理步数，无法给出完整答案。"
    except Exception:
        answer = "已达到最大推理步数，无法给出完整答案。"
    for char in answer:
        yield {"event": "answer_token", "data": {"token": char}}
    yield {"event": "answer_done", "data": {"full_answer": answer, "evidence": evidence, "agent_steps_count": len(agent_steps)}}
    yield {"event": "done", "data": {}}
