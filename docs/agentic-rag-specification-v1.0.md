# Agentic-RAG 接入规范文档（v1.0）

> **Agentic-RAG** = BridgePipeline 知识图谱产物 → LangGraph ReAct Agent → DeepSeek LLM 推理 → 有证据溯源的结构化问答。本文档是 GraphRAG **检索阶段**（Retrieval/QA）的核心执行依据。
>
> **版本说明**：本文档全部内容均基于 `kg_pipeline/agentic_rag_mvp.py` 一次**真实端到端运行**（3/3 连通性测试全部通过）的本地实际产出整理而成，不是设计稿。涉及 BridgePipeline / LangExtract 参数规范时，以 [`bridge-pipeline-specification-v1.0.md`](./bridge-pipeline-specification-v1.0.md)、[`langextract-spec-v1.0.md`](./langextract-spec-v1.0.md) 为依据，本文档仅收录与 Agentic-RAG 对接直接相关的子集。
>
> 已验证的 KG 输入目录：`kg_pipeline/output/20260616_154431/`（7 节点 / 6 边 / 100% grounded）

---

## 1. Agentic-RAG 整体执行思路

### 1.1 系统架构图

```
BridgePipeline 产物（已落盘，不在本模块内重新运行 BridgePipeline）
  output/<时间戳>/{nodes.json, edges.json, graph.graphml, documents.jsonl}
         │
         ▼ ① _ensure_loaded()              首次调用时惰性加载，后续调用直接复用内存缓存
         │    _NODES: list[dict]            = nodes.json 全量反序列化
         │    _EDGES: list[dict]            = edges.json 全量反序列化
         │    _G: nx.MultiDiGraph           = networkx.read_graphml()
         │    _DOCS: dict[str,str]          = documents.jsonl 逐行解析为 {document_id: text}
         │
         ▼ ② build_agent()                 构建 LangGraph ReAct Agent
         │    ChatOpenAI(DeepSeek)          OpenAI-compatible API，model="deepseek-chat"
         │    _TOOLS = [5 个 @tool 函数]   注册为 Agent 的行动空间
         │    _SYSTEM_PROMPT               系统提示（工作流程 + 回答要求，中文）
         │    create_react_agent(llm, tools, prompt=system)
         │
         ▼ ③ agent.invoke({"messages": [("user", question)]})
         │
         │  ┌──────────────────────────────────────────┐
         │  │          LangGraph ReAct 循环             │
         │  │  Thought → Action → Observation → ...    │
         │  │                                           │
         │  │  ① get_graph_summary("")      图谱全貌   │
         │  │  ② search_entities(query)     实体搜索   │
         │  │  ③ get_entity_relations(id)   关系查询   │
         │  │  ④ find_path("A -> B")        路径推理   │
         │  │  ⑤ lookup_source(doc_id)      原文溯源   │
         │  │                                           │
         │  │  最终触发 Final Answer（无工具调用）       │
         │  └──────────────────────────────────────────┘
         │
         ▼ ④ result["messages"][-1].content
         最终中文答案（含实体 node_id / label、关系类型、证据溯源 document_id/page_idx/bbox）
```

### 1.2 实际脚本存放路径

| 路径 | 职责 |
|---|---|
| `C:\GraphRAG-Agent\kg_pipeline\agentic_rag_mvp.py` | **Agentic-RAG 主入口**，完整 MVP 实现，涵盖 KG 加载、5 个工具定义、Agent 构建、连通性测试与 CLI |
| `C:\GraphRAG-Agent\kg_pipeline\output\20260616_154431\` | **已验证的 KG 输入目录**（默认值），含 7 节点 6 边的完整图谱产物 |
| `C:\GraphRAG-Agent\kg_pipeline\.env` | `DEEPSEEK_API_KEY`/`DEEPSEEK_BASE_URL`/`DEEPSEEK_MODEL_ID`/`KG_OUTPUT_DIR`（优先读取，兜底硬编码） |
| `C:\GraphRAG-Agent\kg_pipeline\CLAUDE.md` | 启动前必须激活 `.venv` 的强制规则（同 BridgePipeline） |

### 1.3 环境要求

Agentic-RAG 复用 BridgePipeline 的 `kg_pipeline/.venv`，在其基础上追加安装：

| 包 | 版本（实测） | 用途 |
|---|---|---|
| `langchain-openai` | 1.3.2 | `ChatOpenAI`（DeepSeek via OpenAI-compatible API） |
| `langgraph` | 1.2.5 | `create_react_agent` ReAct 循环 |
| `langgraph-prebuilt` | 1.1.0 | `create_react_agent` 实现（在 langgraph 1.x 中标记为 deprecated，但仍可运行） |
| `langchain-core` | 1.4.7 | `@tool` 装饰器、`SystemMessage`、`ChatOpenAI` 基类 |
| `networkx` | （已随 BridgePipeline requirements.txt 安装） | 图遍历，`shortest_path` / `MultiDiGraph` |
| `python-dotenv` | （已随 BridgePipeline requirements.txt 安装） | `.env` 加载 |

```powershell
# 在 BridgePipeline venv 基础上追加安装（uv 方式，无 pip.exe）
uv pip install langchain-openai langgraph langchain-mcp-adapters `
    --python "C:\GraphRAG-Agent\kg_pipeline\.venv\Scripts\python.exe"
```

---

## 2. BridgePipeline 输出 → Agentic-RAG 输入规范

### 2.1 输入契约（承接 bridge-pipeline-specification-v1.0.md 第 5 节）

Agentic-RAG 模块**只读** BridgePipeline 产出的 4 个文件，不重新运行 BridgePipeline：

| 文件 | 加载方式 | 模块内变量 | 约束 |
|---|---|---|---|
| `nodes.json` | `json.loads(path.read_text("utf-8"))` | `_NODES: list[dict]` | 必须存在，缺失抛 `FileNotFoundError` |
| `edges.json` | `json.loads(path.read_text("utf-8"))` | `_EDGES: list[dict]` | 必须存在 |
| `graph.graphml` | `nx.read_graphml(str(path))` | `_G: nx.MultiDiGraph` | 必须存在；节点 ID 与 `node_id` 字段一一对应 |
| `documents.jsonl` | 逐行 `json.loads()`，构建 `dict[document_id → text]` | `_DOCS: dict[str, str]` | 必须存在；格式：每行 `{"document_id": "page_NNNN", "text": "..."}` |

> `extraction_results.jsonl` 不在 Agentic-RAG 的直接读取范围内（其信息已通过 `nodes.json`/`edges.json` 的 `provenance` 字段覆盖）。

### 2.2 惰性加载机制

```python
_loaded = False

def _ensure_loaded() -> None:
    global _NODES, _EDGES, _G, _DOCS, _loaded
    if _loaded:
        return                       # 后续调用直接返回，不重复读盘
    # ... 文件读取 ...
    _loaded = True
    print(f"[KG] 已加载 {out.name}：{len(_NODES)} 节点 / {len(_EDGES)} 边 / {len(_DOCS)} 页文档")
```

所有 `@tool` 函数调用时触发，确保数据在第一次工具调用时一次性加载、全程复用，避免 Agent 每轮 ReAct 循环都重复读盘。

### 2.3 KG 目录指定方式（优先级从高到低）

| 方式 | 示例 | 优先级 |
|---|---|---|
| CLI 参数 `--kg-dir` | `python agentic_rag_mvp.py --kg-dir output\20260616_153923` | 最高（覆盖环境变量） |
| 环境变量 `KG_OUTPUT_DIR` | `.env` 中 `KG_OUTPUT_DIR=output/20260616_154431` | 中 |
| 代码内硬编码兜底 | `_HERE / "output" / "20260616_154431"` | 最低 |

---

## 3. LangChain Agent 接入规范

### 3.1 LLM 接入：DeepSeek via ChatOpenAI

Agentic-RAG 沿用与 BridgePipeline 相同的 DeepSeek + OpenAI-compatible API 模式，但从 `langchain_openai` 引入 `ChatOpenAI`（而非 `langextract.factory.ModelConfig`）。

```python
from langchain_openai import ChatOpenAI

llm = ChatOpenAI(
    model=_MODEL_ID,          # "deepseek-chat"
    api_key=_API_KEY,         # "sk-..."（从 .env 读取）
    base_url=_BASE_URL,       # "https://api.deepseek.com/v1"
    temperature=0,            # 知识图谱问答需要确定性输出，不使用温度采样
    max_retries=2,            # 网络抖动自动重试 2 次
)
```

| 参数 | 取值 | 说明 |
|---|---|---|
| `model` | `"deepseek-chat"` | DeepSeek Chat 模型，支持 OpenAI function calling 协议 |
| `api_key` | `.env` 中 `DEEPSEEK_API_KEY` | 从环境变量读取，不硬编码 |
| `base_url` | `"https://api.deepseek.com/v1"` | DeepSeek OpenAI 兼容端点；**注意**：末尾需加 `/v1`，否则 LangChain 内部路径拼接后会变为 `https://api.deepseek.com/chat/completions`（缺少 `/v1` 前缀） |
| `temperature` | `0` | 图谱问答要求可复现、不臆造，禁止随机采样 |
| `max_retries` | `2` | 避免偶发 5xx 错误终止整个测试流程 |

> **与 langextract 的区别**：langextract 通过 `factory.ModelConfig(provider="openai", provider_kwargs={...})` 注入；LangChain 直接在 `ChatOpenAI` 构造函数传 `base_url`/`api_key`，两者底层均调用 `openai` Python SDK，只是封装层不同。

### 3.2 工具注册：`@tool` 装饰器规范

LangChain `@tool` 装饰器（`from langchain_core.tools import tool`）将 Python 函数自动包装为 `StructuredTool`，并根据函数的 **docstring** 生成工具的 `description`（被注入 LLM 系统提示，影响 Agent 的工具选择决策）。

```python
from langchain_core.tools import tool

@tool
def search_entities(query: str) -> str:
    """在知识图谱中按名称或实体类型搜索实体节点（模糊匹配）。
    ...
    """
    # 实现
```

**工具函数的关键约束**：

| 约束 | 说明 |
|---|---|
| 参数类型必须可推断 | `@tool` 通过 Python 类型注解自动生成 JSON Schema，用于 LLM function calling。所有参数必须有类型注解且为 JSON-compatible 类型（`str`/`int`/`float`/`bool`/`list`/`dict`） |
| 返回值必须为 `str` | LangGraph 把工具返回值作为 `ToolMessage.content`（字符串）传回 LLM，非字符串值需先 `str()` / `json.dumps()` 转换 |
| 不可携带闭包状态 | `@tool` 装饰的函数在 Agent 内部被序列化为工具 Schema，不支持带闭包参数的调用方式。KG 全局数据（`_NODES`/`_EDGES`/`_G`/`_DOCS`）以模块级全局变量存储，由 `_ensure_loaded()` 在首次调用时填充 |
| docstring 是 LLM 的选择依据 | docstring 内容直接控制 LLM 如何理解工具功能及调用时机，**必须清晰描述输入格式和输出内容**，不要省略 |

### 3.3 系统提示：`SystemMessage`

```python
from langchain_core.messages import SystemMessage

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
```

**重要约束**：系统提示**不得包含 emoji 字符**（`📊`/`🔍` 等 non-BMP Unicode），否则 DeepSeek 的回复中可能携带 emoji，导致 Windows GBK 终端输出时触发 `UnicodeEncodeError`。

### 3.4 Agent 构建：`create_react_agent`

```python
from langgraph.prebuilt import create_react_agent

agent = create_react_agent(llm, _TOOLS, prompt=_SYSTEM_PROMPT)
```

| 参数 | 类型 | 取值 | 说明 |
|---|---|---|---|
| `llm` | `BaseChatModel` | `ChatOpenAI(...)` | 必须是支持 function calling 的 Chat 模型；DeepSeek-chat 已验证支持 |
| `tools` | `list[BaseTool]` | `[search_entities, get_entity_relations, find_path, get_graph_summary, lookup_source]` | `@tool` 装饰的函数会自动转为 `StructuredTool`，无需手动转换 |
| `prompt` | `SystemMessage` | `_SYSTEM_PROMPT` | 以 `SystemMessage` 传入时，`create_react_agent` 会将其注入每轮 ReAct 循环的消息首部 |

> **Deprecation 说明**：`langgraph.prebuilt.create_react_agent` 在 langgraph 1.x 中被标记为 deprecated（推荐迁移到 `langgraph.prebuilt.react_agent.create_react_agent`），但在当前版本（1.2.5）仍完全可用。已通过 `warnings.filterwarnings("ignore", category=DeprecationWarning, module="langgraph")` 屏蔽告警，不影响功能。

### 3.5 Agent 调用与 ReAct 循环

```python
def ask(agent, question: str) -> str:
    result = agent.invoke({"messages": [("user", question)]})
    return result["messages"][-1].content
```

**调用接口规范**：

| 字段 | 类型 | 说明 |
|---|---|---|
| 输入键 `"messages"` | `list[tuple[str, str]]` | 格式：`[("user", 问题文本)]`；LangGraph 会将 `("user", text)` 自动转为 `HumanMessage` |
| 输出键 `"messages"` | `list[BaseMessage]` | 完整消息历史；取 `[-1]` 为最终 AI 回答；中间的 `ToolMessage` 记录每次工具调用结果 |
| `result["messages"][-1].content` | `str` | 最终中文答案文本，直接输出给用户 |

**ReAct 循环内部消息类型顺序**（以 T2 测试为例）：

```
HumanMessage("OpenAI 和 Anthropic 之间有什么具体关系？")
  → AIMessage(tool_calls=[get_graph_summary("")])
  → ToolMessage("知识图谱概览\n  节点总数: 7\n  ...")
  → AIMessage(tool_calls=[search_entities("OpenAI")])
  → ToolMessage("找到 1 个匹配实体：\n  • node_id='openai'  label='OpenAI'  ...")
  → AIMessage(tool_calls=[get_entity_relations("openai")])
  → ToolMessage("=== 实体 [openai] 的关系（出边 1 / 入边 0）===\n  → [签署协议] → anthropic\n  证据: doc=page_0000  page=0  bbox=[111, 170, 723, 209]  ...")
  → AIMessage(tool_calls=[lookup_source("page_0000")])
  → ToolMessage("[原文 page_0000]\nOpenAI and Anthropic signed a 200 million USD ...")
  → AIMessage("根据知识图谱，OpenAI（node_id: openai）与 Anthropic（node_id: anthropic）之间存在 **签署协议** 关系。\n证据溯源：document_id=page_0000，page_idx=0，bbox=[111, 170, 723, 209]，alignment_status=match_exact。")
```

---

## 4. KG 工具规范（5 个工具的完整接口定义）

### 4.1 工具总表

| 工具名 | 函数签名 | 主要用途 | 典型调用时机 |
|---|---|---|---|
| `get_graph_summary` | `(dummy: str = "") -> str` | 图谱整体概览 | 每次对话**首先**调用，了解节点/边/关系类型全貌 |
| `search_entities` | `(query: str) -> str` | 模糊搜索实体节点 | 已知实体名称但不确定 `node_id` 时 |
| `get_entity_relations` | `(node_id: str) -> str` | 查询指定实体的全部关系（出边+入边）及溯源 | 确认 `node_id` 后获取关系明细 |
| `find_path` | `(query: str) -> str` | 两个实体间的最短路径 | 需要找出两个实体通过哪些中间节点/关系相连 |
| `lookup_source` | `(document_id: str) -> str` | 按 `document_id` 回查原始页面文本 | 对关键结论做原文核实 |

### 4.2 `get_graph_summary`

**函数签名**：`get_graph_summary(dummy: str = "") -> str`

**输入**：无实际参数（`dummy` 为占位符，传空字符串即可）

**输出格式**：
```
知识图谱概览
  节点总数 : {int}
  边  总数 : {int}
  源文档数 : {int}
  实体类型分布 : {"Person": N, "Organization": N, ...}（JSON，ensure_ascii=False）
  关系类型列表 : {relation1}, {relation2}, ...（逗号分隔，按字母排序）
  全部实体 :
    {label}({entity_type})[id:{node_id}]  {label}({entity_type})[id:{node_id}]  ...（双空格分隔）
```

**实测输出示例**（`output/20260616_154431/`）：
```
知识图谱概览
  节点总数 : 7
  边  总数 : 6
  源文档数 : 1
  实体类型分布 : {"Organization": 3, "Person": 2, "Location": 1, "Amount": 1}
  关系类型列表 : 任职于, 位于, 合作计划, 投资方, 签署协议
  全部实体 :
    OpenAI(Organization)[id:openai]  Anthropic(Organization)[id:anthropic]  ...
```

### 4.3 `search_entities`

**函数签名**：`search_entities(query: str) -> str`

**输入**：自然语言关键词，如 `"OpenAI"`、`"Organization"`、`"Amount"`

**匹配算法**（加权评分，非正则/向量搜索）：

| 匹配条件 | 分值 |
|---|---|
| `query.lower()` ∈ `node["label"].lower()` | +3 |
| `query.lower()` ∈ `node["node_id"].lower()` | +2 |
| `query.lower()` ∈ `node["attributes"]["entity_type"].lower()` | +1 |

得分 > 0 的节点进入候选集，按分值降序排列，最多返回 6 条。

**输出格式（命中）**：
```
找到 {N} 个匹配实体：
  • node_id={node_id!r}  label={label!r}  type={entity_type}  出现次数={occurrence_count}
  • ...
```

**输出格式（未命中）**：
```
未找到与 '{query}' 匹配的实体。
图谱中全部实体：{label1}[{node_id1}] / {label2}[{node_id2}] / ...
```

### 4.4 `get_entity_relations`

**函数签名**：`get_entity_relations(node_id: str) -> str`

**输入**：实体的 `node_id`（小写字符串）。若不确定 `node_id`，先调用 `search_entities`。

**输入容错**：若输入 `node_id` 不在图谱中，自动在图谱 `_G.nodes()` 中查找**包含**该字符串的节点（`nid in n`），取第一个匹配项作为修正值。仍找不到时返回错误提示+可用节点列表。

**输出格式**：
```
=== 实体 [{node_id}] 的关系（出边 {N} / 入边 {M}）===
  → [{relation}] → {dst_node_id}
      证据: doc={document_id}  page={page_idx}  bbox={bbox}  align={alignment_status}
  ...
  ← {src_node_id} --[{relation}]→ (本节点)
  ...
```

**溯源字段来源**：从 `graph.graphml` 读取的边属性 `provenance_json`（JSON 字符串反序列化为列表，取第一条）。

### 4.5 `find_path`

**函数签名**：`find_path(query: str) -> str`

**输入格式**：`"node_id_A -> node_id_B"`（箭头两侧空格可选，大小写不敏感，使用小写 `node_id`）

**算法**：将有向图 `_G`（`nx.MultiDiGraph`）转为无向图（`_G.to_undirected()`），调用 `nx.shortest_path()`，找无向最短路径。由于转为无向图后关系方向信息会丢失，路径中每跳的关系类型取自源节点的出边集合（近似，非精确方向）。

**输出格式（找到路径）**：
```
最短路径（{N} 跳）：
  {src} --[{relation}]--> {mid}
  {mid} --[{relation}]--> {dst}
  ...
```

**输出格式（无路径）**：
```
'{src}' 与 '{dst}' 之间不存在路径（图谱中无连通关系）
```

**输出格式（节点不存在）**：
```
节点不存在: {NetworkXNodeNotFound 错误信息}
可用节点：{node1}, {node2}, ...
建议先调用 search_entities 确认 node_id。
```

### 4.6 `lookup_source`

**函数签名**：`lookup_source(document_id: str) -> str`

**输入**：`document_id` 字符串，格式 `"page_NNNN"`（与 BridgePipeline `documents.jsonl` 格式一致）。

**输出格式（命中）**：
```
[原文 {document_id}]
{完整页面文本}
```

**输出格式（未命中）**：
```
未找到 '{document_id}'。
可用的 document_id：page_0000, page_0001, ...
```

---

## 5. LangChain 接入 Agentic-RAG 关键技术架构

### 5.1 技术栈对照

| 层次 | 技术组件 | 版本（实测） | 与 langextract 的关系 |
|---|---|---|---|
| **索引层**（上游） | langextract + LangExtract | v1.5.0 | 生成 KG 产物，本模块不调用 |
| **图谱存储层** | networkx `MultiDiGraph` + GraphML | ≥ 2.8 | 读 BridgePipeline 产物，不写入 |
| **工具层** | `langchain_core.tools.@tool` | 1.4.7 | 将 KG 查询函数封装为 LLM 可调用工具 |
| **推理层** | `ChatOpenAI`（DeepSeek 兼容）| langchain-openai 1.3.2 | 替代 langextract 的 `OpenAILanguageModel`；功能专一于 Chat Completions |
| **编排层** | `langgraph.prebuilt.create_react_agent` | langgraph 1.2.5 | 实现 Thought→Action→Observation 循环 |
| **对话层** | LangGraph `StateGraph` + `MessagesState` | （内置于 langgraph） | 自动维护消息历史，无需手动管理上下文 |

### 5.2 DeepSeek Function Calling 协议兼容性

`ChatOpenAI` 在向 DeepSeek 发送请求时，会将注册的 `@tool` 函数 schema 序列化为 OpenAI `tools` 格式：

```json
{
  "model": "deepseek-chat",
  "tools": [
    {
      "type": "function",
      "function": {
        "name": "search_entities",
        "description": "在知识图谱中按名称或实体类型搜索实体节点...",
        "parameters": {
          "type": "object",
          "properties": {"query": {"type": "string"}},
          "required": ["query"]
        }
      }
    }
  ],
  "messages": [...]
}
```

DeepSeek-chat 已验证支持此协议（3/3 测试中 Agent 均正确触发多轮工具调用）。

> **与 langextract `use_schema_constraints` 的对比**：langextract 的 `use_schema_constraints` 控制的是"是否用 strict json_schema 模式约束整个输出结构"；而 LangChain function calling 使用的是 `response_format={"type": "text"}`（不强制 JSON 输出格式），工具调用通过 `tool_calls` 字段返回，两者是不同机制，不冲突。

### 5.3 图谱数据的两种访问路径

| 访问需求 | 使用数据结构 | 原因 |
|---|---|---|
| 模糊搜索实体（`search_entities`） | `_NODES: list[dict]` | 遍历所有节点，按字段值做字符串匹配；list 遍历即可，不需要图结构 |
| 出边/入边查询（`get_entity_relations`） | `_G: nx.MultiDiGraph` | `_G.out_edges(node_id, data=True)` 直接返回带属性的边，边属性含 `provenance_json` |
| 最短路径（`find_path`） | `_G.to_undirected()` | NetworkX 内置 `shortest_path` 算法，需要图结构 |
| 关系类型统计（`get_graph_summary`） | `_EDGES: list[dict]` | `{e["relation"] for e in _EDGES}` 即可枚举所有关系类型 |
| 原文查找（`lookup_source`） | `_DOCS: dict[str, str]` | O(1) 字典查找 `document_id → 页面全文` |

### 5.4 核心设计决策说明

**决策 1：KG-only，无 Embedding/向量库**
- 图谱节点数量级（~7–100 节点）远低于向量检索的适用范围（数千文档块）
- BridgePipeline 已提供精确的结构化三元组（node_id / relation / provenance），直接字符串匹配比 embedding 更精确、可解释
- 无需引入 embedding 模型依赖（避免显存/API 额外开销）

**决策 2：模块级全局变量存储 KG 数据**
- `@tool` 装饰的函数是纯函数形态（无 `self`，无闭包参数），无法通过依赖注入传入共享状态
- 模块级全局变量（`_NODES`/`_EDGES`/`_G`/`_DOCS`）配合 `_loaded` flag 实现单例懒加载，是在此约束下最简洁的方案

**决策 3：有向图转无向图做路径查询**
- BridgePipeline 产出的 `graph.graphml` 中关系有向（如 A → B "签署协议"），但查询"A 与 B 是否有关联"时不应受方向限制
- 转无向后 `nx.shortest_path` 才能正确发现双向连通关系

**决策 4：系统提示强制工作流顺序**
- 裸 ReAct Agent 有时会跳过 `get_graph_summary` 直接查询关系，导致幻觉（引用不存在的 node_id）
- 通过 `_SYSTEM_PROMPT` 明确规定"必须先调用 `get_graph_summary`"，约束 Agent 的 Thought 阶段遵循最优工具调用顺序

---

## 6. 问答流程最终返回数据格式规范

### 6.1 程序接口层返回（`ask()` 函数）

```python
def ask(agent, question: str) -> str:
    result = agent.invoke({"messages": [("user", question)]})
    return result["messages"][-1].content
```

**返回值类型**：`str`（纯文本，已含 Markdown 格式的中文答案）

**`result` 完整结构**：

```python
{
    "messages": list[BaseMessage]
    # 包含：
    # [0] HumanMessage(content=question)
    # [1] AIMessage(tool_calls=[...])        # 第1轮工具调用请求
    # [2] ToolMessage(content="...")          # 工具执行结果
    # [3] AIMessage(tool_calls=[...])        # 第2轮工具调用请求（如有）
    # [4] ToolMessage(content="...")
    # ...
    # [-1] AIMessage(content="最终中文答案", tool_calls=[])  # 无 tool_calls = 终止信号
}
```

### 6.2 用户可见答案的内容规范

| 要素 | 必须包含 | 示例 |
|---|---|---|
| 实体引用 | 必须注明 `node_id` 和 `label` | `OpenAI（node_id: openai）` |
| 关系描述 | 使用图谱中的精确关系类型 | `签署协议`（不得改写为"合作"等模糊词） |
| 证据溯源 | 必须包含 `document_id`、`page_idx`、`bbox` | `document_id=page_0000，page_idx=0，bbox=[111, 170, 723, 209]` |
| 对齐状态 | 建议包含 `alignment_status` | `alignment_status=match_exact` |
| 无数据时 | 如实说明，不臆造 | `图谱中未找到与"XXX"相关的实体或关系。` |

**实测答案示例**（T2 测试，已脱敏）：

```
根据知识图谱的数据，OpenAI（node_id: openai）与 Anthropic（node_id: anthropic）
之间存在以下具体关系：

**签署协议**
- 关系内容：双方签署了一项总额为 2 亿美元的人工智能安全合作协议
- 证据溯源：
  - document_id: page_0000
  - page_idx: 0
  - bbox: [111, 170, 723, 209]（原文边界框坐标）
  - alignment_status: match_exact（精确匹配，可信度最高）

原文核实（page_0000）：
"OpenAI and Anthropic signed a 200 million USD AI safety collaboration agreement..."
```

### 6.3 连通性测试输出格式

`run_connectivity_test()` 运行 3 个预设用例，输出格式规范：

```
══════════════════════════════════════════════════════════════
  Agentic-RAG MVP — 连通性测试
  LLM : {model_id}  @  {base_url}
  KG  : {kg_dir_name}
══════════════════════════════════════════════════════════════

──────────────────────────────────────────────────────────────
[{tag}]
问题：{question}
──────────────────────────────────────────────────────────────
答案：
{answer_text}

══════════════════════════════════════════════════════════════
  测试完成：{passed}/{total} 通过
══════════════════════════════════════════════════════════════
```

**实测结果**（`output/20260616_154431/`，`deepseek-chat`）：

| 测试用例 | Tag | 结果 |
|---|---|---|
| 图谱概览 | T1-图谱概览 | 通过（正确识别 7 实体、5 种关系类型） |
| 实体关系查询 + 溯源 | T2-实体关系查询 | 通过（找到 OpenAI↔Anthropic `签署协议`，bbox=[111,170,723,209]，`match_exact`） |
| 路径/关联追踪 | T3-路径推理 | 通过（追踪 Amount 实体的关联组织，并通过 `lookup_source` 核实原文） |

最终：**3/3 通过**。

### 6.4 工具调用层返回格式（中间数据，供调试）

各工具返回值均为 `str`，格式见第 4 节。以下列出所有工具返回的字段中含有的**溯源数据字段**，它们均直接来自 BridgePipeline 的 `edges.json`/`nodes.json` 的 `provenance` 数组（通过 `graph.graphml` 边属性 `provenance_json` 传递）：

| 字段名 | 类型 | 约束 | 含义 |
|---|---|---|---|
| `document_id` | `str` | 格式 `"page_NNNN"`（N 为 0 补全的 4 位整数）；必须存在于 `documents.jsonl` | 来源页面 ID |
| `page_idx` | `int` | ≥ 0；与 `document_id` 中的序号对应（`page_0000` → `page_idx=0`） | MinerU 原始页码（0-based） |
| `bbox` | `list[float]` | 格式 `[x0, y0, x1, y1]`；坐标系见 `mineru-api-spec_v1.0.md` 第 5 节 | MinerU 元素原始边界框 |
| `alignment_status` | `str` | 枚举：`"match_exact"` / `"match_fuzzy"`（实测出现的两种值） | LangExtract 原文对齐质量 |
| `grounded` | `bool` | `true` 表示 `char_interval` 非 null，已成功对齐原文 | 溯源可信度标志 |

### 6.5 错误处理规范

| 错误场景 | 处理方式 | 用户可见效果 |
|---|---|---|
| KG 目录不存在 | `_ensure_loaded()` 中抛 `FileNotFoundError`，含友好提示 | 立即终止，打印"KG 输出目录不存在：{path}\n请先运行 run_pipeline.py" |
| 节点 ID 不存在 | 工具内部捕获 `nx.NodeNotFound`，返回错误字符串 | Agent 收到工具错误描述后会自动调用 `search_entities` 修正 node_id |
| 两节点间无路径 | 捕获 `nx.NetworkXNoPath`，返回"无连通关系"描述 | Agent 告知用户图谱中两实体无直接关联 |
| DeepSeek API 错误 | `ChatOpenAI(max_retries=2)` 自动重试；超出后抛异常 | `run_connectivity_test` 中的 `except Exception as exc` 捕获，打印 `[ERROR] {exc}`，该用例标记为失败，继续下一个 |
| Windows GBK 编码错误 | 脚本顶部 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` | 非 UTF-8 字符被替换为 `?`（不崩溃，极少出现） |
| LangGraph deprecation 告警 | `warnings.filterwarnings("ignore", ...)` | 屏蔽，不影响输出 |

---

## 7. CLI 使用规范

```powershell
# 连通性测试（默认，运行 3 个预设用例）
.\.venv\Scripts\python.exe agentic_rag_mvp.py

# 单次查询
.\.venv\Scripts\python.exe agentic_rag_mvp.py --question "OpenAI 和 Anthropic 是什么关系？"
.\.venv\Scripts\python.exe agentic_rag_mvp.py -q "图谱中涉及哪些人物？"

# 指定 KG 输出目录
.\.venv\Scripts\python.exe agentic_rag_mvp.py --kg-dir output\20260616_153923

# 组合使用
.\.venv\Scripts\python.exe agentic_rag_mvp.py --kg-dir output\20260616_154431 -q "谁是 OpenAI 的 CEO？"
```

**CLI 参数表**：

| 参数 | 短名 | 类型 | 默认值 | 说明 |
|---|---|---|---|---|
| `--question` | `-q` | `str` | `""` | 传入则执行单次查询；不传则运行全部连通性测试 |
| `--kg-dir` | — | `str` | `""` | 覆盖 `.env` 中的 `KG_OUTPUT_DIR` |

---

## 8. 速查表

| 维度 | 结论 |
|---|---|
| 脚本路径 | `C:\GraphRAG-Agent\kg_pipeline\agentic_rag_mvp.py` |
| 执行思路 | BridgePipeline 产物（KG files）→ 惰性加载 → DeepSeek + LangGraph ReAct Agent → 5 个 KG 工具 → 中文答案 + 证据溯源 |
| 环境隔离 | 复用 `kg_pipeline/.venv`，额外安装 `langchain-openai`/`langgraph` |
| LLM 接入 | `ChatOpenAI(base_url="https://api.deepseek.com/v1", model="deepseek-chat", temperature=0)`；base_url 末尾必须有 `/v1` |
| 工具注册 | `@tool` 装饰器（`langchain_core.tools`）；参数必须有类型注解；返回值必须是 `str`；KG 数据存全局变量 |
| Agent 构建 | `create_react_agent(llm, _TOOLS, prompt=_SYSTEM_PROMPT)`；系统提示强制工作流顺序，禁止 emoji |
| KG 访问 | 实体搜索→`_NODES`(list)；关系查询→`_G`(MultiDiGraph)；路径推理→`_G.to_undirected()`；原文溯源→`_DOCS`(dict) |
| 最终输出 | `str`（中文 Markdown 文本）；必含 node_id+label+relation+document_id+page_idx+bbox+alignment_status |
| 已验证结果 | 3/3 连通性测试通过；KG 目录 `output/20260616_154431/`（7 节点 6 边 100% grounded） |

---

## 9. 后续迭代方向（已知待扩展，未在本版本实现）

| 方向 | 说明 |
|---|---|
| 多 KG 目录支持 | 当前只支持单个 `--kg-dir`；可扩展为合并多次 BridgePipeline 运行结果（节点去重、边合并）后统一查询 |
| Webapp 集成 | 将 `ask()` 接口接入 `webapp/app.py` 的 `/api/qa` 路由，通过 SSE 流式返回 Agent 每步工具调用结果 |
| 流式输出 | `ChatOpenAI(streaming=True)` + `agent.astream_events()`，逐 token 实时返回 |
| 更多 KG 工具 | `filter_by_type(entity_type)`（按实体类型过滤）、`get_neighbors(node_id, depth)`（N 跳邻居）、`semantic_search(query)`（可选 embedding 增强） |
| 评测框架 | 针对特定 KG 产物构建 `(question, expected_entities, expected_relations)` 评测集，自动校验 Agent 召回率/精确率 |

---

*本文档基于 `kg_pipeline/agentic_rag_mvp.py` 一次真实端到端运行（3/3 连通性测试通过）整理。所有输出格式示例均直接摘自实测终端输出，未经编造。BridgePipeline 索引阶段的完整规范见 `bridge-pipeline-specification-v1.0.md`；LangExtract 参数的深度解析见 `langextract-spec-v1.0.md`；本文档只收录与 Agentic-RAG 检索问答阶段直接相关的子集。*
