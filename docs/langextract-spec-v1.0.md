# LangExtract 接入规范文档（v1.0）

> **版本说明**：本版本（v1.0）在原 [`langextract-spec.md`](./langextract-spec.md) 基础上，结合 `langextract_src/run_pipeline.py` 一次**真实跑通**的 DeepSeek（经 OpenAI Provider 接入）端到端调用结果（本地实际生成的 `extraction_results.jsonl`/`visualization.html`）逐字段核对。**凡本地实测结果与原版描述存在偏差或遗漏的地方，均以本地实测为唯一标准**，并在对应小节用「📌 实测补充/校正」标注。
>
> 依据：
> - 原版规范 [`langextract-spec.md`](./langextract-spec.md)（基于 `langextract` v1.5.0 源码逐文件核验）
> - 本地实测产出：`C:\GraphRAG-Agent\langextract_src\output\20260616_151114\extraction_results.jsonl`、`visualization.html`
> - 源码二次核验：`langextract/resolver.py`、`langextract/core/tokenizer.py`、`langextract/providers/patterns.py`、`langextract/providers/openai.py`、`langextract/providers/schemas/openai.py`

---

## 0. 本版本核心变更（与原版的差异对照）

| 项目 | 原版描述 | 本地实测/二次核验结果 | 结论 |
|---|---|---|---|
| `extraction_index` 起始值 | 原版 JSONL 示例展示 `"extraction_index": 0` | 实测 7 条结果的 `extraction_index` 依次为 `1,2,3,4,5,6,7`；核验 `resolver.py:457` 源码确认 `extraction_index = 0` 后先 `+= 1` 再赋值，**逐条 1 起始** | **以实测+源码为准**：`extraction_index` 是 **1-based**，不是 0-based，原版示例数值有误 |
| `group_index` 语义 | 原版仅描述为"所属分组序号" | 实测 7 条结果 `group_index` 同样依次为 `0,1,2,3,4,5,6`，与 `extraction_index-1` 一一对应；核验源码 `resolver.py:461` 确认 `group_index` = 模型原始输出列表中"组"的下标（`enumerate(extraction_data)`），而非"实体语义分组" | **以源码为准补充**：当模型把每个抽取结果各自输出为独立的一组（最常见情况）时，`group_index` 退化为与 `extraction_index` 等价的序号；只有当模型在**同一组**里同时给出多个 `extraction_class` 键时，多个 `Extraction` 才会共享同一个 `group_index`——这才是它的真实设计意图（跨实体关联），本次单组单实体的测试样本未触发该场景 |
| 非 Gemini/OpenAI 官方模型的接入方式 | 原版 2.2/2.3 节给出 `model_id` 正则路由表，未提示路由冲突风险 | 实测：`model_id="deepseek-chat"` 因匹配 `OLLAMA_PATTERNS` 中的 `^deepseek`，**默认会被错误路由到 Ollama provider** | **新增踩坑说明**（第 5 节）：接入与内置 Ollama 模型族前缀（`llama`/`qwen`/`deepseek`/`mistral`/...）同名或同前缀的第三方 OpenAI 兼容模型时，**必须**用 `factory.ModelConfig(provider="openai", ...)` 显式指定 provider，不能依赖 `model_id` 自动路由 |
| 中文（CJK）文本的对齐可靠性 | 原版未提及分词器对中文的适配情况 | 实测：默认 `RegexTokenizer` 处理纯中文输入时 **0/7 条抽取结果对齐成功**（`char_interval` 全部为 `None`）；显式传入 `langextract.core.tokenizer.UnicodeTokenizer()` 后变为 **7/7 全部对齐成功** | **新增关键发现**（第 4.4 节 + 第 5 节）：对中文等无空格语言做抽取，**必须**显式传 `tokenizer=UnicodeTokenizer()`，否则默认分词器会让几乎所有抽取结果丢失原文定位信息，这是原版文档完全没有覆盖的重大缺口 |
| 第三方 OpenAI 兼容服务的 Schema 约束 | 原版 2.6 节描述 `use_schema_constraints=True`默认开启，会用 provider 的 schema 能力 | 实测：DeepSeek 官方文档只确认兼容 OpenAI 旧版 `response_format={"type":"json_object"}`（JSON Output 模式），未确认支持 OpenAI 新版 strict `json_schema` 结构化输出；为规避风险，本次测试显式传 `use_schema_constraints=False` | **新增使用建议**（第 4.3 节）：接入非 OpenAI 官方的 OpenAI 兼容服务时，建议先确认其 `response_format` 支持范围，不确定时显式关闭 `use_schema_constraints` |
| Windows 控制台输出中文/emoji | 原版未涉及运行环境问题 | 实测：默认 GBK/cp936 控制台编码下，打印中文+emoji 字符触发 `UnicodeEncodeError` 崩溃；加 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` 后正常 | **新增环境注意事项**（第 6 节） |
| 输出产物清单 | 原版 3.3/3.5 节分别描述 JSONL 持久化与 HTML 可视化两种产物，未给出"一次运行实际落地几个文件" | 实测：一次运行的 `output/<时间戳>/` 目录下**恰好 2 个文件**：`extraction_results.jsonl`（2192字节）+ `visualization.html`（13516字节，经校验为自包含单文件，无外链 `src=`） | **以实测为准补全**（第 7 节），与原版描述一致，新增具体字节数与自包含性校验证据 |

---

## 1. Pipeline 输入规范（沿用原版，无冲突）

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

| 输入形式 | 类型 | 说明 |
|---|---|---|
| 纯文本字符串 | `str` | 直接作为待抽取正文，本次 MVP 测试采用此形式（`SIMULATED_TEXT`，见第 2 节） |
| HTTP(S) URL 字符串 | `str` | 仅当 `fetch_urls=True` 时下载为文本 |
| `Document` 对象 / 其可迭代集合 | `Iterable[langextract.core.data.Document]` | 批量处理多篇文档 |
| CSV 文件 | 经 `Dataset.load()` 转为 `Iterator[Document]` | 需显式指定 `text_key`/`id_key` |

不支持项（沿用原版结论，未在本次实测中重新验证，结论不变）：PDF/DOCX 等二进制文档、图像/音频、非 CSV 结构化文件。

### 1.3 抽取任务定义（与输入一同必传）

- `examples: list[ExampleData]`：**必填且不可为空**。本次实测的 `EXAMPLES` 包含 1 条样例文本（`EXAMPLE_TEXT`）+ 5 个 `Extraction`（覆盖 `organization`/`person`/`amount`/`relationship` 四个类别），均验证为 `EXAMPLE_TEXT` 的精确子串，未触发对齐告警。
- `prompt_description: str`：本次实测取值见第 2 节，明确要求"使用原文中的精确文本，不要改写、不要遗漏、不要重叠"，并要求补充有意义的属性——这一表述被证明对 DeepSeek 有效（7/7 条结果均提供了非空 `attributes`）。

---

## 2. LangExtract Pipeline 执行思路与测试脚本路径

### 2.1 整体执行思路

```
自构造模拟文本（SIMULATED_TEXT，与 few-shot 示例文本不同）
  │
  ▼ ①构造 few-shot 示例 + 抽取任务描述           [run_pipeline.py: EXAMPLES / PROMPT_DESCRIPTION]
  │
  ▼ ②显式构造模型配置（强制路由到 OpenAI Provider）  [run_pipeline.py: build_model_config()]
factory.ModelConfig(model_id="deepseek-chat", provider="openai",
                     provider_kwargs={api_key, base_url})
  │
  ▼ ③调用 lx.extract(...)                         [run_pipeline.py: main()]
    内部：prompt 组装 → 文本分块(max_char_buffer) → 并发调用 DeepSeek Chat Completions
          → Resolver 解析模型 JSON 输出 → UnicodeTokenizer 分词 → WordAligner 原文对齐
  │
  ▼ ④得到 AnnotatedDocument（7 条 Extraction，逐条含 char_interval/attributes）
  │
  ▼ ⑤落盘 JSONL                                   [lx.io.save_annotated_documents]
output/<时间戳>/extraction_results.jsonl
  │
  ▼ ⑥生成可视化 HTML                                [lx.visualize]
output/<时间戳>/visualization.html
  │
  ▼ ⑦终端打印摘要（逐条抽取内容 + 对齐状态 + grounded 统计）
```

该思路是规范文档第 1 节"唯一入口"在**真实第三方 OpenAI 兼容模型**场景下的完整落地，重点在于第②步的显式 provider 覆盖与第③步的分词器覆盖（详见第 4/5 节，二者都是默认参数无法满足本场景的关键修正点）。

### 2.2 测试脚本存放路径

| 路径 | 职责 |
|---|---|
| `C:\GraphRAG-Agent\langextract_src\.env` | 外部配置：`DEEPSEEK_API_KEY`/`DEEPSEEK_BASE_URL`/`DEEPSEEK_MODEL_ID`（实际生效），以及预留未使用的 `GEMINI_API_KEY`/`OPENAI_API_KEY`/`LANGEXTRACT_API_KEY`/`OLLAMA_BASE_URL` |
| `C:\GraphRAG-Agent\langextract_src\run_pipeline.py` | **Pipeline 主入口**，对应上面 ①\~⑦ 全部步骤，`python run_pipeline.py` 直接运行 |
| `C:\GraphRAG-Agent\langextract_src\CLAUDE.md` | 固化"启动前必须先激活 `.venv`"的强制规则（对应本文档第 6 节） |
| `C:\GraphRAG-Agent\langextract_src\output\<时间戳>\` | 每次运行产出：`extraction_results.jsonl`（步骤⑤）、`visualization.html`（步骤⑥） |
| `C:\GraphRAG-Agent\langextract_src\README.md` | 运行步骤、环境状态、本次 MVP 测试记录与踩坑总结 |
| `C:\GraphRAG-Agent\langextract\`（源码，非测试脚本） | `langextract_src/.venv` 以可编辑模式（`pip install -e`）关联到此处源码 |

实测产出目录：`C:\GraphRAG-Agent\langextract_src\output\20260616_151114\`

### 2.3 📌 环境隔离：启动 Pipeline 前必须先切换虚拟环境

与 `mineru_mvp/` 同样的约定：`langextract_src/` 拥有自己独立的 `.venv`（`uv venv` 创建），与 `mineru_mvp/` 等其他组件的依赖互不污染。**执行 2.1 节的任何步骤之前，必须先完成本节的环境切换**，该规则已固化进 `langextract_src/CLAUDE.md`。

```powershell
# 创建（仅 .venv 不存在时执行一次）
cd C:\GraphRAG-Agent\langextract_src
uv venv .venv --python 3.10
uv pip install -e "C:\GraphRAG-Agent\langextract[test,all]" --python .venv

# 每次运行前先激活
.\.venv\Scripts\Activate.ps1
python run_pipeline.py
```

免激活的等价方式：`C:\GraphRAG-Agent\langextract_src\.venv\Scripts\python.exe run_pipeline.py`。

---

## 3. 模型接入规范（沿用原版结构，按本次实测补充第三方模型接入方式）

### 3.1 内置 Provider 与路由规则（沿用原版表格）

| Provider | 匹配规则（`model_id` 前缀正则） | 依赖 |
|---|---|---|
| `GeminiLanguageModel` | `^gemini` | `google-genai`（核心依赖） |
| `OpenAILanguageModel` | `^gpt-4` / `^gpt4\.` / `^gpt-5` / `^gpt5\.` | `openai`（可选依赖） |
| `OllamaLanguageModel` | `^gemma`/`^llama`/`^mistral`/`^mixtral`/`^phi`/`^qwen`/**`^deepseek`**/`^command-r`/... | 本地 Ollama 服务 |

### 3.2 📌 第三方 OpenAI 兼容模型（DeepSeek）接入方式（本次实测新增）

**问题**：DeepSeek 模型名 `deepseek-chat` 命中 `OllamaLanguageModel` 的 `^deepseek` 正则，按 `model_id` 自动路由会被错误地交给 Ollama provider（尝试连本地 `http://localhost:11434`，必然失败）。

**解决方式**：跳过 `model_id` 自动路由，显式指定 provider：

```python
from langextract import factory

config = factory.ModelConfig(
    model_id="deepseek-chat",         # 实际请求体里的 model 字段值
    provider="openai",                # 显式指定，跳过 model_id 正则匹配
    provider_kwargs={
        "api_key": "sk-...",          # DeepSeek API Key
        "base_url": "https://api.deepseek.com",  # DeepSeek 的 OpenAI 兼容端点
    },
)
result = lx.extract(..., config=config)
```

`provider="openai"` 的解析逻辑（`router.resolve_provider`，见 `langextract/providers/router.py:170`）支持短名（`"openai"`）或类名（`"OpenAILanguageModel"`），两种写法等价。

### 3.3 鉴权与环境变量（本次实测的变量命名）

DeepSeek **不**复用原版 2.4 节描述的 `OPENAI_API_KEY` 自动探测逻辑——`factory.py::_kwargs_with_environment_defaults` 只在 `model_id` 包含子串 `"gpt"` 时才会去读 `OPENAI_API_KEY`，`"deepseek-chat"` 不含 `"gpt"`，**不会被自动识别**。因此本项目改为自定义环境变量名，由测试脚本显式读取后通过 `provider_kwargs` 注入：

| 环境变量（本项目自定义） | 用途 |
|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek API Key，脚本里显式 `os.getenv()` 读取，**不依赖** langextract 内置的环境变量自动探测 |
| `DEEPSEEK_BASE_URL` | 默认 `https://api.deepseek.com` |
| `DEEPSEEK_MODEL_ID` | 默认 `deepseek-chat` |

---

## 4. LangExtract Pipeline 执行关键参数规范（本次实测详细解析）

### 4.1 `lx.extract()` 本次实测调用的全部参数

| 参数 | 本次实测取值 | 含义 | 取值范围 | 使用要求 |
|---|---|---|---|---|
| `text_or_documents` | `SIMULATED_TEXT`（一段中文字符串） | 待抽取正文 | `str` / `Iterable[Document]` / URL | 必填 |
| `prompt_description` | 见第 2.1 节引用的字符串 | 抽取任务自然语言描述 | 任意字符串 | 强烈建议提供，否则模型缺乏抽取目标指引 |
| `examples` | `EXAMPLES`（1条样例文本+5个Extraction） | few-shot 示例 | `list[ExampleData]`，**不可为空** | **必填**，缺失抛 `ValueError` |
| `config` | `factory.ModelConfig(model_id="deepseek-chat", provider="openai", provider_kwargs={...})` | 显式模型配置 | `factory.ModelConfig` 实例 | 与 `model_id`/`api_key` 等顶层参数二选一；本场景**必须用 `config`** 才能正确指定 provider |
| `use_schema_constraints` | **`False`**（显式覆盖默认值 `True`） | 是否依据 examples 自动生成并启用 provider 的结构化输出 schema | `bool` | 📌 接入未确认支持 OpenAI 新版 strict `json_schema` 的第三方服务时，建议设为 `False`，避免 `response_format` 不兼容导致请求失败 |
| `tokenizer` | **`tokenizer_lib.UnicodeTokenizer()`**（显式覆盖默认 `RegexTokenizer`） | 用于文本分块和原文对齐的分词器 | `Tokenizer` 子类实例，`None`=默认`RegexTokenizer` | 📌 **中文/日文/韩文等无空格语言必须显式传此参数**，否则默认分词器会让对齐（grounding）大概率失败（实测 0/7 → 7/7） |
| `show_progress` | `False` | 是否显示进度条 | `bool` | 非交互式/日志场景建议 `False`，避免进度条字符污染日志 |

### 4.2 未显式传递、但实际生效的默认参数（按源码核验，供后续调参参考）

| 参数 | 默认值 | 本次实测是否够用 | 说明 |
|---|---|---|---|
| `max_char_buffer` | `1000` | 够用 | 测试文本仅 91 字符，远低于阈值，未触发分块 |
| `batch_length` / `max_workers` | `10` / `10` | 够用 | 单文档单 chunk，未触发并行 |
| `extraction_passes` | `1` | 够用 | 单文档信息密度低，1 轮已覆盖全部预期实体 |
| `format_type` | `FormatType.JSON` | 够用 | 配合 DeepSeek `response_format=json_object` |
| `fence_output` | `None`（自动判定） | 够用 | `OpenAILanguageModel.requires_fence_output` 在 `format_type=JSON` 且未覆盖时恒为 `False`，故 DeepSeek 被要求直出无围栏 JSON，与 `json_object` 模式行为一致 |
| `prompt_validation_level` | `WARNING` | 够用，但**需要人工读日志** | 本次因未传 `tokenizer` 给校验阶段而触发过告警（修复前），WARNING 级别不会中断执行，需要主动检查终端日志 |

### 4.3 `use_schema_constraints` 参数深度解析（本次实测踩坑点之一）

- **作用**：`True` 时，`factory._create_model_with_schema` 会调用 `provider_class.get_schema_class().from_examples(examples)` 生成一个 provider 专属 schema 实例，对 `OpenAILanguageModel` 而言即 `OpenAISchema`，其 `response_format` 固定为：
  ```json
  {"type": "json_schema", "json_schema": {"name": "...", "schema": {...}, "strict": true}}
  ```
- **风险**：这是 OpenAI 自家"Structured Outputs"特性，第三方 OpenAI 兼容服务未必支持。DeepSeek 官方 JSON Output 指南（`https://api-docs.deepseek.com/zh-cn/guides/json_mode`）只明确写了 `{"type": "json_object"}`，未提及 `json_schema` strict 模式。
- **本次选择**：设为 `False`，此时 `_build_chat_completions_params` 走 `elif self.format_type == data.FormatType.JSON: api_params['response_format'] = {'type': 'json_object'}` 分支（`langextract/providers/openai.py:223`），与 DeepSeek 文档确认支持的模式完全一致。
- **代价**：失去 schema 强约束，输出结构完全依赖 prompt + few-shot 示例引导（DeepSeek JSON Output 指南也要求"prompt 中必须包含 json 字样+ 格式样例"——`OpenAILanguageModel` 会自动插入系统消息 `"You are a helpful assistant that responds in JSON format."`，天然满足这一要求）。本次实测在该配置下仍 100% 正确解析、100% 命中预期抽取类别，证明对 DeepSeek 这类场景该取舍是合理的。

### 4.4 `tokenizer` 参数深度解析（本次实测最重要的发现）

- **默认 `RegexTokenizer` 的问题**：其分词正则 `_LETTERS_PATTERN = r"[^\W\d_]+"` 会贪婪匹配**任意连续的 Unicode "字母类"字符**，不区分书写系统边界。中文字符在 Unicode 分类里属于"字母"（Letter, Other），且中文书写不靠空格分词，于是一整段连续汉字会被合并成**一个 token**，导致 Resolver 的逐 token 对齐算法找不到"特斯拉"这种 3 字词在 token 流中的边界，对齐直接失败。
- **`UnicodeTokenizer` 的修复方式**：源码 `langextract/core/tokenizer.py:382-386` 明确写有 `# CJK and Non-Spaced scripts require fragmentation`，对识别为中/日/韩（`\p{Is_Han}`/`\p{Is_Hiragana}`/`\p{Is_Katakana}`/`\p{Is_Hangul}`）及泰语/老挝语/高棉语/缅甸语等无空格书写系统的字符，**强制逐字符切分、永不合并**，从根本上解决上述问题。
- **代价**：`UnicodeTokenizer` 用 Unicode 标准 `\X`（grapheme cluster）逐字符扫描，比 `RegexTokenizer` 慢（源码注释明确提示），仅在文本量极大、性能敏感场景需要权衡；本次 91 字符的测试样本无感知差异。
- **实测对照**：

  | 配置 | 7条抽取结果中 grounded（`char_interval≠None`）数量 |
  |---|---|
  | 不传 `tokenizer`（默认 `RegexTokenizer`） | **0 / 7** |
  | 传 `tokenizer=UnicodeTokenizer()` | **7 / 7**（其中 4 条 `match_exact`，3 条 `match_fuzzy`） |

### 4.5 必传参数小结

| 参数 | 必传性 |
|---|---|
| `examples` | **硬性必传**，代码级强制校验 |
| `text_or_documents` | **硬性必传** |
| `config`（接入第三方/非默认 provider 时） | **场景性必传**：只要 `model_id` 会与其他 provider 的正则冲突（如本例），就必须用 `config` 显式指定 `provider` |
| `tokenizer`（处理中/日/韩文本时） | **场景性必传**：否则对齐基本失效，等价于产出不可用的结果 |
| `use_schema_constraints=False`（接入未知 schema 兼容性的第三方 OpenAI 兼容服务时） | **场景性强烈建议** |

---

## 5. 接入第三方 OpenAI 兼容模型的标准操作步骤（新增，沉淀自本次实测）

1. 确认目标模型的 `model_id` 字符串是否与 `langextract/providers/patterns.py` 中任一内置正则冲突（尤其是 `OLLAMA_PATTERNS` 覆盖的前缀很广：`llama`/`qwen`/`mistral`/`deepseek`/`phi`/`gemma`/...）。
2. 若冲突，使用 `factory.ModelConfig(model_id=..., provider="openai", provider_kwargs={"api_key":..., "base_url":...})` 显式指定；若不冲突（如模型名以 `gpt-4`/`gpt-5` 开头），可直接用 `model_id` 自动路由。
3. 查阅该第三方服务的官方文档，确认其 `response_format` 兼容范围：
   - 只支持 `{"type":"json_object"}` → 传 `use_schema_constraints=False`。
   - 明确支持 OpenAI strict `json_schema` 结构化输出 → 可保留默认 `use_schema_constraints=True` 以获得更强的格式约束。
4. 若输入文本是中文/日文/韩文等无空格语言，**必须**传 `tokenizer=langextract.core.tokenizer.UnicodeTokenizer()`。
5. 配置项统一写入 `.env`（API Key、Base URL、Model ID 三件套），脚本里用 `os.getenv()` 显式读取并注入 `provider_kwargs`，不要依赖 langextract 对 `OPENAI_API_KEY`/`GEMINI_API_KEY` 的自动环境变量探测（该探测逻辑按 `model_id` 是否含 `"gpt"`/`"gemini"` 子串触发，第三方模型名通常不含这些子串）。
6. 跑通后检查终端的 `WARNING:absl:Prompt alignment` 日志——这是 `prompt_validation_level=WARNING`（默认）下的非阻断告警，出现即说明对齐配置仍有问题（典型原因就是漏传第 4 步的 `tokenizer`），应当先排除再继续。

---

## 6. 运行环境注意事项（本次实测新增）

| 注意事项 | 说明 |
|---|---|
| 启动前必须激活 `langextract_src/.venv` | 见第 2.3 节；规则已固化进 `langextract_src/CLAUDE.md` |
| Windows 控制台编码 | 默认 GBK/cp936 编码打印中文+emoji 字符会触发 `UnicodeEncodeError`；脚本顶部已加 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")`，自行编写新脚本时建议照搬 |
| `.env` 安全 | `DEEPSEEK_API_KEY` 等真实密钥已通过 `langextract_src/.gitignore` 排除版本控制 |

---

## 7. 输出数据格式规范（以本地实测为唯一标准）

### 7.1 一次运行实际产出的文件清单（实测）

| 文件 | 实测大小 | 说明 |
|---|---|---|
| `extraction_results.jsonl` | 2192 字节 | 单文档单行 JSON，对应 1 个 `AnnotatedDocument` |
| `visualization.html` | 13516 字节 | 已校验为**自包含单文件**（`<style>`/`<script>` 内联，无任何外链 `src="..."` 引用） |

**没有**产生原版文档未提及的其他文件（与 MinerU 那种会产出 `*_model.json`/`layout.json` 等多文件的情况不同，LangExtract 的标准产出就是这两个文件，原版描述准确，本次实测予以确认而非纠正）。

### 7.2 `extraction_results.jsonl` 实测内容（脱敏后完整展示）

```json
{
  "extractions": [
    {"extraction_class": "organization", "extraction_text": "OpenAI", "char_interval": {"start_pos": 3, "end_pos": 9}, "alignment_status": "match_exact", "extraction_index": 1, "group_index": 0, "description": null, "attributes": {"role": "合作方"}},
    {"extraction_class": "organization", "extraction_text": "Anthropic", "char_interval": {"start_pos": 10, "end_pos": 19}, "alignment_status": "match_exact", "extraction_index": 2, "group_index": 1, "description": null, "attributes": {"role": "合作方"}},
    {"extraction_class": "person", "extraction_text": "萨姆·奥特曼", "char_interval": {"start_pos": 54, "end_pos": 60}, "alignment_status": "match_fuzzy", "extraction_index": 3, "group_index": 2, "description": null, "attributes": {"title": "首席执行官"}},
    {"extraction_class": "person", "extraction_text": "达里奥·阿莫迪", "char_interval": {"start_pos": 61, "end_pos": 68}, "alignment_status": "match_fuzzy", "extraction_index": 4, "group_index": 3, "description": null, "attributes": {"title": "首席执行官"}},
    {"extraction_class": "amount", "extraction_text": "2亿美元", "char_interval": {"start_pos": 31, "end_pos": 35}, "alignment_status": "match_fuzzy", "extraction_index": 5, "group_index": 4, "description": null, "attributes": {"currency": "美元"}},
    {"extraction_class": "relationship", "extraction_text": "签署了一项总额为2亿美元的人工智能安全合作协议", "char_interval": {"start_pos": 23, "end_pos": 46}, "alignment_status": "match_exact", "extraction_index": 6, "group_index": 5, "description": null, "attributes": {"type": "合作协议"}},
    {"extraction_class": "relationship", "extraction_text": "将共同建立联合研究实验室", "char_interval": {"start_pos": 79, "end_pos": 91}, "alignment_status": "match_exact", "extraction_index": 7, "group_index": 6, "description": null, "attributes": {"type": "联合研究"}}
  ],
  "text": "近日，OpenAI与Anthropic在旧金山签署了一项总额为2亿美元的人工智能安全合作协议，双方首席执行官萨姆·奥特曼与达里奥·阿莫迪出席了签约仪式，并宣布将共同建立联合研究实验室。",
  "document_id": "doc_e77db98a"
}
```

### 7.3 字段逐项核对结果（与原版 §3.2 对照）

| 字段 | 原版描述 | 实测结果 | 是否一致 |
|---|---|---|---|
| `document_id` | 自动生成 `doc_<uuid8>` | 实测 `"doc_e77db98a"`，格式吻合 | ✅ 一致 |
| `text` | 回填原始输入文本 | 实测与 `SIMULATED_TEXT` 逐字符一致 | ✅ 一致 |
| `extraction_class` | 用户在 examples 中定义的类别 | 实测出现 `organization`/`person`/`amount`/`relationship`，与 `EXAMPLES` 中定义的类别集合一致，未出现未定义类别 | ✅ 一致 |
| `extraction_text` | 命中的原文片段 | 实测全部为 `text` 字段的精确子串（已逐条人工核对） | ✅ 一致 |
| `char_interval` | 无法对齐时为 `None` | 实测配置正确（传 `UnicodeTokenizer`）后全部非 `None` | ✅ 一致（且验证了"配置错误时确实会变成 None"这一行为） |
| `alignment_status` | 枚举 4 值 | 实测出现 `match_exact`、`match_fuzzy` 两种，另两种(`match_greater`/`match_lesser`)本次未触发 | ✅ 一致，未矛盾 |
| `extraction_index` | 原版示例为 `0` | 实测从 `1` 开始 | ❌ **原版示例数值有误，本版已订正（见第 0 节）** |
| `group_index` | "所属分组序号" | 实测每条独立，数值与 `extraction_index-1` 相等 | ⚠️ 原版描述不算错但不完整，本版已补充真实语义（见第 0 节） |
| `description` | 可选描述字段 | 实测全部为 `null`（prompt 未要求提供） | ✅ 一致 |
| `attributes` | 自定义属性字典 | 实测全部非空，键值与 prompt 要求吻合 | ✅ 一致 |
| `token_interval` | token 级定位 | **实测序列化结果中此字段不存在**（`data_lib.annotated_document_to_dict` 通过 `dataclasses.asdict` 序列化时，`_token_interval` 是下划线私有字段，按 `enum_asdict_factory` 规则被跳过，且公开属性名为 `token_interval` 但底层存储字段名带下划线前缀，序列化时一并跳过） | 📌 **实测补充**：JSONL 落盘文件中**不会出现** `token_interval` 键（不是值为 `null`，是键本身不存在），原版 §3.2 的 dataclass 定义展示的是 Python 对象结构，不完全等同于 JSONL 序列化后的字段集合，二者有此差异需注意 |

---

## 8. 速查表（v1.0 更新版）

| 维度 | 结论 |
|---|---|
| 输入 | 纯文本 `str`（沿用原版，本次实测用法）/ `Document` 列表 / CSV；不支持 PDF/DOCX 等二进制文档 |
| Pipeline | 构造examples+prompt → 显式ModelConfig(provider="openai") → lx.extract(tokenizer=UnicodeTokenizer(), use_schema_constraints=False) → 落盘JSONL+HTML；脚本见 `langextract_src/run_pipeline.py` |
| 环境隔离 | 启动前必须激活 `langextract_src/.venv`（`uv venv` 创建），规则固化进 `langextract_src/CLAUDE.md` |
| 关键参数 | `config`(第三方模型必须显式指定provider)、`use_schema_constraints`(未知兼容性时设False)、`tokenizer`(中日韩文本必须用UnicodeTokenizer)、`show_progress` |
| 输出（实测） | 每次运行恰好 2 个文件：`extraction_results.jsonl`(单文档单行) + `visualization.html`(自包含) |
| 字段订正 | `extraction_index` 是 1-based（非原版示例的 0-based）；`token_interval` 不出现在 JSONL 序列化结果中 |
| 模型接入 | DeepSeek 等第三方 OpenAI 兼容模型需走第 5 节"标准操作步骤"，不能简单套用原版 2.3 节的 `model_id` 自动路由 |

---

*本文档（v1.0）由对 `langextract-spec.md` 原版规范、`langextract` 源码二次核验（`resolver.py`/`core/tokenizer.py`/`providers/openai.py`/`providers/schemas/openai.py`/`providers/patterns.py`/`providers/router.py`），以及 `langextract_src/run_pipeline.py` 一次真实 DeepSeek 调用产出的本地文件（`extraction_results.jsonl`/`visualization.html`）逐字段交叉核验整理而成。凡与原版冲突之处均已在第 0 节列出对照并以本地实测为准。本次实测仅覆盖单文档、单 chunk、`use_schema_constraints=False`、`UnicodeTokenizer`、DeepSeek `deepseek-chat` 这一种参数组合，多文档批量、`extraction_passes>1`、`use_schema_constraints=True` 等场景的实际行为仍需后续补测确认。*
