# BridgePipeline 接入与对接规范文档（v1.0）

> **BridgePipeline** = MinerU 解析输出 → LangExtract 结构化抽取 → 知识图谱构建 的桥接组件，代码位于 `C:\GraphRAG-Agent\kg_pipeline\`。本文档是 GraphRAG **索引阶段**（Indexing）的核心执行依据。
>
> **版本说明**：本文档全部内容均基于 BridgePipeline **两次真实端到端运行**的本地实际产出整理而成，不是设计稿。涉及 MinerU/LangExtract 各自的参数规范时，以 [`mineru-api-spec_v1.0.md`](./mineru-api-spec_v1.0.md)、[`langextract-spec-v1.0.md`](./langextract-spec-v1.0.md) 两份已实测文档为依据，并以 BridgePipeline 本次实际接入时**真正用到**的子集为准（两份文档涵盖的参数空间更大，本文档只收录与对接直接相关的部分）。
>
> 两次真实运行记录（本文档所有 JSON/GraphML 示例均逐字摘自这两次运行的实际产物，未编造）：
>
> | 运行 | 输入 | 输出目录 |
> |---|---|---|
> | 烟雾测试（无关系样本） | `mineru_mvp` 早期 `sample.pdf` 的真实解析结果 | `kg_pipeline\output\20260616_153923\` |
> | 完整验证（实体关系丰富样本） | `mineru_mvp` 新建 `sample_rich.pdf` 的真实解析结果 | `kg_pipeline\output\20260616_154431\` |

---

## 1. BridgePipeline 整体执行思路

### 1.1 流程图

```
MinerU 云端 API 解析产物（已完成，不在 BridgePipeline 内重新调用 MinerU）
*_content_list.json
        │
        ▼ ① mineru_adapter.load_content_list()  读取并校验 JSON 数组
        ▼ ② mineru_adapter.build_documents()    按 page_idx 分组、拼接为整页文本
list[lx.data.Document]  +  offset_map（页内字符偏移 → 原始元素 bbox 的反查表）
        │
        ▼ ③ run_pipeline.build_model_config()   显式构造 DeepSeek（OpenAI Provider）配置
        ▼ ④ lx.extract(...)                      实体(entity)/关系(relationship)抽取
list[lx.data.AnnotatedDocument]
        │
        ▼ ⑤ kg_builder.build_graph()             两遍扫描：先建实体节点，再解析关系边的 head/tail
        ▼ ⑥ NetworkXBackend.save()                导出图谱文件
output/<时间戳>/{documents.jsonl, extraction_results.jsonl, graph.graphml, nodes.json, edges.json}
        │
        ▼ ⑦ 终端打印摘要（页数/抽取数/grounded比例/未解析head-tail数/节点边数）
```

### 1.2 实际测试脚本存放路径

| 路径 | 职责 |
|---|---|
| `C:\GraphRAG-Agent\kg_pipeline\run_pipeline.py` | **BridgePipeline 主入口**，对应①\~⑦全部步骤；CLI：`python run_pipeline.py --mineru-content-list <path> [--output-dir <path>]` |
| `C:\GraphRAG-Agent\kg_pipeline\mineru_adapter.py` | 步骤①②：MinerU 输出 → LangExtract 输入的适配层 |
| `C:\GraphRAG-Agent\kg_pipeline\kg_builder.py` | 步骤⑤：LangExtract 抽取结果 → 图谱节点/边 |
| `C:\GraphRAG-Agent\kg_pipeline\kg_model.py` | 步骤⑥：`GraphBackend` 抽象接口 + `NetworkXBackend` 实现 |
| `C:\GraphRAG-Agent\kg_pipeline\.env` | `DEEPSEEK_API_KEY`/`DEEPSEEK_BASE_URL`/`DEEPSEEK_MODEL_ID` |
| `C:\GraphRAG-Agent\kg_pipeline\CLAUDE.md` | 启动前必须激活 `.venv` 的强制规则（见第 6 节） |
| `C:\GraphRAG-Agent\kg_pipeline\output\<时间戳>\` | 每次运行产出（见第 5 节） |
| `C:\GraphRAG-Agent\mineru_mvp\sample_data\create_sample_pdf_rich.py` | 本次验证新增：生成实体关系丰富的英文测试 PDF（中文会因 `/Helvetica` 基础字体无 CJK 字形而无法被手搓 PDF 正确渲染，故选用英文） |

### 1.3 环境隔离：启动前必须先激活子虚拟环境

`kg_pipeline/` 拥有独立 `uv` 虚拟环境 `kg_pipeline\.venv`，与 `mineru_mvp\.venv`、`langextract_src\.venv` 互不复用：

```powershell
cd C:\GraphRAG-Agent\kg_pipeline
uv venv .venv --python 3.10                                            # 仅 .venv 不存在时执行
uv pip install -r requirements.txt --python .venv                      # python-dotenv, networkx
uv pip install -e "C:\GraphRAG-Agent\langextract[all]" --python .venv  # langextract 可编辑安装

.\.venv\Scripts\Activate.ps1                                           # 每次启动前必须激活
python run_pipeline.py --mineru-content-list <path>
```

规则已固化为 `kg_pipeline\CLAUDE.md`（见第 6 节），免激活的等价方式：`.venv\Scripts\python.exe run_pipeline.py ...`。

---

## 2. MinerU Pipeline 关键参数规范（BridgePipeline 对接视角）

BridgePipeline **不重新调用** MinerU API（沿用 `mineru-api-spec_v1.0.md` 已验证的解析产物），但生成这份产物时的 MinerU 参数选择会直接影响 BridgePipeline 能拿到什么数据，故仍需明确：

| 参数 | 含义 | 取值范围 | 本次实测取值 | 对 BridgePipeline 的影响 |
|---|---|---|---|---|
| `model_version` | MinerU 解析后端 | `pipeline`/`vlm`/`MinerU-HTML` | `vlm` | 决定 `content_list.json` 的版面分割质量；本次两次运行均用 `vlm`，9/8 个元素均被正确识别为 `type="text"` |
| `enable_table` | 是否识别表格 | `true`/`false` | `true`（默认） | BridgePipeline v1 范围**不消费** `table` 类型元素（见第 4 节），该参数对本次结果无实际影响，但保留默认值以便未来扩展表格抽取 |
| `language` | 文档语言提示 | `ch`/`en`/... | `ch`（默认，未改） | **实测发现**：即使源文档是纯英文（`sample_rich.pdf`），仍用默认 `ch` 调用，MinerU 解析结果不受影响（`full.md`/`content_list.json` 正确还原英文原文），说明该参数对 OCR/版面检测的影响大于对文本语言判定的影响，BridgePipeline 对接时**不需要**根据源文档语言调整此参数 |
| `extra_formats` | 额外导出格式 | `docx`/`html`/`latex` | 未传 | BridgePipeline 只读取 `content_list.json`，与此参数无关 |
| `page_ranges` | 页码范围 | 如 `"1-5"` | 未传（解析整份文档） | 决定 `content_list.json` 里 `page_idx` 的覆盖范围；BridgePipeline 按 `page_idx` 分组，天然支持只解析了部分页的情况 |

**关键产出字段**（`*_content_list.json` 元素，BridgePipeline 实际读取的字段集）：

| 字段 | 类型 | 取值/范围 | BridgePipeline 使用方式 |
|---|---|---|---|
| `type` | string | 实测仅出现 `"text"`（两次运行的样本均无图表） | 只处理 `type=="text"` 的元素，其余类型 v1 跳过（见第 4 节） |
| `text` | string | 任意文本 | 拼接进对应 `page_idx` 的整页文本 |
| `page_idx` | int，从 0 开始 | 本次两次运行均只有 1 页（`page_idx=0`） | 决定分组到哪个 `lx.data.Document`（`document_id=f"page_{page_idx:04d}"`） |
| `bbox` | `[x0,y0,x1,y1]` | 见 `mineru-api-spec_v1.0.md` 第 5 节坐标说明 | 存入 `offset_map`，供后续按字符偏移反查（第 4.3 节） |
| `text_level` | int 或缺省 | 实测仅标题元素带 `1` | 本版本未使用（v1 不区分标题/正文做不同图谱处理，留作后续扩展） |

---

## 3. LangExtract Pipeline 关键参数规范（BridgePipeline 实际调用）

BridgePipeline 的 `lx.extract()` 调用（`run_pipeline.py`）严格复用 `langextract-spec-v1.0.md` §4/5 验证过的三条强制配置，并新增知识图谱专用的抽取 Schema：

| 参数 | 取值 | 含义 | 是否可调 | 依据 |
|---|---|---|---|---|
| `text_or_documents` | `list[lx.data.Document]`（步骤②产出，按页分组） | 待抽取正文 | 必填 | `langextract-spec-v1.0.md` §1.2 |
| `config` | `factory.ModelConfig(model_id="deepseek-chat", provider="openai", provider_kwargs={api_key, base_url})` | 强制路由到 OpenAI Provider | **不可省略**，否则 `deepseek-chat` 被误路由到 Ollama provider | §3.2 |
| `use_schema_constraints` | `False` | 避免 DeepSeek 不兼容的 strict `json_schema` 模式 | **不建议改为 True**（除非确认目标模型支持） | §4.3 |
| `tokenizer` | `tokenizer_lib.UnicodeTokenizer()` | 中日韩文本对齐的硬性要求 | **不可省略**（本次两轮测试虽均为英文/中英混合 few-shot，仍统一传此参数，对纯 Latin 文本无副作用，已实测验证：两次运行均 grounded 比例 100%） | §4.4 |
| `show_progress` | `False` | 关闭进度条，避免污染日志 | 可调 | — |
| `prompt_description` | 见 `run_pipeline.py: PROMPT_DESCRIPTION` | 要求模型输出 `entity`(`entity_type`) 与 `relationship`(`type`/`head`/`tail`) 两类抽取 | 知识图谱场景**必须**显式要求 `head`/`tail` 属性 | 第 4.2 节 |
| `examples` | 见 `run_pipeline.py: EXAMPLES`（1 条 few-shot 示例，含 4 个 entity + 3 个 relationship） | 引导模型遵循上述 Schema | 必填，不可为空 | `langextract-spec.md` §1.3 |

**实测调用效果对照**（两次真实运行）：

| 运行 | 输入页数 | 总抽取数 | entity | relationship | grounded 比例 | head/tail 未解析数 |
|---|---|---|---|---|---|---|
| 烟雾测试（`sample.pdf`，无真实关系内容） | 1 | 7 | 7 | 0 | 7/7 | 0 |
| 完整验证（`sample_rich.pdf`，实体关系丰富） | 1 | 13 | 7 | 6 | 13/13 | 0 |

---

## 4. MinerU ↔ LangExtract 接口对接规范

### 4.1 传输方式

**本地文件系统路径传递**，不经过 HTTP/消息队列/共享内存。MinerU 解析完成后的 `*_content_list.json` 文件路径作为 BridgePipeline 的命令行参数 `--mineru-content-list` 显式传入：

```powershell
python run_pipeline.py --mineru-content-list "..\mineru_mvp\output\<ts>\extracted\<uuid>_content_list.json"
```

两个组件**进程独立、运行时机独立**——MinerU 解析任务必须先在 `mineru_mvp/` 跑完并落盘，BridgePipeline 才能读取其产物；BridgePipeline 内部**不**触发或等待 MinerU 任务。

### 4.2 数据格式契约

| 环节 | 格式 | Schema 来源 |
|---|---|---|
| MinerU 输出（接口上游） | `*_content_list.json`，JSON 数组，元素含 `type`/`text`/`page_idx`/`bbox`/`text_level` | `mineru-api-spec_v1.0.md` §2.4/4.2 |
| BridgePipeline 中间产物（适配后） | `lx.data.Document(text=<整页拼接文本>, document_id=f"page_{page_idx:04d}")` 列表 + 旁路 `offset_map` | `langextract-spec-v1.0.md` §1.2（Document 字段契约）+ 本组件 `mineru_adapter.OffsetEntry` 自定义结构（非 LangExtract 原生概念） |
| LangExtract 输出（接口下游） | `list[lx.data.AnnotatedDocument]`，每个 `Extraction` 含 `extraction_class`/`extraction_text`/`char_interval`/`attributes` | `langextract-spec-v1.0.md` §3.2 |

### 4.3 衔接逻辑（核心适配细节）

1. **过滤**：只取 `content_list.json` 中 `type=="text"` 的元素（实测两次运行的样本均 100% 为 `text` 类型，未触发 `table`/`image`/`equation` 分支——这三类**明确列为 v1 范围之外**，`mineru_adapter.py` 源码注释已标注 TODO，不是被遗漏）。
2. **分组**：按 `page_idx` 分组，组内保持 `content_list.json` 原有数组顺序（即 MinerU 的阅读顺序），用 `"\n"` 连接成一个整页字符串。
3. **溯源映射**（衔接逻辑中最关键的一步）：拼接时记录每个原始元素在整页字符串中的起止偏移 `[start, end)`，连同该元素的 `bbox`/`page_idx` 存入 `offset_map[document_id]`。LangExtract 返回的 `char_interval` 是相对于**整页拼接文本**的偏移（不是相对单个原始元素），因此必须通过 `mineru_adapter.resolve_bbox()` 按区间重叠查找，反查出该抽取结果具体落在哪个原始 MinerU 元素上，从而拿到 `bbox`。
4. **页面 ↔ Document 一一对应**：`document_id` 固定格式 `f"page_{page_idx:04d}"`，是 MinerU `page_idx` 与 LangExtract `document_id` 之间唯一的对应关系，后续任何环节按 `document_id` 反查页码都依赖此命名约定。

### 4.4 本次实测验证的衔接正确性证据

完整验证运行中，`edges.json` 第一条边：

```json
{
  "src_id": "openai", "dst_id": "anthropic", "relation": "签署协议",
  "provenance": [{"document_id": "page_0000", "page_idx": 0,
                  "char_interval": [141, 197],
                  "bbox": [111, 170, 723, 209],
                  "alignment_status": "match_exact", "grounded": true}]
}
```

`bbox=[111, 170, 723, 209]` 与该页 `content_list.json` 中"OpenAI and Anthropic signed a 200 million USD..."文本元素的原始 `bbox` **完全一致**——证明"LangExtract 页内偏移 → MinerU 原始元素 bbox"的反查链路是正确的，这是衔接逻辑里风险最高、最容易出错的一环，已用真实数据验证通过。

---

## 5. BridgePipeline 最终输出参数规范（以本地实测产出为唯一标准）

每次运行在 `output/<时间戳>/` 下产出**恰好 5 个文件**（两次真实运行均如此，无例外）：

| 文件 | 类型 | 含义 | 使用场景 |
|---|---|---|---|
| `documents.jsonl` | JSON Lines | 适配后的 LangExtract 输入（调试用中间产物） | 排查"MinerU 内容是否被正确分页/拼接"问题，无需重跑整条链路即可肉眼核对 |
| `extraction_results.jsonl` | JSON Lines | LangExtract 原生输出（与 `langextract-spec-v1.0.md` §7.2 格式完全一致） | 复用 LangExtract 生态工具（如 `lx.visualize()` 生成 HTML 高亮校验） |
| `nodes.json` | JSON 数组 | 图谱节点（结构化、人类可读） | 程序化二次处理（如批量写入向量库做实体 Embedding、人工审核 `provisional` 节点） |
| `edges.json` | JSON 数组 | 图谱边（结构化、人类可读） | 同上，用于关系层面的二次处理/审核 |
| `graph.graphml` | XML（GraphML 标准格式） | 完整图谱，可直接导入 Neo4j / Gephi / yEd 等工具 | **GraphRAG 检索阶段的直接输入**；或作为后续切换 `Neo4jBackend` 时的迁移数据源 |

### 5.1 `nodes.json`：单个节点对象字段规范

| 字段 | 类型 | 含义 | 取值/范围 | 使用场景 |
|---|---|---|---|---|
| `node_id` | string | 节点唯一标识 | `extraction_text` 经 `strip+lower+空白折叠` 归一化后的字符串（如 `"openai"`） | 图谱内部去重/合并 key，**不用于展示** |
| `label` | string | 展示用原文文本 | 首次出现时的原始大小写（如 `"OpenAI"`） | UI 展示、检索结果高亮 |
| `node_type` | string | 节点类别 | 当前固定为 `"entity"`（对应 LangExtract `extraction_class`） | 后续若扩展多类节点（如 `"event"`）可按此字段区分渲染样式 |
| `attributes` | object | 实体属性 | 实测出现 `entity_type`：`Person`/`Organization`/`Location`/`Amount`（按 prompt 要求） | 图谱节点的分类着色、检索过滤条件（如"只查组织机构节点"） |
| `provisional` | bool | 是否为关系解析时自动新建的"占位"节点 | 实测两次运行均为 `false`（所有 `head`/`tail` 都成功匹配到已抽取实体） | `true` 时应人工复核——意味着某条关系引用了一个未被单独抽取为实体的名词 |
| `grounded` | bool | 该节点是否至少有一次出现成功对齐回原文 | 实测全部 `true` | `false` 时不应作为高置信度证据使用，仅供参考 |
| `occurrence_count` | int | 该节点合并了几次出现 | 实测两次运行均为 `1`（单页文档，每个实体只出现一次） | 出现次数可作图谱可视化中节点大小的权重依据 |
| `provenance` | array | 溯源记录列表，每条对应一次原始出现 | 见 5.3 | 检索阶段回填"这个实体来自第几页、原文什么位置" |

### 5.2 `edges.json`：单条边对象字段规范

| 字段 | 类型 | 含义 | 取值/范围 | 使用场景 |
|---|---|---|---|---|
| `src_id` / `dst_id` | string | 边两端节点的 `node_id` | 必为 `nodes.json` 中存在的 `node_id` | 图遍历/路径查询的起止点 |
| `relation` | string | 关系类型 | 实测出现 `"签署协议"`/`"位于"`/`"任职于"`/`"合作计划"`/`"投资方"`（模型按 prompt 自由生成，非枚举约束） | 检索阶段的关系过滤条件、关系类型统计 |
| `attributes.context` | string | 该关系对应的原文片段（即 `extraction_text`） | 任意字符串 | 人工核验"这条边的依据原文是什么" |
| `grounded` / `occurrence_count` / `provenance` | 同节点 | 含义同 5.1 | — | 同上 |

### 5.3 `provenance` 数组元素字段规范（节点/边通用）

| 字段 | 类型 | 含义 | 取值/范围 | 使用场景 |
|---|---|---|---|---|
| `document_id` | string | 来源页面 ID | 格式 `"page_NNNN"` | 关联回 BridgePipeline 内部的页面分组 |
| `page_idx` | int 或 `null` | 原始 MinerU 页码 | 从 0 开始；`null` 表示反查 bbox 失败（理论上仅在该抽取未对齐时出现） | 跳转回原始 PDF 对应页 |
| `char_interval` | `[start, end]` 或 `null` | 在整页拼接文本中的字符区间 | `null` 表示未对齐（ungrounded） | 在 `documents.jsonl` 对应文本上做字符级高亮 |
| `bbox` | `[x0,y0,x1,y1]` 或 `null` | 反查到的 MinerU 原始元素边界框 | 坐标系见 `mineru-api-spec_v1.0.md` 第 5 节 | 在原始 PDF 渲染图上画框标注，支撑"点击实体跳转到原文位置"的前端交互 |
| `alignment_status` | string 或 `null` | 对齐质量 | `match_exact`/`match_fuzzy`（实测两次运行出现的两种值） | 评估证据可信度，`match_fuzzy` 较多时可考虑人工抽检 |
| `grounded` | bool | 是否成功对齐 | 实测两次运行均 100% 为 `true` | 同节点级别的 `grounded` 字段，逐次出现的明细版本 |

### 5.4 `graph.graphml` 字段规范（与 JSON 文件的关键差异）

GraphML 属性值要求标量类型，因此复杂结构在导出时做了 JSON 字符串化，**与 `nodes.json`/`edges.json` 不是同一套字段形态**：

| 字段 | 节点/边 | 类型 | 与 JSON 文件的关系 |
|---|---|---|---|
| `label`/`node_type`/`provisional`/`grounded`/`occurrence_count` | 节点 | 标量（string/bool/int） | 与 `nodes.json` 同名字段值一致 |
| `attributes_json` | 节点/边 | string（JSON 编码） | 等价于 `nodes.json`/`edges.json` 里的 `attributes` 字段，但序列化为字符串 |
| `provenance_json` | 节点/边 | string（JSON 编码） | 等价于 `provenance` 数组，序列化为字符串 |
| `relation`/`grounded`/`occurrence_count` | 边 | 标量 | 与 `edges.json` 同名字段值一致 |
| `id` | 边 | string（如 `"0"`） | **实测发现**：`networkx.write_graphml` 对 `MultiDiGraph` 自动追加的边序号，用于区分两节点间的多条并行边，本组件代码未显式生成，是 networkx 的默认行为 |

> 已用 `networkx.read_graphml()` 反读验证：7 节点 6 边全部正确还原，字段无丢失（详见第 1 节运行记录）。

---

## 6. 子虚拟环境强制规则（CLAUDE.md）

已在 `C:\GraphRAG-Agent\kg_pipeline\CLAUDE.md` 中固化，核心规则摘录：

> **⚠️ Mandatory: activate the local virtual environment first**
> Whenever BridgePipeline is started (`run_pipeline.py`，或本目录下任何脚本/REPL)，必须先激活本目录下的 `.venv`，禁止使用系统全局 Python，禁止跨组件复用 `mineru_mvp/.venv` 或 `langextract_src/.venv`。

完整内容（激活命令、免激活等价方式、`.venv` 重建步骤、禁止事项清单、关键文件表、LangExtract 强制参数提醒）见该文件全文，本文档不重复摘录，避免后续两处不同步。

---

## 7. 速查表

| 维度 | 结论 |
|---|---|
| 执行思路 | MinerU产物(`content_list.json`)→适配为按页Document→DeepSeek抽取entity/relationship→两遍扫描建图→NetworkX导出；脚本见 `kg_pipeline/run_pipeline.py` |
| 环境隔离 | 启动前必须激活 `kg_pipeline/.venv`，规则见 `kg_pipeline/CLAUDE.md` |
| MinerU侧关键参数 | `model_version=vlm`、`enable_table=true`（默认，v1未消费表格）；BridgePipeline只读 `type="text"` 元素的 `text`/`page_idx`/`bbox` |
| LangExtract侧关键参数 | `config(provider="openai")` 强制路由、`use_schema_constraints=False`、`tokenizer=UnicodeTokenizer()` 三者缺一不可 |
| 接口对接 | 本地文件路径传递（非网络接口）；衔接核心是"按page_idx分组+整页拼接+字符偏移→bbox反查表" |
| 关系建模 | LangExtract 无原生三元组，靠 `relationship` 抽取的 `attributes.head`/`attributes.tail` 字符串匹配已抽取实体来构边 |
| 最终输出 | 每次运行恰好5个文件：`documents.jsonl`/`extraction_results.jsonl`/`nodes.json`/`edges.json`/`graph.graphml`；`graph.graphml` 是GraphRAG检索阶段的直接输入 |
| 实测验证 | 完整验证运行：13条抽取100%grounded，7节点6边，0个未解析head/tail，bbox反查链路已用真实数据核对一致 |

---

*本文档基于 `kg_pipeline/run_pipeline.py` 两次真实运行（`output/20260616_153923/`、`output/20260616_154431/`）的本地实际产出逐字段整理，所有 JSON/GraphML 示例均直接摘自这些文件，未经编造。MinerU/LangExtract 各自更完整的参数空间见 `mineru-api-spec_v1.0.md`/`langextract-spec-v1.0.md`；本文档只收录 BridgePipeline 对接场景下实际用到的子集。`table`/`image`/`equation` 类型元素的抽取、多页文档的跨页关系解析、`Neo4jBackend` 均为已知的后续迭代方向，未在本版本验证范围内。*
