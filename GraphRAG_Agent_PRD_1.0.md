# GraphRAG Agent — 产品需求文档（PRD v1.0）

> **文档状态**：草稿  
> **版本**：v1.0  
> **日期**：2026-06-19  
> **依据文档**：
> - `docs/backend-service-architecture-v1.0.md`（后端服务架构与 API 接口规范）
> - `docs/bridge-pipeline-specification-v1.0.md`（BridgePipeline 实测规范）
> - `docs/agentic-rag-specification-v1.0.md`（Agentic-RAG 问答规范）
> - `docs/langextract-spec-v1.0.md`（LangExtract 数据格式规范）
> - `docs/mineru-api-spec_v1.0.md`（MinerU API 实测规范）

---

## 目录

1. [项目概述](#1-项目概述)
2. [用户群体与业务痛点](#2-用户群体与业务痛点)
3. [核心目标与核心场景](#3-核心目标与核心场景)
4. [系统整体架构](#4-系统整体架构)
5. [产品流程](#5-产品流程)
6. [页面与模块清单](#6-页面与模块清单)
7. [关键交互逻辑](#7-关键交互逻辑)
8. [UI 布局、配色与组件规范](#8-ui-布局配色与组件规范)
9. [响应式适配方案](#9-响应式适配方案)
10. [API 对接说明](#10-api-对接说明)
11. [非功能性需求](#11-非功能性需求)

---

## 1. 项目概述

**GraphRAG Agent** 是一个面向知识密集型文档的多模态知识图谱构建与智能问答 Web 系统。用户上传 PDF、Word、图片等格式的文档后，系统自动通过 MinerU 解析版面、LangExtract 抽取实体与关系、NetworkX 构建知识图谱，最终通过 LangGraph ReAct Agent（DeepSeek 驱动）对图谱进行自然语言问答，答案含可溯源的原文证据。

**系统技术栈**：
- **后端**：FastAPI（工程化主服务，Port 8000）+ Flask（现有 BridgePipeline Webapp，Port 5000）
- **文档解析**：MinerU Cloud API（PDF/DOCX/PPTX/图片）
- **实体抽取**：LangExtract + DeepSeek（deepseek-chat）
- **图谱存储**：NetworkX → GraphML + nodes.json + edges.json（本地文件系统）
- **智能问答**：LangGraph ReAct Agent + 5 个 KG 工具
- **实时通信**：Server-Sent Events（SSE）

---

## 2. 用户群体与业务痛点

### 2.1 目标用户群体

| 用户类型 | 典型场景 | 核心诉求 |
|----------|----------|----------|
| **企业研究员 / 分析师** | 阅读行业报告、竞品分析文档 | 快速提炼实体关系，节省人工梳理时间 |
| **法律 / 合规人员** | 审阅合同、法规文件 | 精准定位关键条款关联关系，支持原文溯源 |
| **学术研究者** | 处理论文、文献资料 | 跨文档知识图谱构建，发现知识关联 |
| **产品经理 / 数据团队** | 内部知识库管理 | 结构化文档信息，支持多文档批量处理 |
| **开发者 / 技术集成方** | 通过 API 集成 KG 能力 | 标准化 REST API，支持程序化调用 |

### 2.2 业务痛点

1. **信息密度高，人工提炼效率低**：大型 PDF 报告动辄数百页，手动梳理实体关系耗时数小时，且容易遗漏。
2. **文档结构复杂，传统检索失效**：含表格、公式、图片的多模态文档，全文搜索无法理解上下文语义关系。
3. **无溯源能力，答案可信度低**：传统 RAG 问答无法指出答案来自文档哪一页哪个段落，用户无法验证。
4. **知识孤岛，跨文档关联难**：多个文档独立存储，无法发现跨文档的实体关联（如同一人物在多份合同中的角色）。
5. **技术门槛高，非技术人员无法使用**：现有能力散布在 CLI 脚本中，非技术用户无法直接使用，也无法查看历史结果。

---

## 3. 核心目标与核心场景

### 3.1 核心目标

| 目标 | 衡量标准 |
|------|----------|
| **上传即可用**：零门槛文档处理，用户只需上传文件，无需任何配置 | 上传 → 图谱可视化 < 5 分钟（标准 PDF，10 页内） |
| **图谱可探索**：知识图谱支持交互式浏览、搜索和关系追踪 | 节点点击响应 < 200ms |
| **问答有证据**：每条问答答案精确关联到原文页码和 bbox | 答案引用 `alignment_status=match_exact` 比例 ≥ 85% |
| **历史可回溯**：所有历史任务、图谱、问答记录可查可复用 | 历史图谱 1 秒内加载完成 |
| **接口可集成**：完整 REST API + SSE 流式接口，支持第三方接入 | 符合 `backend-service-architecture-v1.0.md` 接口规范 |

### 3.2 核心场景

**场景 A：单文档快速建图**
> 用户上传一份 PDF 年度报告 → 系统自动解析 → 生成知识图谱 → 用户在图谱上点击"特斯拉"节点 → 右侧展示所有关联实体和原文溯源。

**场景 B：智能问答与溯源**
> 用户针对已有图谱提问"特斯拉和松下的合作内容是什么？" → Agent 调用 `search_entities` + `get_entity_relations` + `lookup_source` → 返回含原文引用的 Markdown 答案 → 用户点击"来源：第3页"跳转查看原文。

**场景 C：历史图谱复用**
> 用户希望对上周处理的合同文件重新提问 → 在"历史记录"页选择对应任务 → 直接进入图谱浏览器或开启新问答会话，无需重新上传。

**场景 D：批量文档处理**
> 用户批量上传 10 份合同 → 系统并发索引 → 各自生成图谱 → 用户在"图谱列表"页对比各图谱规模，选择目标图谱进行问答。

---

## 4. 系统整体架构

### 4.1 分层架构

```
┌──────────────────────────────────────────────────────────────┐
│                    前端 Web SPA（浏览器）                      │
│   仪表盘 │ 文档上传 │ 图谱浏览器 │ 智能问答 │ 历史记录        │
│                  原生 HTML / CSS / ES Modules                  │
│          Tailwind CDN · vis-network · EventSource API         │
└───────────────────────┬──────────────────────────────────────┘
                        │ HTTPS / SSE
           ┌────────────┴────────────┐
           │                         │
┌──────────▼──────────┐   ┌──────────▼──────────────────────────┐
│  FastAPI 主服务      │   │  Flask BridgePipeline Webapp         │
│  Port: 8000          │   │  Port: 5000（现有，保留）             │
│  /api/v1/*           │   │  /api/jobs, /api/jobs/:id/events     │
│                      │   │  （过渡期保留，后续逐步迁移）          │
│  文档管理域           │   └──────────────────────────────────────┘
│  索引流水线域          │
│  知识图谱域           │
│  问答域               │
│  系统域               │
└──────────┬──────────┘
           │
  ┌────────┴──────────────────────────────────┐
  │              数据存储层                     │
  │                                           │
  │  文件存储          任务状态存储    KG产物存储 │
  │  uploads/          SQLite/        output/  │
  │  {file_id}/        in-memory      {kg_id}/ │
  └────────┬──────────────────────────────────┘
           │
  ┌────────┴──────────────────────────────────┐
  │           异步 Worker（后台任务）            │
  │  IndexingJob: pending→parsing→             │
  │  extracting→building→done/failed           │
  └────────┬──────────────────────────────────┘
           │
  ┌────────┴──────────────────────────────────┐
  │              外部 API                      │
  │  MinerU Cloud API (mineru.net)             │
  │  DeepSeek API (api.deepseek.com)           │
  └───────────────────────────────────────────┘
```

### 4.2 数据流概览

```
[文件上传]
用户选择文件
  → POST /api/v1/documents/upload
  → 存储至 uploads/{file_id}/original.{ext}
  → 返回 file_id

[索引触发]
  → POST /api/v1/index/jobs（传入 file_id）
  → Worker 异步执行：
      ① MinerU 解析（30s~3min）
      ② LangExtract 实体抽取（数十秒）
      ③ KG 构建（秒级）
      ④ 落盘存储 → output/{kg_id}/
  → job.state: pending→parsing→extracting→building→done

[图谱浏览]
  → GET /api/v1/kg/{kg_id}/nodes + edges
  → 前端 vis-network 渲染

[智能问答]
  → POST /api/v1/qa/sessions（创建会话，绑定 kg_id）
  → POST /api/v1/qa/sessions/{session_id}/ask（stream=true）
  → SSE 流：agent_thinking → agent_observation → answer_token → answer_done
```

---

## 5. 产品流程

### 5.1 主流程：文档上传 → 知识图谱 → 智能问答

```
[入口：仪表盘首页]
         │
         ▼
[Step 1] 用户点击「上传文档」按钮 / 侧边栏「上传」入口
         │  进入上传页面
         ▼
[Step 2] 用户拖拽或选择文件
         │  前端校验：文件格式（pdf/docx/pptx/txt/md/png/jpg）+ 大小（≤100MB）
         │  不合格 → 前端即时提示错误，阻止上传
         ▼
[Step 3] 用户点击「开始处理」
         │  POST /api/v1/documents/upload（含 auto_index=true）
         │  → 后端返回 file_id + job_id
         ▼
[Step 4] 进入实时处理视图（同一页面切换状态）
         │  前端每 3s 轮询 GET /api/v1/index/jobs/{job_id}
         │  根据 state 和 progress.percent 更新进度条 + 阶段指示器
         │
         │  state=parsing  → 「MinerU 文档解析中」第 N/M 页
         │  state=extracting → 「实体抽取中」实时追加抽取表格（SSE）
         │  state=building → 「构建知识图谱」
         │  state=done    → 进入 Step 5
         │  state=failed  → 显示错误信息，提供「重试」按钮
         ▼
[Step 5] 处理完成，显示图谱预览
         │  GET /api/v1/kg/{kg_id}/nodes + edges（最多取前 200 节点渲染）
         │  vis-network 渲染知识图谱
         │  显示：节点数、边数、主要实体类型分布
         │
         ├─ [操作 A] 点击「查看完整图谱」→ 跳转至图谱详情页
         └─ [操作 B] 点击「开始问答」→ 跳转至智能问答页
         ▼
[Step 6A] 图谱详情页（/graphs/{kg_id}）
         │  全屏 vis-network，节点按 entity_type 着色
         │  点击节点 → 右侧面板展示节点详情 + 关联关系 + 溯源信息
         │  搜索框 → GET /api/v1/kg/{kg_id}/search?q=xxx → 高亮匹配节点
         │
         └─ 随时可点击「开始问答」进入 Step 6B
         ▼
[Step 6B] 智能问答页（/chat）
         │  选择或默认绑定当前 kg_id
         │  POST /api/v1/qa/sessions 创建会话
         ▼
[Step 7] 用户输入问题，点击发送
         │  POST /api/v1/qa/sessions/{session_id}/ask（stream=true）
         │  SSE 事件流：
         │    agent_thinking   → 右侧推理面板展示工具调用卡片
         │    agent_observation→ 工具返回结果预览
         │    answer_token     → 左侧对话区流式追加文字
         │    answer_done      → 展示证据溯源气泡，解锁输入框
         ▼
[Step 8] 用户查看答案，点击溯源链接
         │  → 展示原文 Modal（document_id + page_idx + source_text）
         │  → 标注 bbox 位置提示（第 N 页，位置信息）
         ▼
[Step 9] 用户可继续追问（多轮对话）或返回图谱浏览
         └─ 对话历史通过 GET /api/v1/qa/sessions/{session_id}/turns 持久化
```

### 5.2 历史记录复用流程

```
[入口：历史记录页 /history]
         │
         ▼
[Step 1] 列出所有索引任务（GET /api/v1/index/jobs）
         │  表格显示：文件名、状态、节点数、边数、处理时间
         │  支持按状态/文件名/日期筛选
         ▼
[Step 2] 点击某条记录的「探索图谱」
         └─ 跳转至 /graphs/{kg_id}（直接进入图谱详情，无需重新处理）

         点击「智能问答」
         └─ 跳转至 /chat，自动绑定对应 kg_id，创建新会话

         点击「下载」
         └─ 下载菜单：nodes.json / edges.json / graph.graphml
```

### 5.3 批量上传流程

```
[上传页选择多文件（≤10个）]
         │
         ▼
POST /api/v1/documents/upload/batch（auto_index=true）
         │
         ▼
返回：uploaded[] + failed[]（格式不支持的文件）
         │
         ▼
批量任务进度视图：
  每个文件独立一行，各自显示进度状态
  失败的文件行高亮红色，显示错误原因
  全部完成后提示「共处理 N 个文档，点击图谱列表查看」
```

---

## 6. 页面与模块清单

### 6.1 页面清单

| 编号 | 页面名称 | 路由 | 核心功能 |
|------|----------|------|----------|
| P1 | 仪表盘 | `/` | 数据总览、快速操作入口、系统状态 |
| P2 | 文档上传与处理 | `/upload` | 文件上传、实时处理进度、图谱预览 |
| P3 | 图谱列表 | `/graphs` | 所有已构建图谱的卡片列表 |
| P4 | 图谱详情 | `/graphs/:kgId` | 全屏交互式知识图谱浏览、节点详情、溯源 |
| P5 | 智能问答 | `/chat` | 多轮对话、推理过程展示、证据溯源 |
| P6 | 历史记录 | `/history` | 所有处理任务的列表、状态、下载、跳转 |

### 6.2 全局组件（所有页面共享）

| 组件 | 说明 |
|------|------|
| **顶部导航栏（Topbar）** | Logo、系统状态指示灯、用户区域，高度 56px |
| **侧边栏导航（Sidebar）** | 6 个页面入口 + API 状态指示，宽度 200px（展开）/ 64px（折叠） |
| **Toast 通知** | 全局成功/失败/警告提示，右上角弹出，3s 自动消失 |
| **全局加载遮罩** | 页面切换时的加载状态 |
| **错误边界（Error Boundary）** | API 请求失败时的友好降级展示 |

---

### P1：仪表盘（Dashboard）

**功能说明**：系统入口页，提供全局数据快照和快速操作。

**模块构成**：

```
┌─ 欢迎区（顶部横幅）──────────────────────────────────────┐
│  "GraphRAG Agent"  副标题文案                             │
│  [+ 上传新文档]（主要操作按钮）                            │
└──────────────────────────────────────────────────────────┘

┌─ 统计卡片区（4 列）──────────────────────────────────────┐
│  [已处理文档数] [图谱总节点数] [图谱总边数] [处理成功率]   │
│  数据来源：GET /api/v1/index/jobs（汇总） +               │
│           GET /api/v1/kg（各图谱 node_count/edge_count 求和）│
└──────────────────────────────────────────────────────────┘

┌─ 最近任务（左 60%）──────┐ ┌─ 系统状态（右 40%）────────┐
│  最近 5 条任务卡片        │ │  MinerU API    ● 正常       │
│  文件名、状态标签、时间   │ │  DeepSeek API  ● 正常       │
│  [查看全部历史] 链接      │ │  本地存储      ● 正常       │
└──────────────────────────┘ │  数据来源：               │
                              │  GET /api/v1/system/health │
                              └────────────────────────────┘
```

**数据接口**：
- `GET /api/v1/index/jobs?page_size=5` — 最近任务
- `GET /api/v1/kg?page_size=1` — 获取 total 用于统计
- `GET /api/v1/system/health` — 系统状态

---

### P2：文档上传与处理（Upload）

**功能说明**：核心入口页，涵盖文件上传和完整处理进度展示。

**状态 A：初始上传态**

```
┌─ 上传区（Dropzone）────────────────────────────────────┐
│                                                        │
│      [ 文件图标 ]                                      │
│    拖拽文件到此处，或点击选择文件                        │
│    支持：PDF · DOCX · PPTX · TXT · MD · PNG · JPG      │
│    单文件最大 100MB · 批量最多 10 个文件                 │
│                                                        │
│    [选择文件]（按钮）                                   │
└────────────────────────────────────────────────────────┘

已选文件列表（文件名 + 大小 + 格式校验状态）
高级选项（可折叠）：语言 / 是否 OCR / 是否自动构建图谱

[开始处理]（主要操作按钮，所有文件格式校验通过后激活）
```

**状态 B：处理中（单文件）**

```
┌─ 阶段指示（左 25%）──┐ ┌─ 实时抽取流（中 40%）───────┐ ┌─ 图谱预览（右 35%）──┐
│                      │ │ 类型  文本    属性   状态    │ │                      │
│ [1] 文件上传    ✓   │ │ ──────────────────────────  │ │  （等待完成后渲染）    │
│ [2] 文档解析   ⏳   │ │ entity 特斯拉 type:ORG  ✓  │ │                      │
│     第3页/共10页     │ │ rel  合作关系 head:特斯拉 ✓ │ │  处理完成后显示：      │
│ [3] 实体抽取   ⏺   │ │ entity 松下  type:ORG  ✓   │ │  节点 N · 边 M        │
│ [4] 构建图谱   ⏺   │ │ ...（实时滚动追加）           │ │  [vis-network 小图]   │
│ [5] 完成       ⏺   │ │                              │ │                      │
│                      │ └──────────────────────────── ┘ │                      │
│ 进度条  35%          │                                   └──────────────────────┘
└──────────────────────┘

完成后显示：[查看完整图谱]  [开始智能问答]  [继续上传]
```

**状态 C：处理失败**

```
错误提示横幅（红色）：「文档解析失败：MinerU API error: code=10003 格式不支持」
[重新上传]  [查看错误详情]（展开技术详情）
```

**数据接口**：
- `POST /api/v1/documents/upload`（含 `auto_index=true`）
- `GET /api/v1/index/jobs/{job_id}`（每 3s 轮询）
- `GET /api/v1/kg/{kg_id}/nodes?page_size=50` + `edges?page_size=50`（完成后预览）

---

### P3：图谱列表（Graphs）

**功能说明**：展示所有已成功构建的知识图谱，支持搜索和排序。

```
┌─ 工具栏────────────────────────────────────────────────┐
│  [搜索图谱名称...]    [排序：最新▼]  [实体类型筛选▼]   │
└────────────────────────────────────────────────────────┘

┌─ 图谱卡片（网格，每行 3 列）────────────────────────────┐
│                                                        │
│ ┌──────────────────┐ ┌──────────────────┐ ┌────────┐  │
│ │ 📄 年度报告.pdf   │ │ 📄 合同文件.pdf   │ │  ...   │  │
│ │ 节点 234  边 412  │ │ 节点  89  边 156  │ │        │  │
│ │ grounded 87.3%   │ │ grounded 91.2%   │ │        │  │
│ │ 2026-06-18       │ │ 2026-06-17       │ │        │  │
│ │ [探索] [问答] [↓]│ │ [探索] [问答] [↓]│ │        │  │
│ └──────────────────┘ └──────────────────┘ └────────┘  │
│                                                        │
└────────────────────────────────────────────────────────┘
```

**卡片操作**：
- **探索**：跳转至 `/graphs/{kg_id}`
- **问答**：跳转至 `/chat`，自动绑定该图谱
- **↓（下载）**：下拉菜单，下载 `nodes.json` / `edges.json` / `graph.graphml`

**数据接口**：`GET /api/v1/kg?page=1&page_size=20`

---

### P4：图谱详情（Graph Explorer）

**功能说明**：核心可视化页面，全屏交互式知识图谱浏览。

```
┌─ 工具栏（固定顶部）────────────────────────────────────────────────┐
│ [← 返回]  📄 年度报告.pdf   节点234 · 边412                        │
│ [搜索实体...]   [实体类型: 全部▼]   [显示 provisional▼]   [导出▼] │
└────────────────────────────────────────────────────────────────────┘

┌─ 图谱画布（左 70%，全高度）───────────────────┐ ┌─ 详情面板（右 30%）──────┐
│                                               │ │                          │
│                                               │ │ [默认态：空状态提示]      │
│    vis-network 交互式知识图谱                  │ │ 「点击节点查看详情」       │
│                                               │ │                          │
│    节点：按 entity_type 着色（见配色规范）     │ │ ─────────────────────── │
│    边：显示 relation 文字标签                  │ │ [节点选中态]              │
│    provisional 节点：虚线边框 + 低透明度       │ │                          │
│                                               │ │ 节点 ID: 特斯拉           │
│    交互：                                     │ │ 类型：Organization        │
│    - 单击节点 → 右侧详情面板                  │ │ 出现次数：3               │
│    - 双击节点 → 高亮 1-hop 邻居               │ │ grounded：✓               │
│    - 右键节点 → 上下文菜单                    │ │                          │
│    - 鼠标滚轮 → 缩放                          │ │ 溯源信息：                │
│    - 空白拖拽 → 平移                          │ │ · 第 2 页 bbox[111,170...]│
│    - 边悬停 → Tooltip（关系类型 + 出现次数）  │ │ · 第 5 页 bbox[...]       │
│                                               │ │ [查看原文]（可展开）      │
│  [+] [-] [布局重置] [全屏]                    │ │                          │
│                                               │ │ 关联关系：                │
│                                               │ │ → 合作  松下              │
│                                               │ │ → CEO   埃隆·马斯克       │
│                                               │ │ ← 投资方 SolarCity        │
│                                               │ │                          │
│                                               │ │ [开始问答（基于此图谱）] │
└───────────────────────────────────────────────┘ └──────────────────────────┘
```

**右键上下文菜单**（节点右键）：
- 查看原文溯源（展开 Modal）
- 复制 node_id
- 高亮所有同类型节点
- 查找路径（选择起点后，再点另一节点为终点）

**搜索交互**：
- 输入关键词 → 防抖 300ms → `GET /api/v1/kg/{kg_id}/search?q=xxx`
- 结果节点在画布上高亮闪烁，其余节点透明度降至 20%
- 点击搜索结果项 → 图谱视口自动平移聚焦到该节点

**数据接口**：
- `GET /api/v1/kg/{kg_id}/nodes`（分页，每页 100）
- `GET /api/v1/kg/{kg_id}/edges`（分页，每页 200）
- `GET /api/v1/kg/{kg_id}/search?q=xxx`（搜索）
- `GET /api/v1/kg/{kg_id}/nodes/{node_id}/relations`（节点关系）
- `GET /api/v1/kg/{kg_id}/source/{document_id}`（原文溯源）
- `GET /api/v1/kg/{kg_id}/path?from=a&to=b`（路径查询）

---

### P5：智能问答（Chat）

**功能说明**：基于知识图谱的多轮 Agentic 问答，实时展示推理过程。

```
┌─ 图谱选择栏────────────────────────────────────────────────┐
│  当前图谱：[年度报告.pdf ▼]   节点234 · 边412              │
│  [新建会话]  [历史会话: sess_abc123（3轮）▼]               │
└────────────────────────────────────────────────────────────┘

┌─ 对话区（左 65%）──────────────────────────┐ ┌─ 推理过程（右 35%）────────┐
│                                            │ │                            │
│  🤖 你好！我已加载知识图谱                  │ │  [当前推理步骤]             │
│     节点 234 · 边 412 · grounded 87%       │ │                            │
│                                            │ │  Step 1                    │
│  👤 特斯拉和松下的合作是什么？              │ │  ▶ get_graph_summary       │
│                                            │ │    → 节点7，边6...          │
│  🤖 根据知识图谱，特斯拉与松下...           │ │                            │
│     [流式输出中...]                         │ │  Step 2                    │
│                                            │ │  ▶ search_entities          │
│     证据来源：                              │ │    query: "特斯拉"          │
│     [第3页 · bbox[111,170,723,209]]        │ │    → 找到 1 个匹配实体      │
│     [查看原文]                              │ │                            │
│                                            │ │  Step 3                    │
│                                            │ │  ▶ get_entity_relations     │
│  ─────────────────────────────────        │ │    node_id: "特斯拉"        │
│                                            │ │    → 出边 2 / 入边 1       │
│  ┌─ 输入框 ────────────────────────────┐  │ │                            │
│  │ 请输入问题...              [发送 ↵] │  │ │  Step 4                    │
│  └─────────────────────────────────────┘  │ │  ▶ lookup_source            │
│                                            │ │    page_0003               │
│  快速问题：                                │ │    → "Tesla and Panasonic  │
│  [图谱概览] [主要实体] [关键事件]          │ │       signed a..."         │
└────────────────────────────────────────────┘ └────────────────────────────┘
```

**溯源气泡**（答案中内嵌）：
- 点击证据气泡 → 展开 Modal，显示：
  - 原始页码（page_idx + 1，对用户显示为第 N 页）
  - 原文摘录（source_text）
  - alignment_status 标签（精确匹配 / 模糊匹配）
  - bbox 区域提示

**快速问题**（预置 Prompt）：
- **图谱概览**：「请介绍这份文档中的知识图谱结构，有哪些主要实体？」
- **主要实体**：「文档中出现频次最高的实体有哪些，它们之间有什么关系？」
- **关键事件**：「文档中描述了哪些重要的事件或合作？」

**数据接口**：
- `POST /api/v1/qa/sessions`（创建会话）
- `POST /api/v1/qa/sessions/{session_id}/ask`（stream=true，SSE）
- `GET /api/v1/qa/sessions/{session_id}/turns`（历史会话）
- `GET /api/v1/kg/{kg_id}/source/{document_id}`（原文溯源 Modal）

---

### P6：历史记录（History）

**功能说明**：所有处理任务的完整记录，支持查询、跳转和下载。

```
┌─ 筛选栏────────────────────────────────────────────────────┐
│  [搜索文件名...]  [状态: 全部▼]  [日期范围▼]  [重置筛选]  │
└────────────────────────────────────────────────────────────┘

┌─ 任务表格─────────────────────────────────────────────────┐
│ 文件名         状态   节点  边    grounded  处理时间  操作  │
│ ─────────────────────────────────────────────────────────  │
│ 年度报告.pdf   ✅完成  234  412   87.3%    06-18 14:32  ⋯  │
│ 合同文件.pdf   ✅完成   89  156   91.2%    06-17 09:15  ⋯  │
│ 论文草稿.pdf   ❌失败   —    —     —       06-16 20:01  ⋯  │
│ 报告初稿.txt   ✅完成   45   78   95.0%    06-15 11:45  ⋯  │
└────────────────────────────────────────────────────────────┘

分页：« 上一页  1 / 3  下一页 »
```

**操作菜单（⋯ 展开）**：
- 探索图谱（仅 done 状态）
- 开始问答（仅 done 状态）
- 下载 nodes.json
- 下载 edges.json
- 下载 graph.graphml
- 查看错误详情（仅 failed 状态）
- 删除记录（含确认弹窗，提示「同时删除图谱产物文件」）

**数据接口**：
- `GET /api/v1/index/jobs?state=xxx&page=1&page_size=20`
- `DELETE /api/v1/kg/{kg_id}`（删除图谱）

---

## 7. 关键交互逻辑

### 7.1 文件上传格式校验（前端即时校验）

```
触发时机：文件选择 onChange / 拖拽 drop

校验规则：
  1. 扩展名白名单：pdf, docx, pptx, txt, md, png, jpg, jpeg
  2. 单文件大小：≤ 100MB
  3. 批量数量：≤ 10 个

校验失败处理：
  - 标红该文件行 + 说明原因
  - 不阻止其他合法文件加入列表
  - 「开始处理」按钮在存在非法文件时禁用

图片文件（png/jpg）额外提示：
  - 「检测到图片格式，已自动启用 OCR 模式」
  - 自动设置 is_ocr=true
```

### 7.2 索引进度轮询逻辑

```
上传成功，获得 job_id 后：
  1. 立即发起第一次轮询 GET /api/v1/index/jobs/{job_id}
  2. 轮询间隔：3s
  3. 超时：10 分钟（600s 无响应则显示「处理超时，请检查网络或重试」）

state 映射到 UI：
  pending    → 进度条 5%，「任务排队中...」
  parsing    → 进度条 5~40%，「MinerU 解析中，第 N/M 页」
  extracting → 进度条 40~75%，「LangExtract 抽取中」+ 实时表格
  building   → 进度条 75~95%，「构建知识图谱...」
  done       → 进度条 100%，成功态，停止轮询
  failed     → 停止轮询，展示错误信息

注：extracting 阶段的实时表格通过 SSE（现有 Flask Webapp 的
    GET /api/jobs/{job_id}/events）实现，
    与 FastAPI 轮询同步运行，两路数据分别处理。
```

### 7.3 vis-network 图谱交互状态机

```
图谱节点状态：
  DEFAULT   → 正常显示
  SELECTED  → 边框加粗（+2px），右侧面板更新
  DIMMED    → opacity 0.2（双击高亮邻居时的非相邻节点）
  SEARCHED  → 黄色边框闪烁动画（搜索命中）

双击节点（高亮模式）：
  1. 获取点击节点的 node_id
  2. 标记所有节点为 DIMMED
  3. 获取该节点的 in_edges + out_edges 关联节点 node_id 列表
  4. 将这些节点和自身设为 SELECTED
  5. 再次双击同一节点 → 退出高亮模式，恢复 DEFAULT

路径查询（右键菜单「查找路径」）：
  1. 右键节点 A → 菜单「设为路径起点」
  2. 右键节点 B → 菜单「查找到此的路径」
  3. 调用 GET /api/v1/kg/{kg_id}/path?from=A&to=B
  4. 路径上的边变为橙色高亮
  5. Toast 显示「找到路径，共 N 跳」或「两节点不连通」

节点数量限制：
  - 超过 500 节点时自动切换为「聚合视图」
  - 按 entity_type 分组显示聚合节点（节点大小反映组内数量）
  - 点击聚合节点展开查看该类型所有节点
```

### 7.4 SSE 问答流式渲染

```
POST /api/v1/qa/sessions/{session_id}/ask（stream=true）

前端 EventSource 监听序列：

  event: session_start
  → 在右侧推理面板清空旧内容
  → 在对话区追加用户气泡

  event: agent_thinking
  → 右侧追加新的工具调用卡片（展开状态）
  → 卡片内显示：工具名、参数、「调用中...」动画

  event: agent_observation
  → 对应工具卡片更新：「调用中」→ 结果预览文本（截断至 300 字符）
  → 工具卡片折叠

  event: answer_token
  → 在对话区机器人气泡内流式追加文字
  → 输入框保持禁用状态

  event: answer_done
  → 解析 evidence[] → 在答案末尾追加证据气泡组
  → 解锁输入框
  → 右侧显示「共调用 N 个工具」统计

  event: error
  → Toast 错误提示（红色）
  → 解锁输入框，允许重试
  → 错误信息同步显示在对话区
```

### 7.5 删除操作确认逻辑

```
删除图谱（/api/v1/kg/{kg_id}）：
  → 弹窗确认：「此操作将删除图谱及所有产物文件（nodes.json, edges.json, graph.graphml 等），
               关联的问答会话历史也将无法继续使用。确认删除？」
  → 确认后：调用 DELETE /api/v1/kg/{kg_id}
  → 成功：从列表移除，Toast「图谱已删除」
  → 409（被活跃会话使用）：Toast「该图谱正在被问答会话使用，请先关闭会话」

删除文件（/api/v1/documents/{file_id}）：
  → 弹窗确认：「将删除上传文件，已完成的知识图谱数据不受影响。」
  → 409（索引进行中）：Toast「文档索引任务正在进行，无法删除」
```

---

## 8. UI 布局、配色与组件规范

### 8.1 整体布局框架

```
┌──────────────────────────────────────────────────────────────┐
│ Topbar（高度 56px，固定顶部）                                 │
├──────────┬───────────────────────────────────────────────────┤
│ Sidebar  │                                                    │
│ 200px    │           主内容区（Main Content）                 │
│ （展开）  │           padding: 24px                            │
│  64px    │           overflow-y: auto                        │
│ （折叠）  │           height: calc(100vh - 56px)              │
└──────────┴───────────────────────────────────────────────────┘
```

### 8.2 色彩规范

**基础色板**：

| 用途 | 变量名 | 色值 |
|------|--------|------|
| 主背景 | `--bg-base` | `#0f1117` |
| 侧边栏背景 | `--bg-sidebar` | `#1a1d27` |
| 卡片背景 | `--bg-card` | `#1e2130` |
| 卡片边框 | `--border-card` | `#2d3148` |
| 主文字 | `--text-primary` | `#e2e8f0` |
| 辅助文字 | `--text-secondary` | `#94a3b8` |
| 禁用文字 | `--text-disabled` | `#475569` |
| 主强调色 | `--accent-primary` | `#6366f1`（Indigo-500）|
| 次强调色 | `--accent-secondary` | `#8b5cf6`（Violet-500）|
| 成功 | `--color-success` | `#10b981` |
| 警告 | `--color-warning` | `#f59e0b` |
| 错误 | `--color-error` | `#ef4444` |
| 信息 | `--color-info` | `#3b82f6` |

**知识图谱节点配色**：

| 实体类型 | 颜色 | 色值 |
|----------|------|------|
| Organization | 靛蓝 | `#6366f1` |
| Person | 琥珀 | `#f59e0b` |
| Location | 翠绿 | `#10b981` |
| Event | 粉红 | `#ec4899` |
| Amount / Value | 青色 | `#06b6d4` |
| Other | 石板灰 | `#94a3b8` |
| Provisional（待审核）| 暗灰（虚线边框）| `#374151` |

**状态标签配色**：

| 状态 | 背景色 | 文字色 |
|------|--------|--------|
| done / 完成 | `#064e3b` | `#10b981` |
| parsing / 解析中 | `#1e3a5f` | `#60a5fa` |
| extracting / 抽取中 | `#312e81` | `#a5b4fc` |
| building / 构建中 | `#44403c` | `#d97706` |
| failed / 失败 | `#450a0a` | `#f87171` |
| pending / 排队 | `#1c1917` | `#78716c` |

### 8.3 字体规范

```css
font-family: 'Inter', -apple-system, BlinkMacSystemFont,
             'PingFang SC', 'Microsoft YaHei', sans-serif;

/* 层级 */
--text-xs:   12px / line-height 16px  /* 辅助标签、状态文字 */
--text-sm:   14px / line-height 20px  /* 正文、表格内容 */
--text-base: 16px / line-height 24px  /* 默认正文 */
--text-lg:   18px / line-height 28px  /* 卡片标题 */
--text-xl:   20px / line-height 28px  /* 页面副标题 */
--text-2xl:  24px / line-height 32px  /* 页面主标题 */
--text-3xl:  30px / line-height 36px  /* 统计数字 */
```

### 8.4 核心组件规范

**主按钮（Primary Button）**：
```css
background: var(--accent-primary);
color: white;
padding: 8px 16px;
border-radius: 8px;
font-size: 14px;
font-weight: 500;
hover: brightness(1.1);
disabled: opacity 0.4, cursor not-allowed;
```

**次要按钮（Secondary Button）**：
```css
background: transparent;
border: 1px solid var(--border-card);
color: var(--text-primary);
padding: 8px 16px;
border-radius: 8px;
hover: background var(--bg-card);
```

**卡片（Card）**：
```css
background: var(--bg-card);
border: 1px solid var(--border-card);
border-radius: 12px;
padding: 16px;
box-shadow: 0 1px 3px rgba(0,0,0,0.3);
```

**输入框（Input）**：
```css
background: var(--bg-base);
border: 1px solid var(--border-card);
border-radius: 8px;
color: var(--text-primary);
padding: 10px 14px;
focus: border-color var(--accent-primary), outline none,
       box-shadow 0 0 0 3px rgba(99,102,241,0.15);
placeholder-color: var(--text-disabled);
```

**进度条（Progress Bar）**：
```css
.progress-track:
  background: var(--bg-base);
  border-radius: 4px;
  height: 6px;

.progress-fill:
  background: linear-gradient(90deg, #6366f1, #8b5cf6);
  border-radius: 4px;
  transition: width 0.4s ease;
```

**Tooltip**：
```css
background: #0f1117;
border: 1px solid var(--border-card);
border-radius: 6px;
padding: 6px 10px;
font-size: 12px;
color: var(--text-primary);
z-index: 1000;
```

**Toast 通知**：
```
位置：右上角，margin 16px
宽度：最大 360px
圆角：8px
显示时长：3000ms（错误 Toast 5000ms，手动关闭）
动画：slide-in-right（进入）+ fade-out（消失）
```

**Modal 弹窗**：
```css
overlay: rgba(0,0,0,0.6), blur 4px
modal-bg: var(--bg-card);
border-radius: 12px;
padding: 24px;
max-width: 560px;
animation: scale-in 0.15s ease;
```

### 8.5 侧边栏导航规范

```
展开态（200px）：
  导航项：图标（20px）+ 文字，padding 10px 16px
  激活项：背景 rgba(99,102,241,0.15)，左侧 3px 蓝色边框
  悬停：背景 rgba(255,255,255,0.05)

折叠态（64px，Tablet 自动切换）：
  只显示图标，居中
  悬停 Tooltip 显示文字

底部固定区域（展开态）：
  API 状态指示（颜色点 + 简短文字）
  MinerU: ● 在线 / ● 离线
  DeepSeek: ● 在线 / ● 离线
```

---

## 9. 响应式适配方案

### 9.1 断点定义

| 断点名称 | 宽度范围 | 典型设备 |
|----------|----------|----------|
| **Mobile** | < 768px | 手机 |
| **Tablet** | 768px ~ 1279px | 平板、小屏笔记本 |
| **Desktop** | ≥ 1280px | 桌面显示器 |

### 9.2 布局适配规则

**侧边栏**：
- Desktop：展开（200px），始终可见
- Tablet：折叠为图标栏（64px），点击图标展开 Tooltip
- Mobile：隐藏，通过顶栏汉堡菜单呼出抽屉式覆盖层（宽度 240px，80% 透明遮罩）

**统计卡片（P1 仪表盘）**：
- Desktop：4 列
- Tablet：2 列
- Mobile：1 列，可水平滚动

**上传处理页（P2）**：
- Desktop：三栏（进度 25% + 抽取流 40% + 预览 35%）
- Tablet：两栏（进度 + 抽取流），图谱预览折叠至底部 Tab
- Mobile：Tab 切换（「进度」/「抽取结果」/「图谱」三个 Tab）

**图谱详情页（P4）**：
- Desktop：左 70% 画布 + 右 30% 详情面板
- Tablet：左 60% 画布 + 右 40% 面板（面板内容可折叠）
- Mobile：画布全屏，详情面板改为底部抽屉（高度 40vh，上滑展开）

**问答页（P5）**：
- Desktop：左 65% 对话 + 右 35% 推理面板
- Tablet：左 55% 对话 + 右 45% 推理面板（推理面板可折叠）
- Mobile：全宽对话区，推理过程折叠为「查看推理过程」可展开区域

**图谱列表（P3）**：
- Desktop：3 列卡片网格
- Tablet：2 列
- Mobile：1 列列表

**历史记录表格（P6）**：
- Desktop：全列显示
- Tablet：隐藏 grounded、处理时间列，保留核心字段
- Mobile：表格改为卡片列表，每条记录展示关键信息

### 9.3 触摸设备特殊处理

- 图谱画布（vis-network）：
  - 双指捏合缩放（pinch-to-zoom）
  - 单指拖拽平移
  - 点击节点（替代桌面端悬停）触发详情
  - 长按节点触发上下文菜单（替代右键）
- 对话输入框：唤起移动端软键盘时，对话区自动上移，不被遮挡

---

## 10. API 对接说明

### 10.1 前端调用约定

所有请求需携带鉴权 Header（开发阶段可通过配置注入）：
```
Authorization: Bearer <API_KEY>
```

统一响应处理（前端拦截器）：
```javascript
// 响应拦截：
// code === 0   → 取 data 字段正常处理
// code === 401 → 跳转登录 / 提示「鉴权失效」
// code === 503 → Toast「外部服务暂不可用，请稍后重试」
// code === 429 → Toast「请求过于频繁，请等待 N 秒」
// 其他非0      → Toast 显示 msg 字段内容
```

### 10.2 关键接口映射

| 页面 | 操作 | 接口 |
|------|------|------|
| P1 仪表盘 | 加载统计 | `GET /api/v1/index/jobs` + `GET /api/v1/kg` + `GET /api/v1/system/health` |
| P2 上传 | 上传文件并触发索引 | `POST /api/v1/documents/upload`（auto_index=true）|
| P2 上传 | 轮询进度 | `GET /api/v1/index/jobs/{job_id}`（3s 间隔）|
| P2 上传 | 实时抽取流 | `GET /api/jobs/{job_id}/events`（Flask SSE，现有）|
| P3 图谱列表 | 加载图谱 | `GET /api/v1/kg?page=1&page_size=20` |
| P4 图谱详情 | 加载节点边 | `GET /api/v1/kg/{kg_id}/nodes` + `edges` |
| P4 图谱详情 | 实体搜索 | `GET /api/v1/kg/{kg_id}/search?q=xxx` |
| P4 图谱详情 | 节点详情 | `GET /api/v1/kg/{kg_id}/nodes/{node_id}/relations` |
| P4 图谱详情 | 原文溯源 | `GET /api/v1/kg/{kg_id}/source/{document_id}` |
| P4 图谱详情 | 路径查询 | `GET /api/v1/kg/{kg_id}/path?from=a&to=b` |
| P5 问答 | 创建会话 | `POST /api/v1/qa/sessions` |
| P5 问答 | 发起问答 | `POST /api/v1/qa/sessions/{session_id}/ask`（stream=true）|
| P5 问答 | 加载历史 | `GET /api/v1/qa/sessions/{session_id}/turns` |
| P6 历史 | 加载任务列表 | `GET /api/v1/index/jobs?page=1&page_size=20` |
| P6 历史 | 删除图谱 | `DELETE /api/v1/kg/{kg_id}` |

### 10.3 SSE 事件监听（问答流式）

```javascript
// 发起问答（stream=true）后，后端返回 SSE 流
// 前端使用 fetch + ReadableStream 解析（EventSource 不支持 POST）

const response = await fetch('/api/v1/qa/sessions/{session_id}/ask', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json', 'Authorization': ... },
  body: JSON.stringify({ question, stream: true })
});

// 逐事件解析：
// session_start    → 初始化推理面板
// agent_thinking   → 右侧追加工具调用卡片
// agent_observation→ 更新对应工具卡片结果
// answer_token     → 流式追加答案文字
// answer_done      → 渲染证据气泡，解锁输入
// error            → Toast 报错，解锁输入
```

---

## 11. 非功能性需求

### 11.1 性能要求

| 指标 | 目标值 |
|------|--------|
| 页面首次加载（含侧边栏 + 统计数据） | < 2s |
| 图谱节点/边加载（≤ 500 节点）| < 1s |
| 图谱渲染（vis-network 初始化）| < 500ms |
| 实体搜索响应（防抖后）| < 300ms |
| 问答首个 token 到达 | < 3s（DeepSeek 网络正常情况下）|

### 11.2 兼容性要求

| 平台 | 要求 |
|------|------|
| 浏览器 | Chrome ≥ 90、Edge ≥ 90、Safari ≥ 14（不支持 IE）|
| 屏幕分辨率 | 最低 360px 宽度（Mobile） |
| JavaScript | ES2020+，使用原生 ES Modules，无需构建工具 |
| 网络 | 支持 SSE（EventSource API）+ Fetch API |

### 11.3 错误处理策略

| 场景 | 处理方式 |
|------|----------|
| MinerU API 不可用 | 任务失败，`error.step=mineru_parsing`，前端展示具体错误码和重试按钮 |
| DeepSeek API 超时 | 后端 2 次自动重试，仍失败返回 503，前端 Toast + 允许用户重新发送 |
| vis-network 加载失败 | 降级展示：节点总数 + 边总数 + 实体类型分布的文字列表 |
| 图谱节点超过 1000 | 自动切换聚合视图（按 entity_type 分组），提示用户「图谱较大，已切换为聚合模式」|
| 网络断开（SSE 中断）| EventSource 自动重连（浏览器原生行为），超过 3 次重连失败后提示用户 |

### 11.4 安全约定

- 所有 API 请求通过 `Authorization: Bearer <API_KEY>` 鉴权
- 文件上传限制扩展名白名单，后端双重校验（MIME + 扩展名）
- `system_prompt_override` 字段禁止包含 Emoji 字符（U+1F000+），后端 422 拦截
- 敏感配置（API Key、Token）仅存储于服务端 `.env`，前端不接触

### 11.5 开发优先级

| 优先级 | 模块 | 说明 |
|--------|------|------|
| **P0（MVP 核心）** | 侧边栏导航框架 | 所有页面的基础骨架 |
| **P0** | P2 上传页改版 | 三栏布局 + 进度轮询 |
| **P0** | P3 图谱列表 | 历史图谱入口 |
| **P0** | P4 图谱详情页 | 核心可视化功能 |
| **P0** | P6 历史记录 | 任务管理 |
| **P1（核心体验）** | P5 智能问答 | Agentic Q&A 接入 |
| **P1** | P1 仪表盘 | 数据总览 |
| **P1** | 推理过程面板 | 工具调用可视化 |
| **P1** | 证据溯源 Modal | 原文跳转 |
| **P1** | 响应式移动端适配 | 全断点验证 |
| **P2（优化增强）** | 图谱路径查询 | 两节点最短路径 |
| **P2** | 批量上传流程 | 多文件并发处理 |
| **P2** | 仪表盘图表 | Chart.js 趋势图 |
| **P2** | 图谱 PNG 导出 | vis-network 截图 |

---

*本文档（v1.0）基于 `docs/backend-service-architecture-v1.0.md` API 接口规范及系统架构，结合产品原型设计方案整合而成。所有 API 端点、数据字段与后端架构文档严格对齐。*
