# LangExtract 功能测试环境

独立的依赖隔离环境，用于对 `C:\GraphRAG-Agent\langextract`（LangExtract 源码）开展项目功能测试，与 `mineru_mvp/` 等其他组件互不污染。

## 环境状态（已完成）

| 项目 | 状态 |
|---|---|
| 虚拟环境 | `C:\GraphRAG-Agent\langextract_src\.venv`（`uv venv .venv --python 3.10`） |
| 依赖安装 | `uv pip install -e "C:\GraphRAG-Agent\langextract[test,all]" --python .venv`，以**可编辑模式**关联源码，改源码无需重装即可生效 |
| 已安装关键依赖 | `langextract==1.5.0`（editable）、`google-genai`（Gemini，核心依赖）、`openai`（`[all]` extra）、`pytest`/`tomli`（`[test]` extra）、`requests`/`pandas`/`pydantic` 等共 66 个包 |
| 离线测试验证 | `pytest tests/ -m "not live_api"` → **589 passed, 1 skipped**（已实测通过，证明环境功能完整） |

## 启动前必须先激活虚拟环境

与 `mineru_mvp/` 同样的约定：在本目录下执行任何 Python 命令前，先激活 `.venv`。

```powershell
cd C:\GraphRAG-Agent\langextract_src
.\.venv\Scripts\Activate.ps1
```

或免激活的等价方式：

```powershell
C:\GraphRAG-Agent\langextract_src\.venv\Scripts\python.exe <command>
```

## 后续功能测试步骤

### 1. 离线单元测试（已验证通过，无需密钥）

```powershell
cd C:\GraphRAG-Agent\langextract
C:\GraphRAG-Agent\langextract_src\.venv\Scripts\python.exe -m pytest tests/ -m "not live_api" -q
```

### 2. 真实模型联通的功能测试（需先配置密钥）

`.env` 中已预置三种 provider 的环境变量名（与 `langextract/factory.py` 解析逻辑一致），按需填一个即可：

- `GEMINI_API_KEY`（推荐，对应 `model_id="gemini-3.5-flash"` 等）
- `OPENAI_API_KEY`（对应 `model_id="gpt-4o"` 等，SDK 已随 `[all]` extra 装好）
- `OLLAMA_BASE_URL`（本地模型，默认 `http://localhost:11434`，需本机/远程已起 Ollama 服务）

填好密钥后，可参考 `docs/langextract-spec.md` 中的输入/输出规范，编写最小可运行示例（结构与 `mineru_mvp/run_pipeline.py` 类似），或直接跑仓库自带的带 `live_api` 标记的测试：

```powershell
C:\GraphRAG-Agent\langextract_src\.venv\Scripts\python.exe -m pytest C:\GraphRAG-Agent\langextract\tests -m live_api -q
```

## ✅ MVP 测试记录：DeepSeek（经 OpenAI Provider 接入）

`run_pipeline.py` 已**真实跑通**：自行构造的模拟文本 → DeepSeek（`deepseek-chat`，OpenAI 兼容 API）解析 → 结构化抽取结果落地为 JSONL + HTML 可视化。最终结果 **7/7 条抽取全部成功对齐定位**（`char_interval` 均非 `None`）。

```powershell
cd C:\GraphRAG-Agent\langextract_src
.venv\Scripts\python.exe run_pipeline.py
```

产物：`output\<时间戳>\extraction_results.jsonl` + `visualization.html`。

### 配置方式（严格遵循 `docs/langextract-spec.md` §2.3/2.4）

`.env` 新增：

```
DEEPSEEK_API_KEY=sk-...
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL_ID=deepseek-chat
```

### 过程中发现并解决的三个坑（记录下来，后续接其他 OpenAI 兼容模型时直接复用）

1. **Provider 路由冲突**：`model_id="deepseek-chat"` 会被默认正则路由到 **Ollama** provider（`OLLAMA_PATTERNS` 含 `^deepseek`），而不是 OpenAI provider。必须用规范文档 2.3 节"方式二"显式指定：
   ```python
   factory.ModelConfig(model_id="deepseek-chat", provider="openai",
                        provider_kwargs={"api_key": ..., "base_url": "https://api.deepseek.com"})
   ```

2. **Schema 模式不兼容**：默认 `use_schema_constraints=True` 会让 OpenAI provider 用 `response_format={"type":"json_schema", "strict":true}`（OpenAI 新版 Structured Outputs）。DeepSeek 官方文档只承诺兼容更早的 `{"type":"json_object"}`（JSON Output 模式）。本项目显式传 `use_schema_constraints=False`，规避该风险。

3. **中文文本对齐失败**（最关键的一个）：默认 `RegexTokenizer` 的词法正则 `[^\W\d_]+` 会把一长串连续的中文字符当成**一个 token**（不像英文靠空格分词），导致"特斯拉"这种 3 字词在被切碎前的原文 token 流里根本找不到匹配项，**几乎所有中文抽取结果的 `char_interval` 都会是 `None`**（已实测复现：未传 `tokenizer` 参数时 0/7 grounded）。源码中存在专门解决这个问题的 `langextract.core.tokenizer.UnicodeTokenizer`（对 CJK 字符强制逐字拆分，不合并）。修复方式：
   ```python
   from langextract.core import tokenizer as tokenizer_lib
   lx.extract(..., tokenizer=tokenizer_lib.UnicodeTokenizer())
   ```
   加上这一行后从 0/7 grounded 变为 7/7 grounded。**这是 `docs/langextract-spec.md` 未覆盖的一个重要补充点：对中文等无空格语言做抽取时，必须显式传 `UnicodeTokenizer`，否则默认分词器会让几乎所有抽取结果丢失原文定位信息。**

4.（次要）**Windows 控制台编码**：默认 GBK/cp936 控制台打印中文 + emoji 时会 `UnicodeEncodeError` 崩溃，脚本里已加 `sys.stdout.reconfigure(encoding="utf-8", errors="replace")` 规避。

## 规范参考

- [`../docs/langextract-spec.md`](../docs/langextract-spec.md)：LangExtract 输入/模型接入/输出规范
