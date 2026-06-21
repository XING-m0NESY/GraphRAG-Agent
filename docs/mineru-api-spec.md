# MinerU 云端 API 接入规范文档

> 依据：MinerU 官方 API 文档（`https://mineru.net/apiManage/docs`）及开源项目输出文件参考（`https://opendatalab.github.io/MinerU/reference/output_files/`）逐项核验整理。
> 接入方式：**云端 API（mineru.net）**，本文不涉及本地/私有化部署方案。
> 用途：作为多模态 RAG / GraphRAG 系统中「文档解析层」的接入规范，明确输入约束、输出文件结构、版面定位信息和 MVP 测试必传参数，供后续开发与排查问题对齐。

---

## 1. 支持的原始输入文件格式

云端 API 分两档接口，**输入格式与限制不同**，本项目当前采用「精准解析 API」。

### 1.1 精准解析 API（本项目采用）

| 项目 | 内容 |
|---|---|
| 支持文件类型 | PDF、Doc、Docx、Ppt、Pptx、Xls、Xlsx、图片（png/jpg/jpeg/jp2/webp/gif/bmp）、HTML（需 `model_version=MinerU-HTML`） |
| 文件大小上限 | 200 MB（超限错误码 `-60005`） |
| 文件页数上限 | 200 页（超限错误码 `-60006`，需拆分文件重试） |
| 每账户每日额度 | 1000 页"最高优先级"解析额度，超出部分优先级降低（非直接拒绝） |
| 文件名要求 | 必须带正确的文件后缀名，否则报错 `-60002`（获取文件格式失败） |

### 1.2 Agent 轻量解析 API（仅供对比，非本次采用）

| 项目 | 内容 |
|---|---|
| 支持文件类型 | PDF、图片（png/jpg/jpeg/jp2/webp/gif/bmp）、Docx、Pptx、Xlsx（不含 Doc/Ppt/Xls 旧格式，不支持 HTML） |
| 大小/页数上限 | 10 MB / 20 页 |
| 鉴权 | 免登录、免 Token，按 IP 限频，超限返回 HTTP 429 |

---

## 2. 云端 API 输出格式规范

### 2.1 接口调用与产出物的整体关系

```
[上传/指定文件 URL]
  → POST /api/v4/extract/task           （单文件，提交 url 创建任务，返回 task_id）
  → POST /api/v4/file-urls/batch         （多文件，先申请上传链接，PUT 文件后自动建任务，返回 batch_id + file_urls）
  → GET  /api/v4/extract/task/{task_id}              （单任务查询，轮询 state）
  → GET  /api/v4/extract-results/batch/{batch_id}    （批量任务查询）
  → state=done 后取 full_zip_url，下载并解压
  → 解压目录即为最终输出文件集合（见 2.3）
```

### 2.2 任务查询响应字段（决定何时可以取产出物）

**单任务查询** `GET /api/v4/extract/task/{task_id}`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `code` | int | 状态码，`0` 为成功 |
| `msg` | string | 处理信息 |
| `trace_id` | string | 请求追踪 ID |
| `data.task_id` | string | 任务 ID |
| `data.data_id` | string | 创建任务时传入的业务数据 ID（未传则为空） |
| `data.state` | string | 任务状态：`done`（完成）/ `pending`（排队中）/ `running`（解析中）/ `converting`（格式转换中）/ `failed`（失败） |
| `data.full_zip_url` | string | **解析结果压缩包下载链接**，`state=done` 时有效，包含 Markdown、JSON 及其他导出格式 |
| `data.err_msg` | string | 失败原因，`state=failed` 时有效 |
| `data.extract_progress.extracted_pages` | int | 已解析页数，`state=running` 时有效 |
| `data.extract_progress.total_pages` | int | 文档总页数，`state=running` 时有效 |
| `data.extract_progress.start_time` | string | 解析开始时间，`state=running` 时有效，如 `2025-01-20 11:43:20` |

**批量查询** `GET /api/v4/extract-results/batch/{batch_id}`：返回 `data.extract_result[]` 数组，每个元素字段同上，并额外包含 `file_name`（文件名）；`state` 多一个取值 `waiting-file`（等待文件上传完成）。

### 2.3 `full_zip_url` 解压后的文件清单与字段说明

| 文件 | 内容定位 | 关键字段/结构 |
|---|---|---|
| `full.md` | **Markdown 正文**，图片/表格以相对路径引用 `images/` 目录下文件 | 纯文本 Markdown，无额外字段，可直接作为 LLM 输入或 LangExtract 的 `Document.text` 来源 |
| `*_content_list.json` | **扁平化、按阅读顺序排列的内容列表**（JSON 数组），是做精准定位/分块的首选文件 | 见 2.4，逐元素字段：`type`、`page_idx`、`bbox`、及类型专属字段 |
| `*_content_list_v2.json`（v3.0+ 新结构） | 内容列表的"统一类型+内容"新版结构 | 顶层 `type` + `content`（如标题的 `title_content`/`level`）+ `bbox`，结构与 v1 不同，见 2.4 |
| `*_middle.json`（API 文档中称 `layout.json`） | **分段后的中间处理结果**，是版面层级信息最完整的文件 | 顶层 `pdf_info`（逐页数组）、`_backend`（解析后端：pipeline/vlm/office）、`_version_name`（MinerU 版本号）；详见第 3 节 |
| `*_model.json` | **模型原始推理结果**（版面检测框 + 分类，未做阅读顺序整理） | 每个检测框：`cls_id`、`label`（如 `header`/`doc_title`/`text`）、`score`（置信度）、`bbox`、`index`（框序号） |
| `*_layout.pdf` | 可视化版面分析结果 PDF（标注阅读顺序与内容块类型） | 仅供人工核验，无结构化数据 |
| `*_span.pdf` | 彩色框标注文本跨度的可视化 PDF（仅 pipeline 后端产出） | 仅供人工核验 |
| `main.html`（仅当输入为 HTML、`model_version=MinerU-HTML`） | 提取后的正文 HTML | — |
| `extra_formats` 指定的附加文件（`docx`/`html`/`latex`，需在创建任务时通过 `extra_formats` 参数显式请求） | 对应格式的转换结果 | 各自标准文件格式，非 MinerU 专有结构 |

> **MVP 取数建议**：做 RAG/GraphRAG 分块与定位，优先消费 `*_content_list.json`（结构简单、按阅读顺序、自带 `page_idx`+`bbox`）；只需要纯文本时用 `full.md`；需要更细粒度版面层级（行/span级）再下钻 `*_middle.json`。

### 2.4 `content_list.json` 各类型元素字段详解

**v1 结构**（当前主流，按元素类型扁平输出，每个元素都有 `type`/`page_idx`/`bbox`）：

```json
// 文本/标题元素
{
  "type": "text",
  "text": "The response of flow duration curves to afforestation",
  "text_level": 1,
  "bbox": [62, 480, 946, 904],
  "page_idx": 0
}

// 图像元素
{
  "type": "image",
  "img_path": "images/<hash>.jpg",
  "image_caption": ["Fig. 1. Annual flow duration curves..."],
  "image_footnote": [],
  "bbox": [62, 480, 946, 904],
  "page_idx": 1
}

// 表格元素
{
  "type": "table",
  "img_path": "images/<hash>.jpg",
  "table_caption": ["Table 2 Significance of..."],
  "table_footnote": ["indicates that the rainfall..."],
  "table_body": "<html><body><table>...</table></body></html>",
  "bbox": [62, 480, 946, 904],
  "page_idx": 5
}

// 公式元素
{
  "type": "equation",
  "img_path": "images/<hash>.jpg",
  "text": "$$Q_{\\%}=f(P)+g(T)$$",
  "text_format": "latex",
  "bbox": [62, 480, 946, 904],
  "page_idx": 2
}
```

字段说明：

| 字段 | 含义 |
|---|---|
| `type` | 元素类型：`text` / `image` / `table` / `equation`（另有 `chart`/`code`/`list` 等扩展类型） |
| `text` | 文本内容（`text`/`equation` 类型有效；`equation` 时为 LaTeX 源码） |
| `text_level` | 标题层级，无该字段或为空表示正文，`1` 为一级标题，依此类推 |
| `text_format` | 文本格式标记，如 `latex`（公式专用） |
| `img_path` | 该元素对应的裁剪图片相对路径（`image`/`table`/`equation` 均会生成裁剪图，便于多模态场景直接取图） |
| `image_caption` / `image_footnote` | 图片的图题/脚注（数组，可能为空数组） |
| `table_caption` / `table_footnote` | 表格的表题/脚注（数组，可能为空数组） |
| `table_body` | 表格内容，**HTML 表格字符串**（含 `<table>` 标签），需要时可再解析为结构化数据 |
| `page_idx` | 元素所在页码，**从 0 开始** |
| `bbox` | 元素边界框 `[x0, y0, x1, y1]`，详见第 3 节坐标说明 |

**v2 结构**（`content_list_v2.json`，3.0+ 新格式，"统一类型 + 内容"包裹）：

```json
{
  "type": "title",
  "content": {
    "title_content": [{"type": "text", "content": "1 Introduction"}],
    "level": 1
  },
  "bbox": [83, 121, 917, 156]
}
```

> 与 v1 的主要差异：所有类型统一用 `type` + `content`（内嵌子结构，标题用 `title_content`/`level`，正文/图表的内嵌字段随类型不同）包裹，**不再是每种类型各自一套平铺字段**。MVP 阶段建议先固定消费 v1 结构（字段更直白、文档示例更完整），待业务稳定后再评估是否切换 v2。

### 2.5 `middle.json` 顶层结构（补充，用于深度定位需求）

```
顶层
├── pdf_info: [ ... ]          # 逐页数组
│    ├── page_idx              # 页号，从0开始
│    ├── page_size              # [width, height]
│    ├── preproc_blocks         # 预处理后的未分段结果
│    ├── images / tables / interline_equations   # 各类块原始检测结果列表
│    └── para_blocks            # 分段整理后的最终内容块（推荐消费）
├── _backend                    # 解析后端：pipeline / vlm / office
└── _version_name               # MinerU 版本号
```

`para_blocks` 内部层级（用于比 `content_list.json` 更细粒度的版面还原）：

```
Level 1 blocks (table | image | chart)
  └── Level 2 blocks
        └── Lines（行，含 bbox）
              └── Spans（跨度，含 bbox、type、content 或 image_path）
```

---

## 3. 文档解析后的布局（Layout）信息梳理 —— 为后续精准提取数值提供支撑

| 信息项 | 来源文件 | 字段 | 用途 |
|---|---|---|---|
| **页码定位** | `content_list.json` / `middle.json` | `page_idx`（从 0 开始） | 定位数值/实体所在页，支撑多模态溯源、引用标注 |
| **元素边界框** | `content_list.json` / `model.json` / `middle.json` | `bbox: [x0, y0, x1, y1]` | 在页面内圈定元素位置，用于截图核验、表格/图表的视觉定位 |
| **页面尺寸** | `middle.json: pdf_info[].page_size` | `[width, height]` | `bbox` 坐标的参照系；**官方文档对 `bbox` 坐标系表述不完全一致**（部分说明为归一化到 0–1000，但示例 JSON 中的数值看起来更接近页面像素坐标）。**[已实证]** `mineru_mvp/` MVP 实测：对一个 `MediaBox [0 0 612 792]` 的 PDF，返回的 `layout.json: pdf_info[0].page_size = [612, 792]`，与 `content_list.json` 中 `bbox`（如 `[112, 68, 537, 95]`）处于同一数值量级 —— 说明 **`bbox` 与 `page_size` 同单位（页面点/像素坐标），原点在左上角，并非归一化到 0–1000**。MVP 阶段建议：直接按 `bbox` 原始数值结合该页 `page_size` 做相对定位（如需归一化可自行除以 `page_size`），不要假设固定的 0–1000 范围；不同分辨率/扫描件的实际比例仍建议结合线上返回数据做单测校验 |
| **阅读顺序** | `content_list.json` 数组顺序 / `*_layout.pdf` 可视化 | 数组下标隐式表示顺序 | 决定文本拼接顺序、跨页表格/段落的上下文衔接 |
| **标题层级** | `content_list.json` | `text_level`（1/2/3…，空值=正文） | 还原文档大纲结构，用于 GraphRAG 的章节级分块/父子关系建模 |
| **元素类型分类** | `content_list.json` / `model.json` | `type` / `label`（`text`/`title`/`image`/`table`/`equation`/`header`/`doc_title` 等） | 区分正文、标题、图、表、公式，决定后续走"文本抽取"还是"表格结构化"还是"公式渲染"分支 |
| **置信度** | `model.json` | `score` | 评估版面检测可靠性，低置信度元素可标记为待人工复核 |
| **裁剪图** | `content_list.json` | `img_path`（image/table/equation 均有） | 直接喂给多模态模型做图表理解，无需自行从原文件裁图 |
| **表格结构** | `content_list.json` | `table_body`（HTML 表格字符串） | 解析为行列结构化数据，支撑"从表格中精准提取数值"的需求 |
| **图/表的题注与脚注** | `content_list.json` | `image_caption`/`image_footnote`/`table_caption`/`table_footnote` | 数值的单位、统计口径等关键限定信息常在题注/脚注中，提取数值时应与正文元素一并读取，不可只看 `table_body` |
| **细粒度行/跨度级定位** | `middle.json: para_blocks` | `lines[].bbox`、`spans[].bbox` + `type`/`content` | 当 `content_list.json` 的整段粒度不够（如需要定位段落内某一行/某个数字所在的具体跨度）时下钻使用 |

> **精准提取数值的推荐链路**：`content_list.json` 中 `type=table` 的元素 → 取 `table_body`（HTML）解析出行列 → 结合同元素的 `table_caption`/`table_footnote` 确认单位与统计口径 → 用 `bbox` + `page_idx` 回填溯源信息（页码+位置），供前端高亮或人工核验。正文中出现的数值同理，从 `type=text` 元素的 `text` 字段中按规则/LLM 抽取，再用该元素的 `bbox`/`page_idx` 做溯源定位。

---

## 4. MVP 测试必传字段清单（云端 API 路径）

### 4.1 鉴权（所有接口前置条件）

| 项 | 要求 |
|---|---|
| Header | `Authorization: Bearer {token}`，缺失/错误返回 `A0202`，过期返回 `A0211` |
| Token 获取 | 登录 mineru.net → 个人中心 → API 管理页面自行创建 |

### 4.2 单文件解析：`POST /api/v4/extract/task`

| 字段 | 必传 | MVP 阶段建议取值 |
|---|---|---|
| `url` | **是（唯一必填字段）** | 待解析文件的可公网访问下载链接 |
| `is_ocr` | 否 | 扫描件/图片型 PDF 建议设为 `true` |
| `enable_formula` | 否（默认 `true`） | 保持默认，除非明确不需要公式识别 |
| `enable_table` | 否（默认 `true`） | 保持默认，"精准提取数值"场景必须保持 `true` |
| `language` | 否（默认 `ch`） | 中文文档保持默认；英文文档建议显式传 `en` |
| `model_version` | 否（默认 `pipeline`） | 官方推荐 `vlm`，效果更好，MVP 建议显式指定 `vlm` 并与 `pipeline` 做一次效果对比 |
| `page_ranges` | 否 | 大文件 MVP 验证阶段建议先传小范围（如 `"1-5"`）控制成本和等待时间 |
| `extra_formats` | 否 | 若需要 docx/html/latex 导出再传，MVP 默认可不传 |
| `data_id` | 否 | 建议传入业务侧文档 ID，便于和下游 GraphRAG 文档表对账 |
| `callback` / `seed` | 否 | MVP 阶段本地无公网回调地址时不传，采用轮询方式 |
| `no_cache` | 否（默认 `false`） | 反复测试同一文件时如需强制重新解析可设为 `true` |
| `cache_tolerance` | 否（默认 900 秒） | 默认即可 |

### 4.3 批量文件解析：`POST /api/v4/file-urls/batch`

| 字段 | 必传 | 说明 |
|---|---|---|
| `files` | **是** | 数组，每个元素至少包含 `name`（**必填**，需带正确后缀名，否则报错 `-60002`） |
| `files[].is_ocr` / `data_id` / `page_ranges` | 否 | 同上 |

调用后返回 `data.batch_id` + `data.file_urls[]`，需对 `file_urls` 逐一 `PUT` 上传文件内容后任务才会开始排队（状态会先是 `waiting-file`）。

### 4.4 结果获取的必经步骤（无论单文件/批量）

1. 轮询 `GET /api/v4/extract/task/{task_id}`（或批量接口），直到 `data.state == "done"`。
2. 读取 `data.full_zip_url`，下载并解压。
3. 校验解压目录中至少存在 `full.md` 与 `*_content_list.json`，作为解析成功的最低验收标准。

### 4.5 MVP 最小可跑通配置（汇总）

```jsonc
// 请求 POST /api/v4/extract/task
{
  "url": "https://example.com/test.pdf",   // 唯一必填
  "model_version": "vlm",                  // 建议显式指定
  "enable_table": true,                    // 数值抽取场景必须为 true（默认已是true）
  "language": "ch"
}
```

```
Header: Authorization: Bearer {token}      // 唯一必需的外部配置项
```

除 Token 外，MVP 阶段**不需要**其他外部配置文件（不涉及模型权重下载、不涉及 `mineru.json`、不涉及 GPU/CPU 选型——这些仅在本地部署方案下才需要）。

### 4.6 常见错误码自查表（MVP 排障用）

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

## 5. 三项规范速查表

| 维度 | 结论 |
|---|---|
| 输入 | PDF/Doc/Docx/Ppt/Pptx/Xls/Xlsx/图片/HTML，≤200MB，≤200页，每日1000页高优额度 |
| 输出 | `full_zip_url` 解压得到 `full.md`、`*_content_list.json`（v1/v2）、`*_middle.json`、`*_model.json`、`*_layout.pdf`、`*_span.pdf`（+按需的 `extra_formats`） |
| 布局信息 | `page_idx`+`bbox`（结合 `page_size` 归一化）+`text_level`+`type`/`label`，表格走 `table_body`(HTML)，图/公式有裁剪图 `img_path` |
| MVP 必传 | Header `Authorization: Bearer {token}`；单文件接口仅 `url` 必填；批量接口 `files[].name` 必填 |

---

*本文档由对 MinerU 官方 API 文档（`mineru.net/apiManage/docs`）与开源输出文件参考（`opendatalab.github.io/MinerU/reference/output_files/`）的逐项核验整理而成。`bbox` 坐标系统的归一化范围在不同文档版本表述间存在不一致，已在第 3 节明确标注，实际接入时建议以线上真实返回数据做单测校验为准。*
