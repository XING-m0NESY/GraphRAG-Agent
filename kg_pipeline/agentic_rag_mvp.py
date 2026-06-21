"""
Agentic-RAG MVP — KG-only 问答链路
====================================
基于 BridgePipeline 产出（nodes.json / edges.json / graph.graphml / documents.jsonl）
无 Embedding / 无向量库，纯知识图谱结构化检索 + DeepSeek 推理。

LLM  : DeepSeek-chat via LangChain ChatOpenAI（OpenAI-compatible）
Agent: LangGraph create_react_agent（ReAct 模式）
工具  : 5 个 KG 工具（实体搜索 / 关系查询 / 路径推理 / 图谱概览 / 原文溯源）

用法
----
# 连通性测试（默认）
python agentic_rag_mvp.py

# 单次查询
python agentic_rag_mvp.py --question "OpenAI 和 Anthropic 之间有什么关系？"

# 指定 KG 输出目录
python agentic_rag_mvp.py --kg-dir output/20260616_154431
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import warnings

# Windows GBK 终端对 emoji/非 BMP 字符报错，强制 UTF-8 输出
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# langgraph 1.x 将 create_react_agent 标记为 deprecated，但仍可用，屏蔽警告
warnings.filterwarnings("ignore", category=DeprecationWarning, module="langgraph")

import networkx as nx
from dotenv import load_dotenv
from langchain_core.messages import SystemMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

# ── 加载 .env（优先读取 kg_pipeline/.env）─────────────────────────────
_HERE = pathlib.Path(__file__).resolve().parent
load_dotenv(_HERE / ".env")

# ── 配置（.env 优先，硬编码为兜底）──────────────────────────────────────
_API_KEY  = os.getenv("DEEPSEEK_API_KEY")
_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
_MODEL_ID = os.getenv("DEEPSEEK_MODEL_ID", "deepseek-chat")
_KG_DIR   = pathlib.Path(
    os.getenv("KG_OUTPUT_DIR",
              str(_HERE / "output" / "20260616_154431"))
)

# ── 全局 KG 数据（首次调用 _ensure_loaded() 时初始化）────────────────────
_NODES: list[dict] = []
_EDGES: list[dict] = []
_G: nx.MultiDiGraph | None = None
_DOCS: dict[str, str] = {}
_loaded = False


def _ensure_loaded() -> None:
    global _NODES, _EDGES, _G, _DOCS, _loaded
    if _loaded:
        return
    out = _KG_DIR
    if not out.exists():
        raise FileNotFoundError(
            f"KG 输出目录不存在: {out}\n"
            f"请先运行 run_pipeline.py 或通过 --kg-dir 指定正确路径"
        )
    _NODES = json.loads((out / "nodes.json").read_text("utf-8"))
    _EDGES = json.loads((out / "edges.json").read_text("utf-8"))
    _G     = nx.read_graphml(str(out / "graph.graphml"))
    for line in (out / "documents.jsonl").read_text("utf-8").splitlines():
        if line.strip():
            obj = json.loads(line)
            _DOCS[obj["document_id"]] = obj["text"]
    _loaded = True
    print(f"[KG] 已加载 {out.name}："
          f" {len(_NODES)} 节点 / {len(_EDGES)} 边 / {len(_DOCS)} 页文档")


# ════════════════════════════════════════════════════════════════════════
#  KG 工具（5 个）
# ════════════════════════════════════════════════════════════════════════

@tool
def search_entities(query: str) -> str:
    """在知识图谱中按名称或实体类型搜索实体节点（模糊匹配）。

    输入：自然语言关键词，例如 'OpenAI'、'Organization'、'Amount'。
    返回：匹配实体的 node_id、label、实体类型、出现次数。
    node_id 是后续工具的输入参数（小写字符串）。
    """
    _ensure_loaded()
    q = query.strip().lower()
    hits: list[tuple[int, dict]] = []
    for n in _NODES:
        score = 0
        if q in n["label"].lower():
            score += 3
        if q in n["node_id"].lower():
            score += 2
        if q in n["attributes"].get("entity_type", "").lower():
            score += 1
        if score:
            hits.append((score, n))

    if not hits:
        all_entities = " / ".join(
            f"{n['label']}[{n['node_id']}]" for n in _NODES
        )
        return f"未找到与 '{query}' 匹配的实体。\n图谱中全部实体：{all_entities}"

    hits.sort(key=lambda x: -x[0])
    lines = [f"找到 {min(len(hits),6)} 个匹配实体："]
    for _, n in hits[:6]:
        lines.append(
            f"  • node_id={n['node_id']!r}  "
            f"label={n['label']!r}  "
            f"type={n['attributes'].get('entity_type', '-')}  "
            f"出现次数={n['occurrence_count']}"
        )
    return "\n".join(lines)


@tool
def get_entity_relations(node_id: str) -> str:
    """获取指定实体的全部关系（出边 + 入边）及证据溯源信息。

    输入：实体的 node_id（小写字符串，如 'openai'）。
          若不确定 node_id，请先调用 search_entities。
    返回：所有出边/入边的关系类型，以及对应的文档来源、页码、bbox 坐标。
    """
    _ensure_loaded()
    nid = node_id.strip().lower()
    if nid not in _G:
        candidates = [n for n in _G.nodes() if nid in n]
        if not candidates:
            return (
                f"节点 '{nid}' 不存在于图谱中。\n"
                f"可用节点：{', '.join(_G.nodes())}\n"
                f"建议先调用 search_entities 确认正确的 node_id。"
            )
        nid = candidates[0]

    out_edges = list(_G.out_edges(nid, data=True))
    in_edges  = list(_G.in_edges(nid, data=True))
    lines = [f"=== 实体 [{nid}] 的关系（出边 {len(out_edges)} / 入边 {len(in_edges)}）==="]

    for src, dst, d in out_edges:
        rel = d.get("relation", "?")
        lines.append(f"  → [{rel}] → {dst}")
        try:
            prov = json.loads(d.get("provenance_json", "[]"))
            if prov:
                p = prov[0]
                lines.append(
                    f"      证据: doc={p.get('document_id')}  "
                    f"page={p.get('page_idx')}  "
                    f"bbox={p.get('bbox')}  "
                    f"align={p.get('alignment_status')}"
                )
        except (json.JSONDecodeError, TypeError):
            pass

    for src, dst, d in in_edges:
        rel = d.get("relation", "?")
        lines.append(f"  ← {src} --[{rel}]→ (本节点)")

    if not out_edges and not in_edges:
        lines.append("  （该节点暂无关系边）")
    return "\n".join(lines)


@tool
def find_path(query: str) -> str:
    """查找两个实体之间的最短关系路径。

    输入格式：'node_id_A -> node_id_B'，例如 'openai -> anthropic'。
    node_id 需要是小写字符串，可先用 search_entities 确认。
    返回：跳数最短的关系路径链及每一跳的关系类型。
    """
    _ensure_loaded()
    if "->" not in query:
        return "格式错误，请输入 'node_id_A -> node_id_B'，如 'openai -> anthropic'"

    src_raw, dst_raw = query.split("->", 1)
    src = src_raw.strip().lower()
    dst = dst_raw.strip().lower()

    try:
        ug = _G.to_undirected()
        path = nx.shortest_path(ug, source=src, target=dst)
        lines = [f"最短路径（{len(path) - 1} 跳）："]
        for i in range(len(path) - 1):
            u, v = path[i], path[i + 1]
            rels: list[str] = []
            for _, _, d in _G.out_edges(u, data=True):
                if _ == u:
                    rels.append(d.get("relation", "?"))
            for _, _, d in _G.out_edges(v, data=True):
                if _ == v:
                    rels.append(d.get("relation", "?"))
            rel = rels[0] if rels else "?"
            lines.append(f"  {u} --[{rel}]--> {v}")
        return "\n".join(lines)
    except nx.NetworkXNoPath:
        return f"'{src}' 与 '{dst}' 之间不存在路径（图谱中无连通关系）"
    except nx.NodeNotFound as e:
        return (
            f"节点不存在: {e}\n"
            f"可用节点：{', '.join(_G.nodes())}\n"
            f"建议先调用 search_entities 确认 node_id。"
        )


@tool
def get_graph_summary(dummy: str = "") -> str:
    """获取知识图谱的整体概览。

    无需输入参数（传入空字符串即可）。
    返回：节点总数、边总数、实体类型分布、全部关系类型、所有实体列表。
    建议在开始回答前先调用此工具以了解图谱全貌。
    """
    _ensure_loaded()
    type_dist: dict[str, int] = {}
    for n in _NODES:
        t = n["attributes"].get("entity_type", "Unknown")
        type_dist[t] = type_dist.get(t, 0) + 1

    rel_types = sorted({e["relation"] for e in _EDGES})
    entity_list = "  ".join(
        f"{n['label']}({n['attributes'].get('entity_type', '-')})[id:{n['node_id']}]"
        for n in _NODES
    )
    return (
        f"知识图谱概览\n"
        f"  节点总数 : {len(_NODES)}\n"
        f"  边  总数 : {len(_EDGES)}\n"
        f"  源文档数 : {len(_DOCS)}\n"
        f"  实体类型分布 : {json.dumps(type_dist, ensure_ascii=False)}\n"
        f"  关系类型列表 : {', '.join(rel_types)}\n"
        f"  全部实体 :\n    {entity_list}"
    )


@tool
def lookup_source(document_id: str) -> str:
    """按 document_id 回查该页的原始文本内容，用于核实证据原文。

    输入：document_id 字符串，格式为 'page_NNNN'（如 'page_0000'）。
    返回：该页的完整原文文本。
    """
    _ensure_loaded()
    did = document_id.strip()
    if did in _DOCS:
        return f"[原文 {did}]\n{_DOCS[did]}"
    return (
        f"未找到 '{did}'。\n"
        f"可用的 document_id：{', '.join(sorted(_DOCS.keys()))}"
    )


# ════════════════════════════════════════════════════════════════════════
#  Agent 构建
# ════════════════════════════════════════════════════════════════════════

_TOOLS = [search_entities, get_entity_relations, find_path,
          get_graph_summary, lookup_source]

_SYSTEM_PROMPT = SystemMessage(content="""你是一个基于知识图谱的专业问答助手。

[工作流程，必须遵守]
1. 收到问题后，先调用 get_graph_summary 了解图谱全貌（首次必须）
2. 用 search_entities 查找相关实体，获取正确的 node_id
3. 用 get_entity_relations 获取实体的完整关系明细
4. 若需要连接两个实体，用 find_path 查找最短路径
5. 对关键结论，用 lookup_source 核实原始文本内容

[回答要求]
- 用中文回答
- 必须附上证据溯源（document_id、page_idx、bbox 坐标）
- 如图谱中无相关数据，如实说明，不要臆造
- 引用实体时注明其 node_id 和 label
""")


def build_agent():
    """构建 LangGraph ReAct Agent，使用 DeepSeek via OpenAI-compatible API。"""
    llm = ChatOpenAI(
        model=_MODEL_ID,
        api_key=_API_KEY,
        base_url=_BASE_URL,
        temperature=0,
        max_retries=2,
    )
    return create_react_agent(llm, _TOOLS, prompt=_SYSTEM_PROMPT)


def ask(agent, question: str) -> str:
    """向 Agent 提问，返回最终答案文本。"""
    result = agent.invoke({"messages": [("user", question)]})
    return result["messages"][-1].content


# ════════════════════════════════════════════════════════════════════════
#  连通性测试
# ════════════════════════════════════════════════════════════════════════

_TEST_CASES = [
    ("T1-图谱概览",
     "请先了解这个知识图谱，描述其中有哪些实体和关系类型。"),

    ("T2-实体关系查询",
     "OpenAI 和 Anthropic 之间有什么具体关系？请给出原文证据（文档来源和位置）。"),

    ("T3-路径推理",
     "图谱中涉及金额（Amount）的实体与哪些组织存在关联？请追踪完整关系链。"),
]


def run_connectivity_test(agent) -> None:
    """运行 3 个测试用例，验证端到端 KG 问答链路。"""
    sep = "═" * 62
    print(f"\n{sep}")
    print("  Agentic-RAG MVP — 连通性测试")
    print(f"  LLM : {_MODEL_ID}  @  {_BASE_URL}")
    print(f"  KG  : {_KG_DIR.name}")
    print(sep)

    passed = 0
    for tag, question in _TEST_CASES:
        print(f"\n{'─'*62}")
        print(f"[{tag}]")
        print(f"问题：{question}")
        print("─" * 62)
        try:
            answer = ask(agent, question)
            print(f"答案：\n{answer}")
            passed += 1
        except Exception as exc:
            print(f"[ERROR] {exc}")

    print(f"\n{sep}")
    print(f"  测试完成：{passed}/{len(_TEST_CASES)} 通过")
    print(sep)


# ════════════════════════════════════════════════════════════════════════
#  CLI 入口
# ════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Agentic-RAG MVP — KG-only 问答链路"
    )
    parser.add_argument(
        "--question", "-q", type=str, default="",
        help="单次查询（不传则运行全部连通性测试）"
    )
    parser.add_argument(
        "--kg-dir", type=str, default="",
        help="BridgePipeline 输出目录，覆盖 .env 中的 KG_OUTPUT_DIR"
    )
    args = parser.parse_args()

    if args.kg_dir:
        global _KG_DIR
        _KG_DIR = pathlib.Path(args.kg_dir)

    _ensure_loaded()
    agent = build_agent()
    print(f"[Agent] DeepSeek-chat + LangGraph ReAct — 初始化完成")

    if args.question:
        print(f"\n问题：{args.question}")
        print("─" * 62)
        print(ask(agent, args.question))
    else:
        run_connectivity_test(agent)


if __name__ == "__main__":
    main()
