# RAG 链路规范文档

## 1. 概述

本项目在已有 GraphRAG（知识图谱）架构的基础上，新增了标准 RAG 链路。两条链路共用同一批上传文档，在建索引阶段自动并行构建，在问答阶段可按需切换。

| 维度 | GraphRAG | RAG |
|---|---|---|
| 数据形态 | 结构化（实体 / 关系图） | 非结构化（原始文本块） |
| 检索方式 | 知识图谱遍历 + ReAct Agent | 混合检索（BM25 + 语义向量，RRF 融合） |
| 擅长场景 | 多跳推理、关系溯源 | 文本摘要、事实查找、段落定位 |
| 推理链路 | 多步工具调用（最多 20 步） | 单次检索 + 直接生成 |

---

## 2. RAG 完整链路

```
文档上传
   │
   ▼
[解析层] MinerU Cloud API / 直读 TXT/MD
   │  输出：pages = [{page_idx, text, bbox}, ...]
   │
   ▼
[分块层] 滑动窗口分块
   │  chunk_size = 512 字符，overlap = 64 字符
   │  输出：chunks = [{chunk_id, text, doc_id, page_idx}, ...]
   │
   ├──────────────────────────────────────┐
   ▼                                      ▼
[语义索引] OpenAI Embedding API      [关键词索引] BM25 (rank_bm25 + jieba)
   │  模型：text-embedding-3-small        │  中文分词：jieba
   │  存储：ChromaDB（持久化）             │  存储：bm25.pkl（pickle）
   │  路径：output/{kg_id}/rag/chroma/    │  路径：output/{kg_id}/rag/bm25.pkl
   └──────────────────────────────────────┘
   │
   ▼
[检索层] 混合检索（查询时触发）
   │  1. 语义检索：query → OpenAI Embedding → ChromaDB.query(top_k*3)
   │  2. 关键词检索：query → jieba 分词 → BM25.get_scores → top_k*3
   │  3. RRF 融合：score(d) = Σ 1/(k+rank+1)，k=60，取 top_k=5
   │
   ▼
[生成层] DeepSeek Chat（流式）
   │  System Prompt：文档问答助手，只用检索片段，给出中文 Markdown 答案
   │  User Message：[检索片段 1~5] + 问题
   │  输出：SSE 流式 token
   │
   ▼
前端展示
   │  右侧面板：展示 5 个检索片段（chunk_id / 页码 / 文本预览）
   │  答案区：流式渲染 Markdown
   │  证据区：点击展开原文溯源
```

---

## 3. 目录结构

```
backend/output/{kg_id}/
├── nodes.json          # GraphRAG：实体节点
├── edges.json          # GraphRAG：关系边
├── documents.jsonl     # 原始页面文本
├── graph.graphml       # GraphRAG：可视化格式
└── rag/
    ├── chunks.json     # RAG：所有文本块（含元数据）
    ├── bm25.pkl        # RAG：BM25 索引（pickle）
    └── chroma/         # RAG：ChromaDB 向量数据库（持久化）
        └── {collection files}
```

---

## 4. 核心依赖

| 依赖 | 版本 | 用途 |
|---|---|---|
| `openai` | ≥1.40.0 | OpenAI Embedding API 调用 |
| `chromadb` | ≥0.5.0 | 向量数据库（持久化存储 + ANN 检索） |
| `rank_bm25` | ≥0.2.2 | BM25 关键词检索算法 |
| `jieba` | ≥0.42.1 | 中文分词（BM25 需要分词后输入） |
| `numpy` | ≥1.26.0 | BM25 得分排序 |

---

## 5. 环境变量

```ini
# backend/.env
OPENAI_API_KEY=sk-...           # OpenAI API Key，用于 text-embedding-3-small
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_EMBEDDING_MODEL=text-embedding-3-small
```

---

## 6. 关键 API

### 6.1 建索引（自动触发，无需手动调用）

文档上传并启动 indexing job 后，worker 在 GraphRAG 建图完成后自动调用：

```python
rag_service.build_rag_index(kg_id, pages, kg_dir)
```

若 RAG 建索引失败（如 OpenAI Key 未配置），GraphRAG job 仍正常完成，`kg_meta.rag_index_status` 记录错误信息。

### 6.2 混合检索

```python
chunks = rag_service.hybrid_search(kg_id, query, kg_dir, top_k=5)
# 返回：[{chunk_id, text, doc_id, page_idx}, ...]
```

### 6.3 RAG 问答（流式）

```python
async for evt in rag_service.run_rag_stream(kg_id, question):
    # evt["event"] 类型：
    #   "rag_retrieval"  → evt["data"]["chunks"]  检索到的片段列表
    #   "answer_token"   → evt["data"]["token"]   流式 token
    #   "answer_done"    → evt["data"]["full_answer"] + ["evidence"]
    #   "done"           → 结束信号
```

---

## 7. RRF 融合算法

Reciprocal Rank Fusion（RRF）将两个排序列表合并：

```
score(d) = 1/(k + rank_bm25(d) + 1) + 1/(k + rank_semantic(d) + 1)
```

- `k = 60`（平滑参数，防止头部文档得分过高）
- 若某文档只在一个列表中出现，另一项计 0
- 按 score 降序取 Top-K

优势：无需归一化两个来源的分数，对分布差异不敏感，工程简单且效果好。

---

## 8. 会话模式切换

```
POST /api/v1/qa/sessions
{
  "kg_id": "kg_20260619_...",
  "mode": "rag"        // "graphrag" | "rag"，默认 "graphrag"
}
```

同一知识图谱可创建多个会话，分别使用不同模式，方便对比两条链路的回答质量。

---

## 9. 数据流对比（单次问答）

```
用户提问
   │
   ├─── [GraphRAG 模式] ────────────────────────────────────────────┐
   │    query → ReAct Agent → 工具调用（图谱检索）→ 多步推理 → 答案   │
   │                                                                 │
   └─── [RAG 模式] ─────────────────────────────────────────────────┤
        query → Embedding + BM25 → RRF Top-5 → LLM 生成 → 答案      │
                                                                     │
                                                              前端展示 ┘
```
