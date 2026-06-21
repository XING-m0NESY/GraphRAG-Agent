# 多模态 RAG 问答系统 — 后端服务架构与 API 接口规范（v1.0）

> **定位**：本文档是工程化后端服务的完整设计蓝图，覆盖「文件上传 → 文档解析 → 知识图谱构建 → Agentic-RAG 问答」全链路的系统架构、模块划分、数据流向，以及每个对外 HTTP 接口的请求/响应格式规范。
>
> **依据**：
> - `mineru_mvp/` — MinerU 云端解析 MVP（`mineru_client.py` + `run_pipeline.py`）
> - `docs/langextract-spec-v1.0.md` — LangExtract 知识图谱解析数据格式规范
> - `docs/agentic-rag-specification-v1.0.md` — Agentic-RAG 问答返回数据格式
> - `docs/bridge-pipeline-specification-v1.0.md` — BridgePipeline 索引阶段规范

---

## 1. 系统总体架构

### 1.1 分层架构图

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          客户端层（Client）                               │
│              Web App / Mobile App / SDK / CLI / Jupyter                  │
└────────────────────────────────┬────────────────────────────────────────┘
                                 │  HTTPS / WebSocket (SSE)
┌────────────────────────────────▼────────────────────────────────────────┐
│                         API 网关层（Gateway）                             │
│   认证鉴权（API Key / JWT）  •  限流（Rate Limit）  •  路由  •  日志      │
│   Framework: FastAPI  •  Uvicorn / Gunicorn  •  Port: 8000               │
└──────┬──────────────┬───────────────────────┬───────────────────────────┘
       │              │                       │
┌──────▼──────┐ ┌─────▼──────────┐ ┌─────────▼──────────────────────────┐
│  文档管理域  │ │  索引流水线域   │ │          问答域                     │
│  Document   │ │  Indexing      │ │          Q&A                        │
│  Service    │ │  Pipeline      │ │          Service                    │
│             │ │  Service       │ │                                     │
│ • 文件上传  │ │                │ │  • Agentic-RAG                     │
│ • 格式验证  │ │ ① MinerU解析  │ │  • LangGraph ReAct Agent           │
│ • 元数据存储│ │ ② LangExtract │ │  • DeepSeek LLM                    │
│ • 文件下发  │ │ ③ KG构建      │ │  • 5个KG工具                       │
│             │ │ ④ 落盘存储    │ │  • SSE流式输出                     │
└──────┬──────┘ └─────┬──────────┘ └─────────┬──────────────────────────┘
       │              │                       │
┌──────▼──────────────▼───────────────────────▼──────────────────────────┐
│                        数据存储层（Storage）                              │
│                                                                         │
│  ┌──────────────┐  ┌──────────────────┐  ┌──────────────────────────┐  │
│  │  文件存储     │  │   任务状态存储    │  │     KG 产物存储          │  │
│  │  (Local FS / │  │   (SQLite /      │  │  output/<kg_id>/         │  │
│  │   S3-compat) │  │    Redis)        │  │  {nodes.json, edges.json  │  │
│  │              │  │                  │  │   graph.graphml,          │  │
│  │  uploads/    │  │  job_id → state  │  │   documents.jsonl,        │  │
│  │  {file_id}/  │  │  progress, log   │  │   extraction_results.jsonl│  │
│  └──────────────┘  └──────────────────┘  └──────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────┘
       │              │
┌──────▼──────┐ ┌─────▼───────────────────────────────────────────────────┐
│  外部服务    │ │                      后台任务队列                        │
│             │ │   异步 Worker（celery / asyncio BackgroundTask）          │
│ MinerU      │ │   一个 IndexingJob 对应完整 ①→④ 流水线                  │
│ Cloud API   │ │   任务状态：pending → parsing → extracting →            │
│             │ │             building → done / failed                     │
│ DeepSeek    │ │                                                          │
│ API         │ └──────────────────────────────────────────────────────────┘
└─────────────┘
```

### 1.2 数据流向（索引阶段）

```
用户上传文件
    │
    ▼  POST /api/v1/documents/upload
    │  → 验证文件格式（见第2节格式矩阵）
    │  → 保存至 uploads/{file_id}/original.{ext}
    │  → 返回 {file_id, upload_url} 给客户端
    │
    ▼  POST /api/v1/index/jobs  （客户端触发，或上传后自动触发）
    │  → 创建 IndexingJob，job_id = uuid4
    │  → 任务入队（异步 Worker 执行以下步骤）
    │
    ▼  [Worker] 步骤①：MinerU 解析
    │  → mineru_client.apply_upload_url() → upload_file()
    │  → mineru_client.poll_batch_result()  [轮询，更新 progress]
    │  → mineru_client.download_zip()
    │  → 解压 → 解析 *_content_list.json
    │  → 存储至 output/{kg_id}/raw/
    │
    ▼  [Worker] 步骤②：LangExtract 实体抽取
    │  → mineru_adapter.load_content_list()
    │  → mineru_adapter.build_documents()  → list[lx.data.Document]
    │  → lx.extract(documents, config=DeepSeekConfig, tokenizer=UnicodeTokenizer)
    │  → list[lx.data.AnnotatedDocument]
    │  → 存储 output/{kg_id}/extraction_results.jsonl
    │
    ▼  [Worker] 步骤③④：KG 构建 & 落盘
    │  → kg_builder.build_graph()
    │  → NetworkXBackend.save()
    │  → 存储至 output/{kg_id}/
    │    {nodes.json, edges.json, graph.graphml, documents.jsonl}
    │
    ▼  job.state = "done"，kg_id 可用于 Q&A 查询
```

### 1.3 数据流向（问答阶段）

```
用户发起问答
    │
    ▼  POST /api/v1/qa/sessions/{session_id}/ask
    │  Body: {question, kg_id, stream=true/false}
    │
    ▼  QAService.ask()
    │  → _ensure_loaded(kg_id)       （惰性加载图谱数据）
    │  → build_agent(kg_id)          （构建/复用 ReAct Agent）
    │  → agent.invoke / astream_events
    │
    ▼  SSE 流（stream=true）或 JSON 响应（stream=false）
       → 逐步返回 Agent 思考过程（tool_calls + observations）
       → 最终返回含溯源证据的中文 Markdown 答案
```

---

## 2. 支持的文件格式矩阵

| 格式 | MIME Type | 解析路径 | 备注 |
|---|---|---|---|
| PDF | `application/pdf` | MinerU Cloud API | **主要格式**，支持文字/图表/公式/表格 |
| Word (.docx) | `application/vnd.openxmlformats-officedocument.wordprocessingml.document` | MinerU Cloud API | MinerU 支持，需 `extra_formats` 确认 |
| PowerPoint (.pptx) | `application/vnd.openxmlformats-officedocument.presentationml.presentation` | MinerU Cloud API | MinerU 支持 |
| 纯文本 (.txt) | `text/plain` | 直接读取，跳过 MinerU 解析 | 无需布局识别，直接进 LangExtract |
| Markdown (.md) | `text/markdown` | 直接读取，跳过 MinerU 解析 | 同上 |
| 图片 (.png/.jpg/.jpeg) | `image/png`, `image/jpeg` | MinerU Cloud API（OCR 模式） | 需设 `is_ocr=true` |

**上传限制**：
- 单文件最大：`100 MB`（可通过环境变量 `MAX_UPLOAD_SIZE_MB` 调整）
- 批量上传最多：`10 个文件/请求`
- 支持的扩展名白名单：`.pdf`, `.docx`, `.pptx`, `.txt`, `.md`, `.png`, `.jpg`, `.jpeg`

---

## 3. 目录结构（后端服务代码布局）

```
C:\GraphRAG-Agent\
├── backend/                          ← 新增：工程化后端服务
│   ├── app/
│   │   ├── main.py                   ← FastAPI 入口，注册路由
│   │   ├── config.py                 ← 全局配置（从环境变量读取）
│   │   ├── dependencies.py           ← FastAPI 依赖注入（auth, db）
│   │   ├── routers/
│   │   │   ├── documents.py          ← /api/v1/documents/*
│   │   │   ├── index.py              ← /api/v1/index/*
│   │   │   ├── kg.py                 ← /api/v1/kg/*
│   │   │   └── qa.py                 ← /api/v1/qa/*
│   │   ├── services/
│   │   │   ├── document_service.py   ← 文件上传、格式验证、存储
│   │   │   ├── indexing_service.py   ← IndexingJob 创建与状态管理
│   │   │   ├── mineru_service.py     ← 封装 mineru_client（适配异步）
│   │   │   ├── kg_service.py         ← KG 加载、节点/边查询
│   │   │   └── qa_service.py         ← Agent 构建与问答逻辑
│   │   ├── workers/
│   │   │   └── indexing_worker.py    ← 异步 Worker：执行完整索引流水线
│   │   ├── models/
│   │   │   ├── document.py           ← Pydantic 模型：Document, FileInfo
│   │   │   ├── job.py                ← Pydantic 模型：IndexingJob
│   │   │   ├── kg.py                 ← Pydantic 模型：KGSummary, Node, Edge
│   │   │   └── qa.py                 ← Pydantic 模型：QARequest, QAResponse
│   │   └── db/
│   │       └── store.py              ← 简单 SQLite / in-memory 状态存储
│   ├── requirements.txt
│   ├── .env.example
│   └── Dockerfile
├── mineru_mvp/                       ← 已有（保持不变）
├── kg_pipeline/                      ← 已有（保持不变）
├── langextract/                      ← 已有（保持不变）
└── docs/                             ← 已有（本文档在此）
```

---

## 4. API 接口规范

### 4.0 公共约定

**Base URL**：`/api/v1`

**鉴权**：所有接口需携带 HTTP Header：
```
Authorization: Bearer <API_KEY>
```

**统一响应信封**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": { ... },
  "trace_id": "uuid4-string"
}
```

| `code` | 含义 |
|---|---|
| `0` | 成功 |
| `400` | 请求参数错误（Bad Request） |
| `401` | 未鉴权（Unauthorized） |
| `403` | 权限不足（Forbidden） |
| `404` | 资源不存在（Not Found） |
| `409` | 冲突（如重复任务） |
| `422` | 格式校验失败（Unprocessable Entity） |
| `429` | 请求过于频繁（Rate Limited） |
| `500` | 服务器内部错误 |
| `503` | 外部依赖不可用（MinerU/DeepSeek 服务异常） |

**分页**（适用于列表接口）：
```
GET /api/v1/documents?page=1&page_size=20
```
响应的 `data` 字段：
```json
{
  "items": [...],
  "total": 100,
  "page": 1,
  "page_size": 20
}
```

---

### 4.1 文档管理接口（`/api/v1/documents`）

#### 4.1.1 上传单个文件

```
POST /api/v1/documents/upload
Content-Type: multipart/form-data
```

**Request（multipart fields）**：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `file` | `file` | 是 | 二进制文件内容 |
| `display_name` | `string` | 否 | 可读名称，缺省用原始文件名 |
| `tags` | `string` (JSON 数组) | 否 | 标签，如 `["财务报告", "2025"]` |
| `auto_index` | `boolean` | 否 | 上传后是否自动触发索引，默认 `false` |
| `language` | `string` | 否 | 文档语言提示，传给 MinerU，默认 `"ch"` |
| `is_ocr` | `boolean` | 否 | 是否强制 OCR，图片格式时建议 `true`，默认 `false` |

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "file_id": "f_a1b2c3d4",
    "display_name": "年度报告2025.pdf",
    "original_filename": "年度报告2025.pdf",
    "file_size_bytes": 2048576,
    "mime_type": "application/pdf",
    "extension": ".pdf",
    "tags": ["财务报告", "2025"],
    "upload_status": "ready",
    "created_at": "2026-06-17T10:00:00Z",
    "index_job_id": "job_xyz123"
  },
  "trace_id": "..."
}
```

> `index_job_id` 仅当 `auto_index=true` 时非 `null`。

**错误响应 422**（文件格式不支持）：
```json
{
  "code": 422,
  "msg": "不支持的文件格式：.xlsx。支持的格式：pdf, docx, pptx, txt, md, png, jpg, jpeg",
  "data": null,
  "trace_id": "..."
}
```

---

#### 4.1.2 批量上传文件

```
POST /api/v1/documents/upload/batch
Content-Type: multipart/form-data
```

**Request**：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `files` | `file[]` | 是 | 多个文件，最多 10 个 |
| `auto_index` | `boolean` | 否 | 上传后是否自动触发索引，默认 `false` |
| `language` | `string` | 否 | 适用于所有文件，默认 `"ch"` |

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "uploaded": [
      {
        "file_id": "f_a1b2c3d4",
        "original_filename": "doc1.pdf",
        "upload_status": "ready",
        "index_job_id": null
      },
      {
        "file_id": "f_e5f6g7h8",
        "original_filename": "doc2.txt",
        "upload_status": "ready",
        "index_job_id": null
      }
    ],
    "failed": [
      {
        "original_filename": "spreadsheet.xlsx",
        "error": "不支持的文件格式：.xlsx"
      }
    ],
    "total_uploaded": 2,
    "total_failed": 1
  },
  "trace_id": "..."
}
```

---

#### 4.1.3 获取文件详情

```
GET /api/v1/documents/{file_id}
```

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "file_id": "f_a1b2c3d4",
    "display_name": "年度报告2025.pdf",
    "original_filename": "年度报告2025.pdf",
    "file_size_bytes": 2048576,
    "mime_type": "application/pdf",
    "extension": ".pdf",
    "tags": ["财务报告", "2025"],
    "upload_status": "ready",
    "created_at": "2026-06-17T10:00:00Z",
    "updated_at": "2026-06-17T10:05:00Z",
    "index_jobs": [
      {
        "job_id": "job_xyz123",
        "state": "done",
        "kg_id": "kg_20260617_100500",
        "created_at": "2026-06-17T10:00:05Z",
        "completed_at": "2026-06-17T10:04:50Z"
      }
    ]
  },
  "trace_id": "..."
}
```

---

#### 4.1.4 列出所有文件

```
GET /api/v1/documents?page=1&page_size=20&tag=财务报告&extension=pdf
```

**Query Parameters**：

| 参数 | 类型 | 说明 |
|---|---|---|
| `page` | `int` | 页码，从 1 开始，默认 1 |
| `page_size` | `int` | 每页条数，默认 20，最大 100 |
| `tag` | `string` | 按标签过滤（精确匹配） |
| `extension` | `string` | 按扩展名过滤（不含点，如 `pdf`） |
| `upload_status` | `string` | 按状态过滤：`ready` / `error` |

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "items": [ { "file_id": "...", "display_name": "...", ... } ],
    "total": 42,
    "page": 1,
    "page_size": 20
  },
  "trace_id": "..."
}
```

---

#### 4.1.5 删除文件

```
DELETE /api/v1/documents/{file_id}
```

**行为**：删除文件及其关联的上传存储（不删除已完成的 KG 产物，KG 通过独立的 `/api/v1/kg/{kg_id}` 管理）。若存在 `state=running` 的关联 IndexingJob，拒绝删除（返回 409）。

**Response 200**：
```json
{
  "code": 0,
  "msg": "文件已删除",
  "data": { "file_id": "f_a1b2c3d4", "deleted": true },
  "trace_id": "..."
}
```

---

### 4.2 索引流水线接口（`/api/v1/index`）

#### 4.2.1 创建索引任务

```
POST /api/v1/index/jobs
Content-Type: application/json
```

**Request Body**：
```json
{
  "file_id": "f_a1b2c3d4",
  "options": {
    "model_version": "vlm",
    "language": "ch",
    "enable_table": true,
    "enable_formula": true,
    "is_ocr": false,
    "page_ranges": null,
    "extraction_passes": 1,
    "kg_name": "年度报告KG"
  }
}
```

**Request Body 字段说明**：

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|---|---|---|---|---|
| `file_id` | `string` | 是 | — | 已上传文件的 ID |
| `options.model_version` | `string` | 否 | `"vlm"` | MinerU 解析后端，`vlm` / `pipeline` |
| `options.language` | `string` | 否 | `"ch"` | 传给 MinerU 的语言提示 |
| `options.enable_table` | `boolean` | 否 | `true` | MinerU：是否识别表格 |
| `options.enable_formula` | `boolean` | 否 | `true` | MinerU：是否识别公式 |
| `options.is_ocr` | `boolean` | 否 | `false` | MinerU：是否强制 OCR（图片格式必须 `true`） |
| `options.page_ranges` | `string\|null` | 否 | `null` | MinerU：页码范围，如 `"1-5"`，null 表示全文 |
| `options.extraction_passes` | `int` | 否 | `1` | LangExtract：抽取轮数，多轮可提高召回率 |
| `options.kg_name` | `string` | 否 | 文件显示名称 | 知识图谱的可读名称 |

**跳过 MinerU 的条件**：当文件扩展名为 `.txt` 或 `.md` 时，`model_version`/`enable_table`/`enable_formula`/`is_ocr`/`page_ranges` 均被忽略，直接读取文本内容进入 LangExtract 抽取。

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "job_id": "job_xyz123",
    "file_id": "f_a1b2c3d4",
    "state": "pending",
    "progress": {
      "current_step": null,
      "steps_completed": 0,
      "steps_total": 4,
      "percent": 0
    },
    "created_at": "2026-06-17T10:00:05Z",
    "kg_id": null,
    "options": { "model_version": "vlm", "language": "ch", ... }
  },
  "trace_id": "..."
}
```

---

#### 4.2.2 查询索引任务状态

```
GET /api/v1/index/jobs/{job_id}
```

**Response 200**（任务进行中）：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "job_id": "job_xyz123",
    "file_id": "f_a1b2c3d4",
    "state": "parsing",
    "progress": {
      "current_step": "mineru_parsing",
      "step_detail": "state=running progress={\"total\": 3, \"parsed\": 1}",
      "steps_completed": 1,
      "steps_total": 4,
      "percent": 25
    },
    "created_at": "2026-06-17T10:00:05Z",
    "started_at": "2026-06-17T10:00:08Z",
    "completed_at": null,
    "kg_id": null,
    "error": null
  },
  "trace_id": "..."
}
```

**`state` 枚举**：

| state | 含义 |
|---|---|
| `pending` | 已入队，等待 Worker |
| `parsing` | 步骤①：MinerU 文档解析中 |
| `extracting` | 步骤②：LangExtract 实体抽取中 |
| `building` | 步骤③：知识图谱构建中 |
| `done` | 全流程完成，`kg_id` 可用 |
| `failed` | 流水线在某步骤失败 |

**步骤④（存储）完成后（`state=done`）的响应**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "job_id": "job_xyz123",
    "file_id": "f_a1b2c3d4",
    "state": "done",
    "progress": {
      "current_step": "done",
      "steps_completed": 4,
      "steps_total": 4,
      "percent": 100
    },
    "created_at": "2026-06-17T10:00:05Z",
    "started_at": "2026-06-17T10:00:08Z",
    "completed_at": "2026-06-17T10:04:50Z",
    "kg_id": "kg_20260617_100500",
    "kg_summary": {
      "node_count": 7,
      "edge_count": 6,
      "entity_types": {"Organization": 3, "Person": 2, "Location": 1, "Amount": 1},
      "relation_types": ["任职于", "位于", "签署协议"],
      "grounded_percent": 100.0
    },
    "error": null
  },
  "trace_id": "..."
}
```

**失败时的响应（`state=failed`）**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "job_id": "job_xyz123",
    "state": "failed",
    "progress": {
      "current_step": "mineru_parsing",
      "steps_completed": 0,
      "steps_total": 4,
      "percent": 0
    },
    "error": {
      "step": "mineru_parsing",
      "message": "MinerU API error: code=10003 msg=file format not supported",
      "occurred_at": "2026-06-17T10:00:30Z"
    },
    "kg_id": null
  },
  "trace_id": "..."
}
```

---

#### 4.2.3 列出索引任务

```
GET /api/v1/index/jobs?state=done&file_id=f_a1b2c3d4&page=1&page_size=20
```

**Query Parameters**：

| 参数 | 类型 | 说明 |
|---|---|---|
| `state` | `string` | 按状态过滤 |
| `file_id` | `string` | 按文件 ID 过滤 |
| `page` / `page_size` | `int` | 分页 |

---

#### 4.2.4 取消/中止索引任务

```
DELETE /api/v1/index/jobs/{job_id}
```

**行为**：仅对 `state=pending` 或 `state=parsing`（MinerU 轮询阶段）有效，已进入 LangExtract / KG 构建阶段的任务无法中止（会继续完成）。

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": { "job_id": "job_xyz123", "cancelled": true, "state": "failed" },
  "trace_id": "..."
}
```

---

### 4.3 知识图谱接口（`/api/v1/kg`）

#### 4.3.1 列出所有知识图谱

```
GET /api/v1/kg?page=1&page_size=20
```

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "items": [
      {
        "kg_id": "kg_20260617_100500",
        "kg_name": "年度报告KG",
        "source_file_id": "f_a1b2c3d4",
        "source_filename": "年度报告2025.pdf",
        "node_count": 7,
        "edge_count": 6,
        "entity_types": {"Organization": 3, "Person": 2},
        "relation_types": ["任职于", "签署协议"],
        "grounded_percent": 100.0,
        "created_at": "2026-06-17T10:04:50Z"
      }
    ],
    "total": 3,
    "page": 1,
    "page_size": 20
  },
  "trace_id": "..."
}
```

---

#### 4.3.2 获取知识图谱概览

```
GET /api/v1/kg/{kg_id}/summary
```

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "kg_id": "kg_20260617_100500",
    "kg_name": "年度报告KG",
    "node_count": 7,
    "edge_count": 6,
    "document_count": 1,
    "entity_type_distribution": {
      "Organization": 3,
      "Person": 2,
      "Location": 1,
      "Amount": 1
    },
    "relation_types": ["任职于", "位于", "合作计划", "投资方", "签署协议"],
    "grounded_percent": 100.0,
    "created_at": "2026-06-17T10:04:50Z"
  },
  "trace_id": "..."
}
```

---

#### 4.3.3 获取所有节点

```
GET /api/v1/kg/{kg_id}/nodes?entity_type=Organization&page=1&page_size=50
```

**Query Parameters**：

| 参数 | 类型 | 说明 |
|---|---|---|
| `entity_type` | `string` | 按实体类型过滤，如 `Organization`, `Person` |
| `page` / `page_size` | `int` | 分页 |

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "items": [
      {
        "node_id": "openai",
        "label": "OpenAI",
        "entity_type": "Organization",
        "occurrence_count": 2,
        "provenance": [
          {
            "document_id": "page_0000",
            "page_idx": 0,
            "bbox": [111, 170, 723, 209],
            "alignment_status": "match_exact",
            "grounded": true,
            "extraction_index": 1,
            "char_interval": {"start_pos": 3, "end_pos": 9}
          }
        ],
        "attributes": { "role": "合作方" }
      }
    ],
    "total": 7,
    "page": 1,
    "page_size": 50
  },
  "trace_id": "..."
}
```

> `provenance` 数组中的字段直接对应 `langextract-spec-v1.0.md §7.2` 的 `Extraction` 字段，以及 `agentic-rag-specification-v1.0.md §6.4` 的溯源字段规范。

---

#### 4.3.4 获取所有边（关系）

```
GET /api/v1/kg/{kg_id}/edges?relation=签署协议&page=1&page_size=50
```

**Query Parameters**：

| 参数 | 类型 | 说明 |
|---|---|---|
| `relation` | `string` | 按关系类型过滤 |
| `source_node_id` | `string` | 按出发节点 ID 过滤 |
| `target_node_id` | `string` | 按目标节点 ID 过滤 |

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "items": [
      {
        "edge_id": "openai__签署协议__anthropic__0",
        "source_node_id": "openai",
        "source_label": "OpenAI",
        "relation": "签署协议",
        "target_node_id": "anthropic",
        "target_label": "Anthropic",
        "provenance": [
          {
            "document_id": "page_0000",
            "page_idx": 0,
            "bbox": [111, 170, 723, 209],
            "alignment_status": "match_exact",
            "grounded": true
          }
        ]
      }
    ],
    "total": 6,
    "page": 1,
    "page_size": 50
  },
  "trace_id": "..."
}
```

---

#### 4.3.5 实体搜索

```
GET /api/v1/kg/{kg_id}/search?q=OpenAI&limit=6
```

**Query Parameters**：

| 参数 | 类型 | 默认值 | 说明 |
|---|---|---|---|
| `q` | `string` | 必填 | 搜索关键词（模糊匹配 label / node_id / entity_type） |
| `limit` | `int` | `6` | 最多返回条数 |

**匹配算法**（与 `agentic-rag-specification-v1.0.md §4.3` 一致）：
- `q.lower()` ∈ `node["label"].lower()` → +3分
- `q.lower()` ∈ `node["node_id"].lower()` → +2分
- `q.lower()` ∈ `node["entity_type"].lower()` → +1分
- 得分 > 0 的节点按分值降序返回

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "query": "OpenAI",
    "matched_count": 1,
    "items": [
      {
        "node_id": "openai",
        "label": "OpenAI",
        "entity_type": "Organization",
        "occurrence_count": 2,
        "match_score": 3
      }
    ]
  },
  "trace_id": "..."
}
```

---

#### 4.3.6 查询实体关系

```
GET /api/v1/kg/{kg_id}/nodes/{node_id}/relations
```

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "node_id": "openai",
    "label": "OpenAI",
    "out_edges": [
      {
        "relation": "签署协议",
        "target_node_id": "anthropic",
        "target_label": "Anthropic",
        "provenance": [
          {
            "document_id": "page_0000",
            "page_idx": 0,
            "bbox": [111, 170, 723, 209],
            "alignment_status": "match_exact",
            "grounded": true
          }
        ]
      }
    ],
    "in_edges": [],
    "out_edge_count": 1,
    "in_edge_count": 0
  },
  "trace_id": "..."
}
```

---

#### 4.3.7 路径查询

```
GET /api/v1/kg/{kg_id}/path?from={node_id_a}&to={node_id_b}
```

**算法**：将有向图转为无向图后调用 NetworkX `shortest_path`（与 `agentic-rag-specification-v1.0.md §4.5` 一致）。

**Response 200（找到路径）**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "from_node_id": "openai",
    "to_node_id": "san_francisco",
    "path_length": 2,
    "hops": [
      {
        "from_node_id": "openai",
        "from_label": "OpenAI",
        "relation": "位于",
        "to_node_id": "san_francisco",
        "to_label": "旧金山"
      }
    ]
  },
  "trace_id": "..."
}
```

**Response 200（无路径）**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "from_node_id": "openai",
    "to_node_id": "some_unrelated_node",
    "path_length": null,
    "hops": [],
    "message": "两节点之间不存在连通路径"
  },
  "trace_id": "..."
}
```

---

#### 4.3.8 原文溯源查询

```
GET /api/v1/kg/{kg_id}/source/{document_id}
```

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "kg_id": "kg_20260617_100500",
    "document_id": "page_0000",
    "page_idx": 0,
    "text": "OpenAI and Anthropic signed a 200 million USD AI safety collaboration agreement..."
  },
  "trace_id": "..."
}
```

---

#### 4.3.9 删除知识图谱

```
DELETE /api/v1/kg/{kg_id}
```

**行为**：删除 `output/{kg_id}/` 目录及其所有产物，同时清除关联的状态记录。若该 KG 正被某个 Q&A Session 活跃使用（Session 未关闭），返回 409。

---

### 4.4 问答接口（`/api/v1/qa`）

#### 4.4.1 创建问答会话

```
POST /api/v1/qa/sessions
Content-Type: application/json
```

**Request Body**：
```json
{
  "kg_id": "kg_20260617_100500",
  "session_name": "关于OpenAI的问询",
  "system_prompt_override": null
}
```

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `kg_id` | `string` | 是 | 使用哪个知识图谱 |
| `session_name` | `string` | 否 | 会话可读名称 |
| `system_prompt_override` | `string\|null` | 否 | 覆盖默认系统提示（`null` = 使用规范默认值），**不得含 emoji**（见 `agentic-rag-specification-v1.0.md §3.3`） |

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "session_id": "sess_abc123",
    "kg_id": "kg_20260617_100500",
    "session_name": "关于OpenAI的问询",
    "created_at": "2026-06-17T11:00:00Z",
    "turn_count": 0
  },
  "trace_id": "..."
}
```

---

#### 4.4.2 问答（同步模式）

```
POST /api/v1/qa/sessions/{session_id}/ask
Content-Type: application/json
```

**Request Body**：
```json
{
  "question": "OpenAI 和 Anthropic 之间有什么具体关系？",
  "stream": false
}
```

| 字段 | 类型 | 必填 | 默认值 | 说明 |
|---|---|---|---|---|
| `question` | `string` | 是 | — | 用户问题，支持中英文 |
| `stream` | `boolean` | 否 | `false` | `false` = 同步等待完整答案；`true` = SSE 流式输出 |

**Response 200（同步，`stream=false`）**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "session_id": "sess_abc123",
    "turn_id": "turn_001",
    "question": "OpenAI 和 Anthropic 之间有什么具体关系？",
    "answer": "根据知识图谱的数据，OpenAI（node_id: openai）与 Anthropic（node_id: anthropic）之间存在以下具体关系：\n\n**签署协议**\n- 关系内容：双方签署了一项总额为 2 亿美元的人工智能安全合作协议\n- 证据溯源：\n  - document_id: page_0000\n  - page_idx: 0\n  - bbox: [111, 170, 723, 209]\n  - alignment_status: match_exact（精确匹配，可信度最高）",
    "evidence": [
      {
        "document_id": "page_0000",
        "page_idx": 0,
        "bbox": [111, 170, 723, 209],
        "alignment_status": "match_exact",
        "grounded": true,
        "source_text": "OpenAI and Anthropic signed a 200 million USD AI safety collaboration agreement..."
      }
    ],
    "agent_steps": [
      {
        "step": 1,
        "tool_name": "get_graph_summary",
        "tool_input": "",
        "tool_output_preview": "知识图谱概览\n  节点总数 : 7\n  边  总数 : 6 ..."
      },
      {
        "step": 2,
        "tool_name": "search_entities",
        "tool_input": "OpenAI",
        "tool_output_preview": "找到 1 个匹配实体：\n  • node_id='openai' ..."
      },
      {
        "step": 3,
        "tool_name": "get_entity_relations",
        "tool_input": "openai",
        "tool_output_preview": "=== 实体 [openai] 的关系（出边 1 / 入边 0）..."
      },
      {
        "step": 4,
        "tool_name": "lookup_source",
        "tool_input": "page_0000",
        "tool_output_preview": "[原文 page_0000]\nOpenAI and Anthropic signed..."
      }
    ],
    "model_id": "deepseek-chat",
    "kg_id": "kg_20260617_100500",
    "created_at": "2026-06-17T11:00:05Z",
    "latency_ms": 4230
  },
  "trace_id": "..."
}
```

**`evidence` 数组字段规范**（直接对应 `agentic-rag-specification-v1.0.md §6.4` 溯源字段）：

| 字段 | 类型 | 约束 | 来源 |
|---|---|---|---|
| `document_id` | `string` | 格式 `"page_NNNN"` | `documents.jsonl` 中的 `document_id` |
| `page_idx` | `int` | ≥ 0 | MinerU 原始页码（0-based） |
| `bbox` | `[float, float, float, float]` | `[x0, y0, x1, y1]` | MinerU `content_list.json` 中的 `bbox` |
| `alignment_status` | `string` | `"match_exact"` / `"match_fuzzy"` | LangExtract `alignment_status` |
| `grounded` | `boolean` | `true` 表示 `char_interval` 非 null | LangExtract grounding 结果 |
| `source_text` | `string` | 该 `document_id` 对应的完整页面文本 | `documents.jsonl` 的 `text` 字段 |

---

#### 4.4.3 问答（SSE 流式模式）

```
POST /api/v1/qa/sessions/{session_id}/ask
Content-Type: application/json
Accept: text/event-stream
```

**Request Body**：
```json
{
  "question": "OpenAI 的 CEO 是谁？",
  "stream": true
}
```

**SSE 响应**（`Content-Type: text/event-stream`）：

每个 SSE 事件格式：
```
event: <event_type>
data: <JSON string>

```

**事件类型序列**：

```
event: session_start
data: {"session_id": "sess_abc123", "turn_id": "turn_002", "kg_id": "kg_20260617_100500"}

event: agent_thinking
data: {"step": 1, "tool_name": "get_graph_summary", "tool_input": "", "status": "calling"}

event: agent_observation
data: {"step": 1, "tool_name": "get_graph_summary", "tool_output": "知识图谱概览\n  节点总数 : 7..."}

event: agent_thinking
data: {"step": 2, "tool_name": "search_entities", "tool_input": "CEO", "status": "calling"}

event: agent_observation
data: {"step": 2, "tool_name": "search_entities", "tool_output": "找到 2 个匹配实体..."}

event: answer_token
data: {"token": "根据"}

event: answer_token
data: {"token": "知识图谱"}

event: answer_token
data: {"token": "的数据，"}

... (逐 token 流式输出)

event: answer_done
data: {
  "turn_id": "turn_002",
  "full_answer": "根据知识图谱的数据，...",
  "evidence": [
    {
      "document_id": "page_0000",
      "page_idx": 0,
      "bbox": [111, 170, 723, 209],
      "alignment_status": "match_exact",
      "grounded": true,
      "source_text": "..."
    }
  ],
  "agent_steps_count": 4,
  "latency_ms": 3800
}

event: done
data: {}
```

**流式错误处理**：
```
event: error
data: {"code": 503, "message": "DeepSeek API 连接超时，请稍后重试"}
```

---

#### 4.4.4 获取会话历史

```
GET /api/v1/qa/sessions/{session_id}/turns?page=1&page_size=20
```

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "session_id": "sess_abc123",
    "kg_id": "kg_20260617_100500",
    "items": [
      {
        "turn_id": "turn_001",
        "question": "OpenAI 和 Anthropic 之间有什么关系？",
        "answer": "根据知识图谱...",
        "evidence_count": 1,
        "agent_steps_count": 4,
        "created_at": "2026-06-17T11:00:05Z",
        "latency_ms": 4230
      }
    ],
    "total": 1,
    "page": 1,
    "page_size": 20
  },
  "trace_id": "..."
}
```

---

#### 4.4.5 获取单轮问答详情

```
GET /api/v1/qa/sessions/{session_id}/turns/{turn_id}
```

**Response 200**：返回与 4.4.2 同步响应 `data` 字段相同的完整结构（含 `agent_steps` 数组）。

---

#### 4.4.6 列出所有会话

```
GET /api/v1/qa/sessions?kg_id=kg_20260617_100500&page=1&page_size=20
```

---

#### 4.4.7 删除会话

```
DELETE /api/v1/qa/sessions/{session_id}
```

---

### 4.5 系统接口（`/api/v1/system`）

#### 4.5.1 健康检查

```
GET /api/v1/system/health
```

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "status": "healthy",
    "version": "1.0.0",
    "uptime_seconds": 3600,
    "dependencies": {
      "mineru_api": "reachable",
      "deepseek_api": "reachable",
      "storage": "ok"
    }
  },
  "trace_id": "..."
}
```

#### 4.5.2 支持格式查询

```
GET /api/v1/system/supported-formats
```

**Response 200**：
```json
{
  "code": 0,
  "msg": "ok",
  "data": {
    "formats": [
      { "extension": ".pdf", "mime_type": "application/pdf", "parse_via": "mineru", "max_size_mb": 100 },
      { "extension": ".docx", "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "parse_via": "mineru", "max_size_mb": 100 },
      { "extension": ".txt", "mime_type": "text/plain", "parse_via": "direct", "max_size_mb": 10 },
      { "extension": ".md",  "mime_type": "text/markdown", "parse_via": "direct", "max_size_mb": 10 },
      { "extension": ".png", "mime_type": "image/png", "parse_via": "mineru_ocr", "max_size_mb": 20 }
    ]
  },
  "trace_id": "..."
}
```

---

## 5. Pydantic 数据模型规范

### 5.1 核心模型概览

```python
# models/document.py
class FileInfo(BaseModel):
    file_id: str                     # "f_" + 8位hex
    display_name: str
    original_filename: str
    file_size_bytes: int
    mime_type: str
    extension: str
    tags: list[str]
    upload_status: Literal["ready", "error"]
    created_at: datetime
    updated_at: datetime

# models/job.py
class IndexingProgress(BaseModel):
    current_step: str | None
    step_detail: str | None
    steps_completed: int             # 0~4
    steps_total: int = 4
    percent: float                   # 0.0~100.0

class IndexingJob(BaseModel):
    job_id: str                      # "job_" + 8位hex
    file_id: str
    state: Literal["pending", "parsing", "extracting", "building", "done", "failed"]
    progress: IndexingProgress
    options: IndexingOptions
    kg_id: str | None = None
    kg_summary: KGSummary | None = None
    error: JobError | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None

# models/kg.py
class ProvenanceItem(BaseModel):
    document_id: str                 # "page_NNNN"
    page_idx: int
    bbox: list[float]                # [x0, y0, x1, y1]
    alignment_status: Literal["match_exact", "match_fuzzy", "match_greater", "match_lesser"] | None
    grounded: bool
    extraction_index: int | None = None
    char_interval: dict | None = None

class KGNode(BaseModel):
    node_id: str
    label: str
    entity_type: str
    occurrence_count: int
    provenance: list[ProvenanceItem]
    attributes: dict[str, str]

class KGEdge(BaseModel):
    edge_id: str
    source_node_id: str
    source_label: str
    relation: str
    target_node_id: str
    target_label: str
    provenance: list[ProvenanceItem]

# models/qa.py
class AgentStep(BaseModel):
    step: int
    tool_name: str
    tool_input: str
    tool_output_preview: str         # 截断至前 300 字符用于展示

class EvidenceItem(BaseModel):
    document_id: str
    page_idx: int
    bbox: list[float]
    alignment_status: str | None
    grounded: bool
    source_text: str

class QATurnResponse(BaseModel):
    session_id: str
    turn_id: str
    question: str
    answer: str                      # 含 Markdown 格式的中文答案
    evidence: list[EvidenceItem]
    agent_steps: list[AgentStep]
    model_id: str
    kg_id: str
    created_at: datetime
    latency_ms: int
```

---

## 6. 配置项（环境变量）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `API_KEY` | 必填 | 后端服务鉴权 Key |
| `MINERU_API_TOKEN` | 必填 | MinerU Cloud API Token |
| `MINERU_API_BASE` | `https://mineru.net` | MinerU API Base URL |
| `DEEPSEEK_API_KEY` | 必填 | DeepSeek API Key |
| `DEEPSEEK_BASE_URL` | `https://api.deepseek.com/v1` | DeepSeek Base URL（末尾须含 `/v1`，见 `agentic-rag-specification-v1.0.md §3.1`） |
| `DEEPSEEK_MODEL_ID` | `deepseek-chat` | DeepSeek 模型 ID |
| `UPLOAD_DIR` | `./uploads` | 文件上传存储根目录 |
| `OUTPUT_DIR` | `./output` | KG 产物存储根目录（对应各组件 `output/<时间戳>/`） |
| `MAX_UPLOAD_SIZE_MB` | `100` | 单文件上传大小上限 |
| `MAX_BATCH_UPLOAD` | `10` | 批量上传最大文件数 |
| `WORKER_CONCURRENCY` | `3` | 并发索引任务数 |
| `KG_CACHE_TTL_SECONDS` | `3600` | KG 数据内存缓存 TTL |
| `LLM_TEMPERATURE` | `0` | DeepSeek 推理温度（知识图谱问答须为 0） |
| `LLM_MAX_RETRIES` | `2` | DeepSeek API 失败重试次数 |

---

## 7. 错误处理规范

### 7.1 外部依赖降级策略

| 依赖 | 失败场景 | 处理方式 | HTTP 状态 |
|---|---|---|---|
| MinerU Cloud API | API 返回非 0 code | IndexingJob → `failed`，`error.step="mineru_parsing"`，含 MinerU `code`/`msg` | 200（任务状态）|
| MinerU Cloud API | 轮询超时（>600s） | 同上 | 200 |
| DeepSeek API | 连接超时 | `max_retries=2` 自动重试；仍失败则问答接口返回 503 | 503 |
| DeepSeek API | 5xx 服务错误 | 同上 | 503 |
| KG 文件缺失 | `FileNotFoundError` | 返回 404，含"请先运行索引任务"提示 | 404 |

### 7.2 输入验证错误示例

```json
{
  "code": 422,
  "msg": "请求参数校验失败",
  "data": {
    "errors": [
      {
        "field": "options.page_ranges",
        "message": "格式无效：应为 'N-M' 或 'N,M,P'，如 '1-5' 或 '1,3,5'"
      }
    ]
  },
  "trace_id": "..."
}
```

---

## 8. 关键设计决策说明

### 8.1 异步索引任务（非阻塞上传）

文件上传与索引解耦：`POST /documents/upload` 立即返回，`POST /index/jobs` 入队后通过 Worker 异步执行完整 ①→④ 流水线。客户端通过 `GET /index/jobs/{job_id}` 轮询进度，或由 Worker 完成后通过 WebSocket 推送。

**理由**：MinerU 解析（含上传+轮询）耗时通常 30s~3min，LangExtract 抽取可达数十秒，不适合同步 HTTP 响应窗口。

### 8.2 KG 数据内存缓存

`qa_service.py` 对已加载的 KG 数据（`_NODES`/`_EDGES`/`_G`/`_DOCS`）维护一个 `{kg_id → KGDataCache}` 字典（TTL=1h），首次访问时读盘，后续直接复用。多个 Session 共享同一个 `kg_id` 的缓存实例。

**理由**：沿用 `agentic-rag-specification-v1.0.md §2.2` 验证过的惰性加载机制，避免 Agent 每轮 ReAct 循环重复读盘。

### 8.3 文本格式跳过 MinerU

`.txt` 和 `.md` 文件直接读取内容，跳过 MinerU 解析步骤（`steps_total=3`），`step_detail` 不会出现 `mineru_parsing` 阶段。

**理由**：`langextract-spec-v1.0.md §1.2` 明确指出 LangExtract 支持纯文本字符串直接输入，无需 MinerU 的版面识别。

### 8.4 `system_prompt_override` 禁 emoji

`agentic-rag-specification-v1.0.md §3.3` 明确：系统提示含 emoji 字符会在 DeepSeek 返回时触发连锁影响，API 层对该字段做 emoji 检测（Unicode 范围 U+1F000 以上的字符），发现时返回 422 并提示。

### 8.5 SSE 流式输出的 `answer_token` 与 `agent_thinking` 事件分离

Agent 的工具调用中间过程（`agent_thinking` / `agent_observation`）和最终答案的 token 流（`answer_token`）使用不同 SSE `event` 类型，允许前端对二者做差异化渲染（工具调用显示为折叠面板，答案流式渲染为文本）。

---

## 9. 接口索引速查表

| 功能 | Method | Path |
|---|---|---|
| 上传单文件 | POST | `/api/v1/documents/upload` |
| 批量上传文件 | POST | `/api/v1/documents/upload/batch` |
| 获取文件详情 | GET | `/api/v1/documents/{file_id}` |
| 列出所有文件 | GET | `/api/v1/documents` |
| 删除文件 | DELETE | `/api/v1/documents/{file_id}` |
| 创建索引任务 | POST | `/api/v1/index/jobs` |
| 查询任务状态 | GET | `/api/v1/index/jobs/{job_id}` |
| 列出索引任务 | GET | `/api/v1/index/jobs` |
| 取消索引任务 | DELETE | `/api/v1/index/jobs/{job_id}` |
| 列出所有KG | GET | `/api/v1/kg` |
| KG概览 | GET | `/api/v1/kg/{kg_id}/summary` |
| KG节点列表 | GET | `/api/v1/kg/{kg_id}/nodes` |
| KG边列表 | GET | `/api/v1/kg/{kg_id}/edges` |
| 实体搜索 | GET | `/api/v1/kg/{kg_id}/search` |
| 实体关系查询 | GET | `/api/v1/kg/{kg_id}/nodes/{node_id}/relations` |
| 路径查询 | GET | `/api/v1/kg/{kg_id}/path` |
| 原文溯源 | GET | `/api/v1/kg/{kg_id}/source/{document_id}` |
| 删除KG | DELETE | `/api/v1/kg/{kg_id}` |
| 创建问答会话 | POST | `/api/v1/qa/sessions` |
| 发起问答（同步/流式） | POST | `/api/v1/qa/sessions/{session_id}/ask` |
| 获取会话历史 | GET | `/api/v1/qa/sessions/{session_id}/turns` |
| 获取单轮详情 | GET | `/api/v1/qa/sessions/{session_id}/turns/{turn_id}` |
| 列出所有会话 | GET | `/api/v1/qa/sessions` |
| 删除会话 | DELETE | `/api/v1/qa/sessions/{session_id}` |
| 健康检查 | GET | `/api/v1/system/health` |
| 支持格式查询 | GET | `/api/v1/system/supported-formats` |

---

*本文档（v1.0）基于 `mineru_mvp/mineru_client.py`、`docs/langextract-spec-v1.0.md`、`docs/bridge-pipeline-specification-v1.0.md`、`docs/agentic-rag-specification-v1.0.md` 整理，所有数据格式字段与已实测的产物格式严格对齐，不涉及未经验证的设计假设。*
