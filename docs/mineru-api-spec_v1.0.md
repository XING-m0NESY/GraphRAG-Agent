# MinerU 云端 API 接入规范文档（v1.0）

> **版本说明**：本版本（v1.0）在原 [`mineru-api-spec.md`](./mineru-api-spec.md) 基础上，结合 `mineru_mvp/` 下**真实跑通两次**的 MinerU 云端 API 调用结果（实际生成的 `full.md`/`*_content_list.json`/`*_content_list_v2.json`/`*_model.json`/`layout.json`/`*_origin.pdf` 六类文件逐字段核对）做了校正与补全。**凡本地实测结果与官方文档/上一版描述冲突的地方，均以本地实测为准**，并在对应小节用「📌 实测校正」标注。
>
> 依据：
> - MinerU 官方 API 文档（`https://mineru.net/apiManage/docs`）
> - 开源项目输出文件参考（`https://opendatalab.github.io/MinerU/reference/output_files/`）
> - 本地实测产出（`mineru_mvp/output/20260616_140448/extracted/`、`mineru_mvp/output/20260616_141301/extracted/`，两次结果完全一致，文件命中均为同一 `full_zip_url`，因服务端缓存命中）
>
> 接入方式：**云端 API（mineru.net）**，本文不涉及本地/私有化部署方案。

---

## 0. 本版本核心变更（冲突对照表）

| 项目 | 上一版 / 官方文档描述 | 本地实测结果 | 结论 |
|---|---|---|---|
| `bbox` 坐标系 | 官方表述不一致（归一化0–1000 vs 像素坐标）；上一版曾误判为"与 `page_size` 同单位的页面点坐标" | 三份文件各用一套坐标：`model.json` 用 **0–1 小数**；`content_list.json`/`v2` 用 **0–1000 整数**（= 小数×1000 四舍五入）；`layout.json` 的 `para_blocks/lines/spans` 用**绝对页面点坐标**（与 `page_size` 同单位） | **以实测为准**，三套坐标系并存，详见第 5 节，**纠正上一版的错误结论** |
| `*_model.json` 字段 | 官方描述为 `cls_id`/`label`/`score`/`bbox`/`index` | 实测（`model_version=vlm`）字段为 `type`/`bbox`/`angle`/`content`/`merge_prev`（版面检测项）+ `type=ocr_text`/`bbox`/`text`/`score`（OCR项），**无 `cls_id`/`label`/`index`** | **以实测为准**，并标注该结构可能随后端（`pipeline`/`vlm`）不同而变化 |
| `*_middle.json`（`layout.json`）顶层字段 | `pdf_info`/`_backend`/`_version_name`（3个） | 实测为 `pdf_info`/`_backend`/`_ocr_enable`/`_vlm_ocr_enable`/`_version_name`（5个） | **以实测为准**，补全 2 个字段 |
| `*_middle.json` 页面级字段 | `preproc_blocks`/`page_idx`/`page_size`/`images`/`tables`/`interline_equations`/`para_blocks` | 实测为 `preproc_blocks`/`discarded_blocks`/`page_size`/`page_idx`/`para_blocks`（无图表测试样本，**未出现** `images`/`tables`/`interline_equations` 键） | **以实测为准**：`images`/`tables`/`interline_equations` 推断为"仅当文档含对应元素时才出现"的条件字段，消费代码需用 `.get()` 容错 |
| `content_list_v2.json` 结构 | 仅给出 `type=title` 一个臆测示例 | 实测出现 `type=title`（`title_content`+`level`）与 `type=paragraph`（`paragraph_content`）两种，本测试样本未出现 image/table/equation 类型 | **以实测为准**，补全 `paragraph` 类型示例 |
| `full_zip_url` 解压文件清单 | 列出 `full.md`/`*_content_list.json`/`*_middle.json`/`*_model.json`/`*_layout.pdf`/`*_span.pdf`/（HTML时）`main.html` | 实测（`model_version=vlm`，PDF 输入，未传 `extra_formats`）实际产出 6 个文件：`full.md`、`*_content_list.json`、`*_content_list_v2.json`、`*_model.json`、`layout.json`、`*_origin.pdf`；**未出现** `*_layout.pdf`、`*_span.pdf`、`main.html` | **以实测为准**：`*_layout.pdf`/`*_span.pdf` 在本次 `vlm` 后端测试中未产出（疑似 `pipeline` 后端专属或需额外参数开启，需后续用 `model_version=pipeline` 再测一次确认）；新增官方文档未提及的 `*_origin.pdf`（原始文件回传件） |
| `_backend` 取值 | 文档枚举为 `pipeline`/`vlm`/`office` | 请求时传 `model_version=vlm`，但 `layout.json._backend` 实测返回值为 **`"hybrid"`**（`_version_name="3.2.1"`） | **以实测为准**：`model_version` 与 `_backend` 不是同名直传关系，调用方传的是 `model_version`，服务端记录的是内部 `_backend` 标识，二者命名空间不同，文档消费时不要假设两者字符串相等 |

---

## 1. 支持的原始输入文件格式（沿用，无冲突）

云端 API 分两档接口，**输入格式与限制不同**，本项目（`mineru_mvp/`）采用「精准解析 API」的批量上传流程。

### 1.1 精准解析 API（本项目采用）

| 项目 | 内容 |
|---|---|
| 支持文件类型 | PDF、Doc、Docx、Ppt、Pptx、Xls、Xlsx、图片（png/jpg/jpeg/jp2/webp/gif/bmp）、HTML（需 `model_version=MinerU-HTML`） |
| 文件大小上限 | 200 MB（超限错误码 `-60005`） |
| 文件页数上限 | 200 页（超限错误码 `-60006`，需拆分文件重试） |
| 每账户每日额度 | 1000 页"最高优先级"解析额度，超出部分优先级降低（非直接拒绝） |
| 文件名要求 | 必须带正确的文件后缀名，否则报错 `-60002`（获取文件格式失败） |

实测输入：`mineru_mvp/sample_data/sample.pdf`（1127 字节，单页，`MediaBox [0 0 612 792]`，纯文本无图表），属于此档接口支持范围内的最小用例。

### 1.2 Agent 轻量解析 API（仅供对比，本项目未采用）

| 项目 | 内容 |
|---|---|
| 支持文件类型 | PDF、图片（png/jpg/jpeg/jp2/webp/gif/bmp）、Docx、Pptx、Xlsx（不含 Doc/Ppt/Xls 旧格式，不支持 HTML） |
| 大小/页数上限 | 10 MB / 20 页 |
| 鉴权 | 免登录、免 Token，按 IP 限频，超限返回 HTTP 429 |

---

## 2. MinerU Pipeline 执行思路与测试脚本路径

### 2.1 整体执行思路

```
本地 PDF（sample_data/sample.pdf）
  │
  ▼ ①申请上传URL  POST /api/v4/file-urls/batch        [mineru_client.apply_upload_url]
batch_id + 预签名 upload_url
  │
  ▼ ②上传文件字节  PUT <upload_url>                    [mineru_client.upload_file]
（服务端状态：waiting-file → pending/running → done|failed）
  │
  ▼ ③轮询结果      GET /api/v4/extract-results/batch/{batch_id}   [mineru_client.poll_batch_result]
state == done
  │
  ▼ ④下载结果包    GET <full_zip_url>                   [mineru_client.download_zip]
result.zip
  │
  ▼ ⑤本地解压落地                                       [run_pipeline.main，zipfile标准库]
output/<时间戳>/extracted/{full.md, *_content_list.json, *_content_list_v2.json, *_model.json, layout.json, *_origin.pdf}
  │
  ▼ ⑥结果摘要校验（文件清单 + full.md预览 + content_list按type计数）  [run_pipeline.summarize_result]
```

该思路对应规范文档第 1 版第 2.1 节，是**本地文件**接入云端 API 的唯一正确路径（区别于"单文件 `url` 接口"，后者要求文件已有公网下载地址，不适用于本地私有文档）。

### 2.2 测试脚本存放路径

| 路径 | 职责 |
|---|---|
| `C:\GraphRAG-Agent\mineru_mvp\.env` | 全部外部配置：`MINERU_API_BASE`、`MINERU_API_TOKEN`、`MINERU_MODEL_VERSION`、`MINERU_LANGUAGE`、`MINERU_ENABLE_TABLE`、`MINERU_ENABLE_FORMULA`、`MINERU_IS_OCR`、`MINERU_SAMPLE_PDF`、`MINERU_OUTPUT_DIR`、`MINERU_POLL_INTERVAL_SECONDS`、`MINERU_POLL_TIMEOUT_SECONDS` |
| `C:\GraphRAG-Agent\mineru_mvp\mineru_client.py` | API 封装层：`MinerUConfig`（读取 `.env`）、`apply_upload_url`、`upload_file`、`poll_batch_result`、`download_zip`、`MinerUAPIError` |
| `C:\GraphRAG-Agent\mineru_mvp\run_pipeline.py` | **Pipeline 主入口**，对应上面 ①\~⑥ 全部步骤，`python run_pipeline.py` 直接运行 |
| `C:\GraphRAG-Agent\mineru_mvp\sample_data\create_sample_pdf.py` | 零依赖生成测试用 PDF 的脚本 |
| `C:\GraphRAG-Agent\mineru_mvp\sample_data\sample.pdf` | 已生成的示例输入文件 |
| `C:\GraphRAG-Agent\mineru_mvp\output\<时间戳>\` | 每次运行产出：`01_apply_upload_url.json`（步骤①原始响应）、`02_final_result.json`（步骤③最终状态）、`result.zip`（步骤④原始压缩包）、`extracted\`（步骤⑤解压目录） |
| `C:\GraphRAG-Agent\mineru_mvp\README.md` | 运行步骤与预期结果说明（含真实运行截图） |

实测产出目录（已生成两次，结果一致）：
- `C:\GraphRAG-Agent\mineru_mvp\output\20260616_140448\extracted\`
- `C:\GraphRAG-Agent\mineru_mvp\output\20260616_141301\extracted\`

### 2.3 📌 环境隔离：启动 Pipeline 前必须先切换虚拟环境

为避免 `mineru_mvp/` 与本仓库下其他组件（如 `langextract/`）的依赖互相污染，本组件使用 `uv` 在自己的目录下创建了**独立虚拟环境** `C:\GraphRAG-Agent\mineru_mvp\.venv`，与依赖清单 `requirements.txt`（`requests`、`python-dotenv`）一一对应。**第 2.1 节描述的六步 Pipeline，在执行第一步之前，必须先完成本节的环境切换**，否则可能误用系统全局 Python 解释器，引入版本不一致或依赖缺失的问题。

**虚拟环境创建方式**（已完成，仅在 `.venv` 不存在或需要重建时执行）：

```powershell
cd C:\GraphRAG-Agent\mineru_mvp
uv venv .venv --python 3.10
uv pip install -r requirements.txt --python .venv
```

**每次启动 Pipeline 前的标准步骤**：

```powershell
# 1. 进入组件目录
cd C:\GraphRAG-Agent\mineru_mvp

# 2. 激活虚拟环境（PowerShell）
.\.venv\Scripts\Activate.ps1
# 提示符出现 (.venv) 前缀即代表激活成功

# 3. 在已激活环境下运行 Pipeline
python run_pipeline.py
```

Git Bash / WSL 等 POSIX 风格终端下的激活方式：

```bash
cd /c/GraphRAG-Agent/mineru_mvp
source .venv/Scripts/activate
python run_pipeline.py
```

**等价的免激活方式**（适合一次性/非交互式调用，效果与先激活再运行完全一致）：

```powershell
C:\GraphRAG-Agent\mineru_mvp\.venv\Scripts\python.exe run_pipeline.py
```

**注意事项**：

| 注意事项 | 说明 |
|---|---|
| 该 `.venv` 仅服务于 `mineru_mvp/` 一个组件 | 不要跨组件复用（如挪给 `langextract/` 使用），每个需要隔离的组件应各自拥有独立 `.venv` |
| 禁止向系统全局 Python `pip install` 本组件依赖 | 否则会引入本节开头所述的"环境污染"问题，违背隔离的初衷 |
| `.venv/` 已加入 `.gitignore` | 不会被提交到版本库，迁移/部署到新机器时需重新执行上面的创建步骤 |
| 激活状态校验 | 运行 `python -c "import sys; print(sys.executable)"`，确认输出路径位于 `mineru_mvp\.venv\Scripts\python.exe` 下，而不是系统 Python 路径 |
| 团队协作 / Claude Code 自动化场景 | 已在 `mineru_mvp/CLAUDE.md` 中固化为强制规则：任何在该目录下执行的命令都必须先满足本节的环境切换要求 |

---

## 3. Pipeline 执行关键参数规范

### 3.1 鉴权参数（所有接口前置条件）

| 参数 | 位置 | 取值范围 | 是否必传 | 说明 |
|---|---|---|---|---|
| `Authorization` | HTTP Header | 固定格式 `Bearer {token}` | **必传** | 缺失/格式错误返回 `A0202`；Token 失效返回 `A0211`，需重新在 mineru.net「个人中心 → API 管理」创建 |

### 3.2 文件级参数（`POST /api/v4/file-urls/batch` 的 `files[]` 元素，本项目采用的批量上传流程）

| 参数 | 类型 | 取值范围 | 是否必传 | 含义与使用要求 |
|---|---|---|---|---|
| `name` | string | 任意合法文件名，**必须带正确后缀**（`.pdf`/`.docx`/...） | **必传** | 后缀错误直接报错 `-60002`，本项目实测用 `sample.pdf` |
| `is_ocr` | bool | `true`/`false` | 否，默认 `false` | 扫描件/图片型 PDF 建议 `true`；本项目实测用默认值 `false`（纯文本 PDF 无需 OCR） |
| `data_id` | string | 英文字母/数字/下划线/短划线/句号组成，**≤128 字符** | 否 | 业务侧文档 ID，便于与下游系统对账；本项目未传 |
| `page_ranges` | string | 形如 `"2,4-6"`（指定页）或 `"2--2"`（第2页到倒数第二页） | 否 | 大文件验证阶段建议先限定小范围控制成本；本项目单页文档未传 |

### 3.3 批量级共享参数（与 `files[]` 同级，作用于该批次所有文件；与单文件接口 `POST /api/v4/extract/task` 的同名参数语义一致）

| 参数 | 类型 | 取值范围 | 是否必传 | 默认值 | 本项目实测取值 | 说明 |
|---|---|---|---|---|---|---|
| `model_version` | string | `pipeline` / `vlm` / `MinerU-HTML` | 否 | `pipeline` | `vlm` | 官方推荐 `vlm`；**📌 实测注意**：传 `vlm` 后服务端记录的内部 `_backend` 为 `"hybrid"`，二者不是同一字符串，不要在代码里做相等断言 |
| `language` | string | ISO 语言代码，如 `ch`/`en` | 否 | `ch` | `ch` | 仅对 `pipeline`/`vlm` 有效；英文文档建议显式传 `en` 以提升识别准确率 |
| `enable_table` | bool | `true`/`false` | 否 | `true` | `true` | "精准提取数值"场景**必须保持 `true`**，否则表格会被当作图片处理，丢失 `table_body` 结构化内容 |
| `enable_formula` | bool | `true`/`false` | 否 | `true` | `true` | 公式识别开关，仅对 `pipeline`/`vlm` 有效 |
| `extra_formats` | array[string] | 仅支持 `docx`/`html`/`latex`，可多选 | 否 | 不导出 | 未传 | 本项目未测试该参数，实测产出中无对应附加文件 |
| `callback` | string | HTTP/HTTPS URL | 否 | 不回调 | 未传 | 接收失败最多重推 5 次；本地 MVP 无公网地址，采用轮询代替 |
| `seed` | string | 英文字母/数字/下划线，**≤64 字符** | 否 | 无 | 未传 | 用于回调签名校验，仅在使用 `callback` 时有意义 |
| `no_cache` | bool | `true`/`false` | 否 | `false` | 未传（即 `false`） | **📌 实测验证**：两次提交同一文件返回了**完全相同**的 `full_zip_url`，证实默认会命中缓存复用结果而非重新解析；如需强制重新跑模型应传 `true` |
| `cache_tolerance` | int | 秒数 | 否 | `900` | 未传（即默认900秒） | 缓存命中的时间窗口 |

### 3.4 任务状态与轮询相关参数

| 参数/字段 | 位置 | 取值范围 | 说明 |
|---|---|---|---|
| `state` | 轮询响应 `data.extract_result[].state` | `waiting-file` / `pending` / `running` / `converting` / `done` / `failed` | **📌 实测顺序**：本项目两次运行均观测到 `waiting-file → done`（中间 `pending`/`running` 因解析速度快、轮询间隔 5 秒未采样到，大文件场景下会出现） |
| `MINERU_POLL_INTERVAL_SECONDS` | `.env`（脚本自定义，非 API 参数） | 正数，建议 ≥3 秒 | 轮询间隔，过小会增加无效请求 |
| `MINERU_POLL_TIMEOUT_SECONDS` | `.env`（脚本自定义，非 API 参数） | 正数，本项目默认 600 秒 | 超时后抛 `MinerUAPIError`，建议按文档页数适当调大 |

### 3.5 上传步骤参数

| 项 | 要求 |
|---|---|
| HTTP 方法 | `PUT` |
| 目标地址 | 步骤①返回的预签名 `upload_url`（**单次有效，对应单个文件**） |
| 请求体 | 本地文件原始字节（`mineru_client.upload_file` 以 `rb` 模式读取后直传，不做编码转换） |
| Header | **不附带** `Authorization`（预签名 URL 自带签名，转发 MinerU Token 是错误用法） |

---

## 4. 输出文件规范（以本地实测为准）

### 4.1 `full_zip_url` 解压后的实测文件清单

📌 **实测校正**：以下清单为 `model_version=vlm` + PDF 输入 + 未传 `extra_formats` 时的**真实产出**（两次运行完全一致），与官方文档/通用资料描述存在差异（见第 0 节对照表）。

| 文件（本次实测真实文件名示例） | 内容定位 | 是否官方文档曾提及 |
|---|---|---|
| `full.md` | Markdown 正文 | ✅ 一致 |
| `<uuid>_content_list.json` | 扁平化、按阅读顺序排列的内容列表（v1结构） | ✅ 一致 |
| `<uuid>_content_list_v2.json` | "统一类型+内容"新版内容列表（v2结构，3.0+） | ✅ 一致 |
| `<uuid>_model.json` | 模型原始推理结果 | ✅ 一致（但字段结构需按实测更新，见 4.4） |
| `layout.json` | 中间处理结果（即文档中的 `*_middle.json`） | ✅ 一致（命名以 API 实际返回为准，未带 `<uuid>` 前缀） |
| `<uuid>_origin.pdf` | **原始文件回传件**（与本地源文件字节数略有差异：源文件1127字节→回传1075字节，推测服务端做了重新封装/规范化） | ❌ 官方文档未提及，本次新发现 |
| ~~`*_layout.pdf`~~ | 可视化版面分析 PDF | ⚠️ 官方提及但**本次未产出** |
| ~~`*_span.pdf`~~ | 彩色框文本跨度可视化 PDF | ⚠️ 官方注明"仅 pipeline 后端"，本次用 `vlm` 后端**未产出**，与官方描述吻合 |
| ~~`main.html`~~ | HTML 输入时的正文 HTML | ⚠️ 本次输入为 PDF，未触发，不适用 |

> **后续验证 TODO**：建议补一次 `model_version=pipeline` 的对照测试，确认 `*_layout.pdf` 是否在该后端下产出，以彻底坐实"`*_layout.pdf` 是否后端相关"的推测。

### 4.2 `<uuid>_content_list.json`（v1 结构，实测字段与官方文档一致）

```json
{
  "type": "text",
  "text": "Total Revenue 2024: 1234567 USD",
  "bbox": [112, 189, 429, 207],
  "page_idx": 0
}
```

带标题层级的元素（实测第一个元素）：

```json
{
  "type": "text",
  "text": "MinerU MVP Test Document",
  "text_level": 1,
  "bbox": [112, 68, 537, 95],
  "page_idx": 0
}
```

字段说明（本测试样本仅含 `text` 类型，`image`/`table`/`equation` 类型字段沿用第一版文档描述，未在本次实测中校验，标注为「文档描述，未实测」）：

| 字段 | 含义 | 实测情况 |
|---|---|---|
| `type` | 元素类型 | 实测仅出现 `text`（样本无图表） |
| `text` | 文本内容 | ✅ 实测，逐字与源 PDF 内容一致 |
| `text_level` | 标题层级，无该字段=正文 | ✅ 实测：标题元素带 `text_level=1`，其余 7 个正文元素**不带该字段**（而非置为 null），消费时需用 `dict.get("text_level")` |
| `page_idx` | 页码，从0开始 | ✅ 实测，8 个元素均为 `0`（单页文档） |
| `bbox` | `[x0,y0,x1,y1]`，**0–1000 归一化坐标** | ✅ 实测并交叉验证（见第 5 节），📌 纠正上一版"等同页面点坐标"的误判 |
| `img_path`/`image_caption`/`table_body`/`table_caption`/`table_footnote`/`text_format` | image/table/equation 专属字段 | 文档描述，**本次样本未实测**（无图表/公式） |

### 4.3 `<uuid>_content_list_v2.json`（v2 结构，实测补全 `paragraph` 类型）

```json
// 标题元素（type=title）
{
  "type": "title",
  "content": {
    "title_content": [{"type": "text", "content": "MinerU MVP Test Document"}],
    "level": 1
  },
  "bbox": [112, 68, 537, 95]
}

// 正文段落元素（type=paragraph，📌 实测补全，第一版文档未给出该类型示例）
{
  "type": "paragraph",
  "content": {
    "paragraph_content": [{"type": "text", "content": "Total Revenue 2024: 1234567 USD"}]
  },
  "bbox": [112, 189, 429, 207]
}
```

> 实测确认：v2 结构里**不再有 `page_idx` 字段**（顶层结构本身是"按页分组的二维数组"：`[[ 第1页的元素... ], [ 第2页的元素... ]]`，页码由外层数组下标隐含，而不是像 v1 一样放在每个元素的 `page_idx` 字段里）。这是 v1/v2 之间一个容易踩坑的结构差异，消费 v2 时需要先按页展开再处理。

### 4.4 `<uuid>_model.json`（📌 实测字段与官方文档描述不同，已按 `model_version=vlm` 实测更新）

实测顶层结构是**按页分组的二维数组**（与 v2 content_list 同构）：`[[ 第1页的检测项... ]]`。每页内部分两类条目：

```json
// 版面检测项（无 OCR 文本，content 恒为 null）
{
  "type": "doc_title",
  "bbox": [0.114, 0.069, 0.538, 0.096],
  "angle": 0,
  "content": null
}
{
  "type": "text",
  "bbox": [0.113, 0.114, 0.723, 0.133],
  "angle": 0,
  "content": null,
  "merge_prev": false
}

// OCR 文本项（type 固定为 "ocr_text"）
{
  "type": "ocr_text",
  "bbox": [0.115, 0.113, 0.724, 0.135],
  "text": "",
  "score": 1.0
}
```

| 字段 | 含义 | 📌 与官方文档描述的差异 |
|---|---|---|
| `type` | 版面检测项取值如 `doc_title`/`text`；OCR 项固定为 `ocr_text` | 官方文档描述的是 `label` 字段，**实测字段名为 `type`，且取值集合也不同**（无 `header`，多了 `doc_title`/`ocr_text`） |
| `bbox` | **0–1 小数**坐标 | 与 `content_list.json` 的 0–1000 整数坐标**不是同一套**，见第 5 节 |
| `angle` | 检测框旋转角度（实测均为 `0`） | 官方文档未提及该字段 |
| `content` | 版面检测项恒为 `null` | 官方文档未提及该字段；猜测该字段用于某些场景下携带检测层直出的文本，本次测试中始终为空 |
| `merge_prev` | 是否与上一行合并（实测均为 `false`） | 官方文档未提及该字段 |
| `score` | 置信度，仅 `ocr_text` 项携带，实测恒为 `1.0` | 官方文档描述为所有检测项通用字段，**实测仅 OCR 项有此字段** |
| `text` | OCR 识别文本，**本次实测恒为空字符串 `""`**（疑似 `vlm` 后端下该字段不承担最终文本输出职责，真正文本在 `content_list.json`/`full.md` 中） | 官方文档未单独描述 |
| ~~`cls_id`~~ / ~~`index`~~ | 官方文档提及的字段 | **本次实测完全未出现**，可能是 `pipeline` 后端专属字段 |

> ⚠️ 以上结论基于 `model_version=vlm`（实际 `_backend=hybrid`）的单次测试样本，**`pipeline` 后端的 `model.json` 结构很可能不同**（更接近官方文档原始描述的 `cls_id`/`label`/`index`），下游代码如需同时兼容两种后端，建议做字段存在性判断（`"cls_id" in item` 等），不要假设字段集合固定。

### 4.5 `layout.json`（即 `*_middle.json`，📌 顶层与页面级字段均按实测补全/纠正）

**顶层字段**（实测 5 个，比第一版文档多 2 个）：

```json
{
  "pdf_info": [ /* 逐页数组，见下 */ ],
  "_backend": "hybrid",
  "_ocr_enable": false,
  "_vlm_ocr_enable": false,
  "_version_name": "3.2.1"
}
```

| 字段 | 实测值 | 说明 |
|---|---|---|
| `pdf_info` | 长度=1的数组（单页文档） | 逐页解析结果 |
| `_backend` | `"hybrid"` | 📌 与请求参数 `model_version=vlm` **不是同一字符串**，见第 0 节 |
| `_ocr_enable` | `false` | 对应请求参数 `is_ocr=false` |
| `_vlm_ocr_enable` | `false` | `vlm` 后端专属的 OCR 子开关，官方文档未提及，本次实测发现 |
| `_version_name` | `"3.2.1"` | MinerU 服务端版本号 |

**页面级字段**（`pdf_info[i]`，实测 5 个键，与第一版文档描述的 7 个键不同）：

```json
{
  "preproc_blocks": [ /* 预处理结果，结构与 para_blocks 相同 */ ],
  "discarded_blocks": [],
  "page_size": [612, 792],
  "page_idx": 0,
  "para_blocks": [ /* 见下，最终内容块，8 个，type 为 title/text */ ]
}
```

| 字段 | 实测情况 | 📌 与第一版文档的差异 |
|---|---|---|
| `page_size` | `[612, 792]`，**与源 PDF 的 `MediaBox` 完全一致** | 一致，且是第 5 节坐标换算的关键锚点 |
| `discarded_blocks` | `[]`（空数组） | 第一版文档**未提及**该字段，本次新发现（推测用于存放被判定为页眉页脚/水印等丢弃内容的块） |
| `images` / `tables` / `interline_equations` | **本次实测完全不存在这三个键** | 第一版文档列出了这三个键，**实测样本因无图表/公式未出现** —— 结论：这是**条件字段**，仅当文档含对应元素类型时才会出现，下游解析代码必须用 `.get(key, [])` 兜底，不能假设键一定存在 |
| `para_blocks[].type` | 实测出现 `title`（1个）、`text`（7个） | 与 `content_list.json` 的 `type` 取值一致（但 `content_list_v2.json` 用的是 `paragraph` 而非 `text`，三份文件 type 命名**不统一**，消费时需分别处理） |

**`para_blocks` 单元素实测结构**（含完整 `lines`/`spans` 层级）：

```json
{
  "bbox": [69, 54, 329, 76],
  "type": "title",
  "angle": 0,
  "index": 0,
  "level": 1,
  "lines": [
    {
      "bbox": [68, 50, 330, 79],
      "spans": [
        {
          "bbox": [68, 50, 330, 79],
          "type": "text",
          "content": "MinerU MVP Test Document",
          "score": 1.0
        }
      ]
    }
  ]
}
```

> 📌 与第一版文档"Level 1 blocks (table|image|chart) → Level 2 blocks → Lines → Spans"四层描述不同：本次实测的 `para_blocks` 元素（`type=title`/`text`）**直接是 Lines 的父级**，没有额外的"Level 1/Level 2 blocks"中间层——四层结构应该是**仅当 `type` 为 `table`/`image`/`chart` 时才会出现的嵌套形式**，本次纯文本样本未触发，第一版文档描述本身没有错，但**适用范围需要补充说明**：纯文本块（`title`/`text`）是 `para_block → lines → spans` 三层，图表类块（`table`/`image`/`chart`）才是文档原述的四层结构。

---

## 5. `bbox` 三套坐标系统精确换算关系（📌 本版本核心修正）

通过对**同一份测试文档、同一次解析结果**中三个文件的 `bbox` 数值逐元素比对，确认三套独立坐标系统：

| 文件 | 坐标系统 | 示例（标题元素） | 与页面实际尺寸的关系 |
|---|---|---|---|
| `<uuid>_model.json` | **0–1 小数**，按对应轴（x 相对页宽，y 相对页高）各自归一化 | `[0.114, 0.069, 0.538, 0.096]` | `x0 × page_width ≈ 实际点坐标` |
| `<uuid>_content_list.json` / `_v2.json` | **0–1000 整数**，= `model.json` 小数坐标 × 1000（四舍五入） | `[112, 68, 537, 95]` | 与 `model.json` 同源，**不是**页面点坐标，只是数值上恰好落在 0–800 区间，容易与下面一行的真实页面坐标混淆（这正是第一版文档误判的原因） |
| `layout.json`（`para_blocks`/`lines`/`spans`） | **绝对页面点坐标**，与 `page_size` 同单位，原点左上角，y 向下 | `[69, 54, 329, 76]`（page_size=`[612,792]`） | `x0 ÷ page_width = 69 ÷ 612 ≈ 0.1127`，`y0 ÷ page_height = 54 ÷ 792 ≈ 0.0682` —— 与 `model.json` 的 `[0.114, 0.069]` 高度吻合 |

**验证算式**（标题元素，三份文件互相吻合，误差仅来自不同处理阶段的像素级舍入）：

```
model.json (小数)      : x0=0.114        y0=0.069
                          × 1000 →
content_list.json (整数): x0=112  (≈114)  y0=68  (≈69)

layout.json (页面点)    : x0=69           y0=54
                          ÷ page_size[612,792] →
                          x0/612=0.1127    y0/792=0.0682   ≈ model.json 小数坐标
```

**结论与使用建议**：

1. 三套坐标系统**不能直接混用**，跨文件做位置比对前必须先统一到同一坐标系（推荐统一换算到 0–1 小数：`content_list.json` 除以 1000，`layout.json` 各自除以 `page_size` 对应轴）。
2. 做"页面内圈定/高亮"时，优先用 `layout.json` 的页面点坐标（信息最原始、与 `page_size` 直接对应，方便换算成图片像素坐标用于截图）。
3. 做"分块/排序/粗定位"时，`content_list.json` 的 0–1000 整数坐标够用且文件更小、结构更简单。
4. **第一版文档"已实证 `bbox` 与 `page_size` 同单位"的结论是错误的**（数值量级巧合导致误判，已在本版本订正），该结论**仅适用于 `layout.json`，不适用于 `content_list.json`**。

---

## 6. MVP 测试必传字段清单（沿用并核实，与实测一致）

### 6.1 鉴权

| 项 | 要求 |
|---|---|
| Header | `Authorization: Bearer {token}`，缺失/错误返回 `A0202`，过期返回 `A0211` |
| Token 获取 | 登录 mineru.net → 个人中心 → API 管理页面自行创建 |

### 6.2 本项目实际采用的批量上传接口必传字段

| 接口 | 必传字段 | 本项目实测取值 |
|---|---|---|
| `POST /api/v4/file-urls/batch` | `files`（数组，每项至少含 `name`） | `[{"name": "sample.pdf", "is_ocr": false}]` |
| `PUT <upload_url>` | 请求体为文件原始字节 | `sample.pdf` 全部字节 |

### 6.3 单文件接口必传字段（备查，本项目未使用，因输入为本地文件而非公网 URL）

| 字段 | 是否必传 |
|---|---|
| `url` | **是（唯一必填字段）** |

### 6.4 结果获取的必经步骤

1. 轮询 `GET /api/v4/extract-results/batch/{batch_id}`，直到 `data.extract_result[].state == "done"`（本项目实测路径为 `waiting-file → done`）。
2. 读取 `full_zip_url`，下载并解压。
3. **📌 实测验收标准更新**：解压目录中应存在 `full.md`、`*_content_list.json`、`*_content_list_v2.json`、`*_model.json`、`layout.json`、`*_origin.pdf` 共 6 个文件（而非第一版假设的 `*_middle.json`/`*_layout.pdf`/`*_span.pdf` 等命名），作为解析成功的验收基准。

### 6.5 常见错误码自查表（沿用，未在本次实测中触发，留作排障参考）

| 错误码 | 说明 | 处理建议 |
|---|---|---|
| `A0202` | Token 错误 | 检查 `Bearer ` 前缀与 Token 拼写 |
| `A0211` | Token 过期 | 重新创建 Token |
| `-500` | 传参错误 | 检查 `Content-Type` 与字段类型 |
| `-10001` | 服务异常 | 稍后重试 |
| `-10002` | 请求参数错误 | 核对必传字段 |
| `-60002` | 获取文件格式失败 | 文件名/URL 需带正确后缀名 |
| `-60003` | 文件读取失败 | 确认文件未损坏 |
| `-60005` | 文件大小超限（>200MB） | 拆分或压缩文件 |
| `-60006` | 文件页数超限（>200页） | 拆分文件或使用 `page_ranges` |
| `-60012` | 找不到任务 | 确认 `task_id` 正确且任务未过期删除 |
| `-60013` | 无权限访问该任务 | 只能查询自己账号创建的任务 |

---

## 7. 速查表（v1.0 更新版）

| 维度 | 结论 |
|---|---|
| 输入 | PDF/Doc/Docx/Ppt/Pptx/Xls/Xlsx/图片/HTML，≤200MB，≤200页，每日1000页高优额度；本项目走批量上传接口（本地文件场景） |
| Pipeline | 申请上传URL → PUT上传 → 轮询batch结果 → 下载`full_zip_url` → 解压 → 摘要校验；脚本见 `mineru_mvp/run_pipeline.py` + `mineru_client.py` |
| 环境隔离 | 启动前必须先激活 `mineru_mvp/.venv`（`uv venv` 创建，依赖见 `requirements.txt`），避免与 `langextract/` 等其他组件依赖冲突；规则已固化进 `mineru_mvp/CLAUDE.md`，详见第 2.3 节 |
| 输出（实测） | `full.md`、`*_content_list.json`、`*_content_list_v2.json`、`*_model.json`、`layout.json`、`*_origin.pdf`（6个文件，`*_layout.pdf`/`*_span.pdf`/`main.html`本次未产出） |
| 坐标系统 | `model.json`=0–1小数；`content_list*.json`=0–1000整数（=小数×1000）；`layout.json`=绝对页面点坐标（同`page_size`单位）——三套互不相同，需按需换算 |
| 布局信息 | `page_idx`（仅v1 content_list有，v2靠数组分页隐含）+`bbox`+`text_level`+`type`，表格走`table_body`(HTML，本次未实测)，细粒度定位下钻`layout.json: para_blocks→lines→spans` |
| 关键参数 | `model_version`(pipeline/vlm/MinerU-HTML)、`enable_table`(数值抽取场景必须true)、`language`、`no_cache`(默认false会命中缓存)、`cache_tolerance`(默认900秒) |
| MVP 必传 | Header `Authorization: Bearer {token}`；批量接口 `files[].name` 必填；单文件接口 `url` 必填 |

---

*本文档（v1.0）由对 MinerU 官方 API 文档、开源输出文件参考，以及 `mineru_mvp/` 项目两次真实云端 API 调用产出的本地文件（`full.md`/`*_content_list.json`/`*_content_list_v2.json`/`*_model.json`/`layout.json`/`*_origin.pdf`）逐字段交叉核验整理而成。凡与官方文档/上一版本冲突之处，均已在第 0 节列出对照并以本地实测为准。本次实测仅覆盖 `model_version=vlm`、单页纯文本 PDF 这一种组合，`pipeline`/`MinerU-HTML` 后端及图片/表格/公式/多页等场景的输出结构仍需后续补测确认，已在正文中标注「待验证」之处。*
