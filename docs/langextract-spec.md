# LangExtract 接入规范文档

> 版本依据：`langextract` v1.5.0（本地代码路径 `C:\GraphRAG-Agent\langextract`）
> 用途：作为多模态 RAG 问答系统中「文本结构化抽取」子模块的接入规范，供上下游（文档解析层、向量/图存储层、检索层）对齐接口契约。
>
> **范围声明**：LangExtract 仅承担"文本 → 结构化抽取结果（带原文定位）"这一个环节，不包含文档解析（PDF/DOCX/OCR）、Embedding、向量检索、图数据库写入等能力，相关环节需在 LangExtract 外部自行搭建，详见各章节末尾的"边界说明"。

---

## 1. Pipeline 输入规范

### 1.1 唯一入口

```python
import langextract as lx

result = lx.extract(
    text_or_documents=...,   # 见 1.2
    prompt_description=...,  # 抽取任务说明（必填）
    examples=[...],          # few-shot 示例（必填，不可为空）
    model_id="gemini-3.5-flash",
    ...
)
```

源码位置：`langextract/extraction.py::extract()`。

### 1.2 支持的输入类型

| 输入形式 | 类型 | 说明 | 源码依据 |
|---|---|---|---|
| 纯文本字符串 | `str` | 直接作为待抽取正文 | `extraction.py` 入参 `text_or_documents: str` |
| HTTP(S) URL 字符串 | `str` | 仅当显式传入 `fetch_urls=True` 时，会用 `requests.get` 下载并解码为文本（尝试 utf-8/latin-1/ascii/utf-16），**非文本响应会抛 `ValueError`**；默认 `fetch_urls=False`，URL 字符串会被当作普通文本处理（存在 SSRF 风险，仅在可信源 + 沙箱环境下开启） | `io.py::is_url` / `io.py::download_text_from_url` |
| `Document` 对象 / 其可迭代集合 | `Iterable[langextract.core.data.Document]` | 批量处理多篇文档，逐篇返回标注结果 | `core/data.py::Document` |
| CSV 文件 | 经 `Dataset.load()` 转为 `Iterator[Document]` | 必须显式指定文本列 `text_key` 与 ID 列 `id_key`；非 `.csv` 后缀文件直接抛 `NotImplementedError` | `io.py::Dataset` |

`Document` 数据结构（字段即输入契约）：

```python
@dataclasses.dataclass
class Document:
    text: str                              # 必填，原始文本（唯一的正文载体）
    document_id: str | None = None         # 选填，缺省自动生成 "doc_<uuid8>"
    additional_context: str | None = None  # 选填，附加到 prompt 的上下文说明
    # tokenized_text 为只读派生属性，由 text 惰性计算，无需外部传入
```

### 1.3 抽取任务定义（与输入一同必传）

- `prompt_description: str`：自然语言描述抽取目标，**必填**，否则 `extract()` 直接 `ValueError`（因为 `examples` 校验在前，实际是 `examples` 必填，`prompt_description` 语义上必填但代码未强制非空，建议始终提供）。
- `examples: list[ExampleData]`：**必填且不可为空**，缺失会抛 `ValueError("Examples are required for reliable extraction...")`。

```python
@dataclasses.dataclass
class ExampleData:
    text: str                              # few-shot 示例原文
    extractions: list[Extraction] = []     # 该原文上对应的标注结果（见 3.2）
```

`extraction_text` 必须是 `text` 中的**精确子串**（不可改写/不可重叠），否则会触发 `prompt_validation_level`（默认 `WARNING`）告警，可调至 `ERROR` 强制拒绝不合规示例。

### 1.4 关键运行参数（输入侧常用项）

| 参数 | 默认值 | 说明 |
|---|---|---|
| `max_char_buffer` | `1000` | 长文本切块大小（字符数），用于适配模型上下文窗口，**非语义分块**，不用于检索召回 |
| `extraction_passes` | `1` | 多轮独立抽取后合并去重，提升召回率，代价是 token 成本线性增长 |
| `batch_length` / `max_workers` | `10` / `10` | 并行处理的 chunk 批大小与并发数 |
| `context_window_chars` | `None` | 跨 chunk 携带的前文字符数，用于跨块的指代消解 |
| `additional_context` | `None` | 追加到 prompt 的全局上下文 |
| `tokenizer` | `None`（默认 `RegexTokenizer`） | 自定义分词器，影响 chunk 切分与 token 级对齐 |
| `fetch_urls` | `False` | 是否允许将 URL 字符串当作远程文本拉取 |

### 1.5 输入侧边界说明（不支持项）

经源码全文检索（`image|multimodal|vision|pdf|docx|ocr` 零匹配），明确**不支持**：

- 二进制文档：PDF、DOCX、PPTX、XLSX 等，需外部工具（如 `pypdf`/`python-docx`/`unstructured`）预先转换为纯文本字符串后再输入。
- 图像、音频等多模态原始输入。
- 除 CSV 外的结构化文件（JSON/Parquet 等）直接作为 `Dataset` 输入（`io.Dataset.load` 对非 `.csv` 抛 `NotImplementedError`）。

> 接入建议：在 LangExtract 之前增加一层「文档解析 Adapter」，统一将 PDF/DOCX/图片 OCR 结果归一化为 `Document(text=..., document_id=...)` 列表后再调用 `lx.extract`。

---

## 2. 文本模型接入规范

### 2.1 模型类型边界

LangExtract **只接入纯文本（语言）大模型**，不支持多模态模型，也**不依赖 Embedding 模型**（全文检索 `embedding` 关键字零匹配，无任何向量化逻辑）。所有 provider 均以「文本 prompt → 文本/JSON/YAML 输出」的方式工作。

### 2.2 内置 Provider 与路由规则

模型通过 `model_id` 字符串经正则匹配自动路由到对应 provider（`langextract/providers/patterns.py`），内置三家：

| Provider | 匹配规则（`model_id` 前缀正则） | 典型 `model_id` 示例 | 依赖 |
|---|---|---|---|
| `GeminiLanguageModel`（`providers/gemini.py`） | `^gemini` | `gemini-3.5-flash`、`gemini-3.1-flash-lite` | `google-genai`（核心依赖，默认安装） |
| `OpenAILanguageModel`（`providers/openai.py`） | `^gpt-4` / `^gpt4\.` / `^gpt-5` / `^gpt5\.` | `gpt-4o`、`gpt-5` | `openai`（可选依赖，`pip install "langextract[openai]"`） |
| `OllamaLanguageModel`（`providers/ollama.py`） | `^gemma` `^llama` `^mistral` `^mixtral` `^phi` `^qwen` `^deepseek` `^command-r` `^starcoder` `^codellama` `^codegemma` `^tinyllama` `^wizardcoder` `^gpt-oss` 及对应 HuggingFace 路径前缀（`meta-llama/Llama*`、`google/gemma*` 等） | `llama3.1:8b`、`qwen2.5:7b` | 本地需运行 Ollama 服务（默认 `http://localhost:11434`） |

路由优先级均为 `10`（三者互不冲突，按前缀正则唯一匹配）；以上注册表通过 `pyproject.toml` 的 `[project.entry-points."langextract.providers"]` 声明，遵循标准 Python entry-points 插件机制，**第三方可按相同协议自行扩展新 provider**（实现 `base_model.BaseLanguageModel` 接口即可，见 `core/base_model.py`）。

### 2.3 模型接入两种方式

**方式一：通过 `model_id` 隐式选择**（最常用）

```python
result = lx.extract(
    text_or_documents=text,
    prompt_description=prompt,
    examples=examples,
    model_id="gemini-3.5-flash",
    api_key="...",                 # 或走环境变量
)
```

**方式二：通过 `factory.ModelConfig` 显式指定**（用于多 provider 同名冲突消歧、或自定义 provider）

```python
from langextract import factory

config = factory.ModelConfig(
    model_id="llama3.1:8b",
    provider="OllamaLanguageModel",     # 可选，显式消歧
    provider_kwargs={"base_url": "http://localhost:11434"},
)
result = lx.extract(..., config=config)
```

亦可直接传入已构造好的模型实例（优先级最高）：`lx.extract(..., model=my_model_instance)`。

### 2.4 鉴权与环境变量规范

| 模型族 | 环境变量（按优先级） | 说明 |
|---|---|---|
| Gemini | `GEMINI_API_KEY` → `LANGEXTRACT_API_KEY` | `vertexai=True` 时可不传 API Key（使用 Vertex AI 凭据链） |
| OpenAI（`gpt-*`） | `OPENAI_API_KEY` → `LANGEXTRACT_API_KEY` | — |
| Ollama | `OLLAMA_BASE_URL`（默认 `http://localhost:11434`） | 无需 API Key，需本地/远程 Ollama 服务可达 |

若同时检测到多个候选环境变量，取优先级最高者并发出 `UserWarning`（`factory.py::_kwargs_with_environment_defaults`）。

### 2.5 常用 Provider 级参数（`language_model_params` / `provider_kwargs`）

- `api_key` / `base_url`（`model_url` 的别名）
- `temperature`：采样温度，默认跟随模型自身默认值
- `max_workers`：并发请求数（Gemini 支持并行加速）
- `max_retries` / `retry_delay` / `max_retry_delay`：Gemini 重试策略
- `http_options`：底层 HTTP 客户端选项
- `vertexai: True` + `batch: {"enabled": True}`：启用 Vertex AI Batch API（大规模任务降本）

### 2.6 结构化输出约束（Schema Constraints）

`use_schema_constraints=True`（默认开启）时，框架会依据 `examples` 自动为支持的 provider（如 Gemini）生成输出 Schema 并启用受控生成，保证返回结果严格符合预期字段结构；`fence_output` 控制是否要求/期望 Markdown 代码块围栏（` ```json ... ``` `），默认根据 provider 的 schema 能力自动决定。

### 2.7 模型接入边界说明

- 不支持传入图像/音频等多模态请求体；即使底层模型（如 Gemini）本身具备多模态能力，LangExtract 的 provider 封装也只构造纯文本 prompt。
- 不内置、不调用任何 Embedding 模型或向量化 API；若 RAG 系统需要语义检索，需在 LangExtract 之外单独接入 Embedding 模型与向量库。

---

## 3. Pipeline 输出数据格式规范

### 3.1 返回值类型

`lx.extract()` 返回：

- 输入为单条 `str`/URL 时 → 单个 `AnnotatedDocument`
- 输入为 `Iterable[Document]` 时 → `list[AnnotatedDocument]`

### 3.2 核心数据结构

```python
@dataclasses.dataclass
class AnnotatedDocument:
    document_id: str                    # 文档唯一标识（缺省自动生成）
    text: str | None                    # 原始输入文本（回填，便于溯源）
    extractions: list[Extraction] | None  # 抽取结果列表
    tokenized_text: TokenizedText        # 只读派生属性，按需惰性计算

@dataclasses.dataclass
class Extraction:
    extraction_class: str                       # 抽取类别（用户在 examples 中定义，如 "character"/"relationship"）
    extraction_text: str                         # 命中的原文片段（理论上应为原文精确子串）
    char_interval: CharInterval | None           # 在原文中的字符级定位；无法对齐时为 None
    alignment_status: AlignmentStatus | None     # 对齐质量标记
    extraction_index: int | None                 # 在结果列表中的序号
    group_index: int | None                      # 所属分组序号（用于跨实体的分组关联）
    description: str | None                      # 描述信息
    attributes: dict[str, str | list[str]] | None # 自定义属性（键值对，值可为字符串或字符串列表）
    token_interval: TokenInterval | None          # token 级定位

@dataclasses.dataclass
class CharInterval:
    start_pos: int | None   # 起始字符位置（含）
    end_pos: int | None     # 结束字符位置（不含）

class AlignmentStatus(enum.Enum):
    MATCH_EXACT = "match_exact"     # 与原文精确匹配
    MATCH_GREATER = "match_greater" # 模型输出文本短于但包含于原文匹配片段
    MATCH_LESSER = "match_lesser"   # 模糊匹配，原文片段为模型输出的子集
    MATCH_FUZZY = "match_fuzzy"     # 模糊对齐（LCS 等算法），需关注准确性
```

> **重要约定**：`char_interval = None` 表示该条抽取结果**无法在原文中定位**（常见于模型从 few-shot 示例"抄"内容而非来自原文），下游检索/图谱构建前应过滤：
> ```python
> grounded = [e for e in result.extractions if e.char_interval]
> ```

### 3.3 持久化格式：JSON Lines（`.jsonl`）

```python
lx.io.save_annotated_documents([result], output_dir=".", output_name="extraction_results.jsonl")
```

每行一个 JSON 对象，字段对应 `AnnotatedDocument`（经 `data_lib.annotated_document_to_dict` 序列化，枚举转为其 value 字符串，下划线私有字段不导出）：

```json
{
  "document_id": "doc_3f9a21bc",
  "text": "Lady Juliet gazed longingly at the stars, her heart aching for Romeo",
  "extractions": [
    {
      "extraction_class": "character",
      "extraction_text": "Juliet",
      "char_interval": {"start_pos": 5, "end_pos": 11},
      "alignment_status": "match_exact",
      "extraction_index": 0,
      "group_index": 0,
      "description": null,
      "attributes": {"emotional_state": "longing"},
      "token_interval": {"start_index": 1, "end_index": 2}
    }
  ]
}
```

无有效文档时 `save_annotated_documents` 会抛 `InvalidDatasetError`；读回使用 `lx.io.load_annotated_documents_jsonl(path)`，逐行还原为 `AnnotatedDocument` 迭代器。

### 3.4 模型原始输出的中间格式（Resolver 解析前）

LLM 实际返回的是 JSON 或 YAML 文本（受 `format_type` 控制，默认 `FormatType.JSON`），结构为：

```json
{
  "extractions": [
    {"character": "Juliet", "character_attributes": {"emotional_state": "longing"}}
  ]
}
```

即每个抽取类别作为 key，附带 `<class>_attributes` 后缀的属性字段（`ATTRIBUTE_SUFFIX = "_attributes"`，外层包裹键固定为 `extractions`）；该结构由 `langextract/resolver.py::Resolver` 解析、对齐回原文字符位置后，转换为 3.2 节的 `Extraction` 对象集合。`fence_output=True` 时模型被要求/期望用 ` ```json` / ` ```yaml` 代码块围栏输出。

### 3.5 可视化输出（衍生产物，非检索索引）

```python
html_content = lx.visualize("extraction_results.jsonl")
```

生成自包含的交互式 HTML 文件，用于在原文上下文中高亮、滚动查看抽取实体，仅用于人工核验，**不是向量索引或图数据库**，不可直接作为检索层使用。

### 3.6 输出侧边界说明

- 输出中没有 embedding 向量字段，没有图节点/边的结构化表示（`extraction_class="relationship"` 仅是一个普通分类标签，附带的是扁平 `attributes`，不构成 `(head, relation, tail)` 三元组的显式图模型）。
- 若需构建知识图谱，需要下游自行将 `Extraction` 列表（尤其是 `extraction_class` 为实体/关系类的条目）映射为图数据库（如 Neo4j）的节点与边；若需语义检索，需要下游自行对 `extraction_text`/`attributes` 做 Embedding 并写入向量库。

---

## 4. 三项规范小结（速查表）

| 维度 | 结论 |
|---|---|
| 输入 | 纯文本 `str` / `Document(text, document_id, additional_context)` 列表 / CSV(`text_key`,`id_key`) / 可信 URL 纯文本；**不支持 PDF/DOCX/图片等二进制文档** |
| 模型 | 仅文本 LLM：Gemini（内置依赖）、OpenAI `gpt-4/5*`（可选依赖）、Ollama 本地模型族（`llama/qwen/mistral/...`）；**不支持多模态模型，不依赖 Embedding 模型** |
| 输出 | `AnnotatedDocument`（含 `extractions: list[Extraction]`，每条带 `char_interval` 原文定位 + `attributes`），可序列化为 JSONL 持久化，可生成 HTML 可视化；**不输出向量、不输出图结构**，需下游自行二次加工 |

---

*本文档由对 `C:\GraphRAG-Agent\langextract`（v1.5.0）源码的逐文件核验整理而成，关键依据：`langextract/extraction.py`、`langextract/io.py`、`langextract/core/data.py`、`langextract/factory.py`、`langextract/providers/patterns.py`、`langextract/data_lib.py`、`langextract/resolver.py`、`pyproject.toml`。*
