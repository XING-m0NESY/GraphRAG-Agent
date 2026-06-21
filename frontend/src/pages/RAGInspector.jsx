import { useState, useEffect } from 'react'
import { listGraphs, getRagChunks, ragRetrieve } from '../api/client'
import { useToast } from '../context/ToastContext'

// Pipeline step bar shown at the top
const PIPELINE_STEPS = [
  { key: 'chunk',    label: '文本分块',    desc: 'chunk_size=512, overlap=64' },
  { key: 'embed',    label: 'Embedding',   desc: 'text-embedding-3-small' },
  { key: 'store',    label: 'ChromaDB',    desc: '余弦距离持久化' },
  { key: 'bm25',     label: 'BM25 索引',   desc: 'rank_bm25 + jieba' },
  { key: 'retrieve', label: 'RRF 融合检索', desc: 'k=60，取 Top-K' },
]

function ScoreBar({ value, color }) {
  const pct = Math.round((value || 0) * 100)
  const colors = {
    blue:   { bg: 'bg-blue-500/20',   fill: 'bg-blue-500'   },
    violet: { bg: 'bg-violet-500/20', fill: 'bg-violet-500' },
    emerald:{ bg: 'bg-emerald-500/20',fill: 'bg-emerald-500'},
  }
  const c = colors[color] || colors.blue
  return (
    <div className="flex items-center gap-1.5 min-w-0">
      <div className={`h-1.5 rounded-full flex-1 ${c.bg}`}>
        <div className={`h-full rounded-full ${c.fill} transition-all`} style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs tabular-nums w-9 text-right text-slate-500">{(value || 0).toFixed(3)}</span>
    </div>
  )
}

function RankBadge({ rank }) {
  if (rank < 0) return <span className="text-slate-600 text-xs">—</span>
  return (
    <span className={`text-xs font-mono px-1.5 py-0.5 rounded ${rank < 3 ? 'bg-amber-900/30 text-amber-400' : 'bg-slate-700/30 text-slate-500'}`}>
      #{rank + 1}
    </span>
  )
}

export default function RAGInspector() {
  const { addToast } = useToast()
  const [graphs, setGraphs] = useState([])
  const [kgId, setKgId] = useState('')

  // Chunk browser state
  const [chunks, setChunks] = useState([])
  const [chunkTotal, setChunkTotal] = useState(0)
  const [chunkPage, setChunkPage] = useState(1)
  const [keyword, setKeyword] = useState('')
  const [loadingChunks, setLoadingChunks] = useState(false)
  const [hasIndex, setHasIndex] = useState(false)

  // Retrieval inspector state
  const [query, setQuery] = useState('')
  const [topK, setTopK] = useState(5)
  const [retrieving, setRetrieving] = useState(false)
  const [retrieveResult, setRetrieveResult] = useState(null)
  const [activeStep, setActiveStep] = useState(null)

  const PAGE_SIZE = 10

  useEffect(() => {
    listGraphs({ page_size: 50 }).then(d => setGraphs(d?.items || d || [])).catch(() => {})
  }, [])

  useEffect(() => {
    if (!kgId) { setChunks([]); setChunkTotal(0); setHasIndex(false); return }
    loadChunks(1, keyword)
  }, [kgId])

  const loadChunks = async (page, kw) => {
    setLoadingChunks(true)
    try {
      const res = await getRagChunks(kgId, { page, page_size: PAGE_SIZE, keyword: kw || '' })
      setChunks(res.items || [])
      setChunkTotal(res.total || 0)
      setChunkPage(page)
      setHasIndex(res.has_index !== false)
    } catch (e) {
      addToast('加载 chunks 失败：' + e.message, 'error')
    } finally {
      setLoadingChunks(false)
    }
  }

  const handleKeywordSearch = (e) => {
    e.preventDefault()
    loadChunks(1, keyword)
  }

  const handleRetrieve = async () => {
    if (!query.trim() || !kgId) return
    setRetrieving(true)
    setRetrieveResult(null)

    // animate pipeline steps
    for (let i = 0; i < PIPELINE_STEPS.length; i++) {
      setActiveStep(i)
      await new Promise(r => setTimeout(r, 300))
    }

    try {
      const res = await ragRetrieve(kgId, query.trim(), topK)
      setRetrieveResult(res)
    } catch (e) {
      addToast('检索失败：' + e.message, 'error')
    } finally {
      setRetrieving(false)
      setActiveStep(null)
    }
  }

  const totalPages = Math.ceil(chunkTotal / PAGE_SIZE)

  return (
    <div className="flex flex-col h-full gap-4">
      {/* Header */}
      <div className="flex items-center gap-4 flex-shrink-0">
        <div>
          <h1 className="text-lg font-bold text-slate-800">RAG 数据检视器</h1>
          <p className="text-xs text-slate-500 mt-0.5">查看分块、向量索引并可视化混合检索过程</p>
        </div>
        <select
          value={kgId}
          onChange={e => { setKgId(e.target.value); setRetrieveResult(null) }}
          className="ml-auto px-3 py-2 rounded-lg text-sm border border-border-card text-slate-700 focus:outline-none focus:border-accent-primary"
          style={{ background: 'var(--bg-card)', minWidth: 220 }}
        >
          <option value="">— 选择知识图谱 —</option>
          {graphs.map(g => (
            <option key={g.kg_id} value={g.kg_id}>{g.kg_name || g.source_filename || g.kg_id}</option>
          ))}
        </select>
      </div>

      {/* Pipeline flow */}
      <div className="rounded-xl border border-border-card p-4 flex-shrink-0" style={{ background: 'var(--bg-card)' }}>
        <p className="text-xs font-semibold text-slate-500 mb-3 uppercase tracking-wider">RAG 链路</p>
        <div className="flex items-center gap-0">
          {PIPELINE_STEPS.map((step, i) => {
            const isActive = activeStep === i
            const isDone = activeStep !== null && i < activeStep
            return (
              <div key={step.key} className="flex items-center flex-1 min-w-0">
                <div className={`flex-1 flex flex-col items-center px-2 py-2.5 rounded-lg transition-all duration-300 ${
                  isActive ? 'ring-2 ring-accent-primary' : ''
                }`}
                  style={{
                    background: isActive ? 'rgba(99,102,241,0.12)' : isDone ? 'rgba(16,185,129,0.08)' : 'transparent'
                  }}>
                  <div className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-bold mb-1 transition-colors ${
                    isDone ? 'bg-emerald-500 text-white' :
                    isActive ? 'bg-accent-primary text-white animate-pulse' :
                    'border-2 border-border-card text-slate-500'
                  }`}>
                    {isDone ? '✓' : i + 1}
                  </div>
                  <span className={`text-xs font-semibold text-center leading-tight ${isActive ? 'text-accent-primary' : isDone ? 'text-emerald-400' : 'text-slate-600'}`}>
                    {step.label}
                  </span>
                  <span className="text-xs text-slate-600 text-center leading-tight mt-0.5 hidden sm:block">
                    {step.desc}
                  </span>
                </div>
                {i < PIPELINE_STEPS.length - 1 && (
                  <div className={`w-6 h-px flex-shrink-0 transition-colors ${isDone ? 'bg-emerald-500' : 'bg-border-card'}`} />
                )}
              </div>
            )
          })}
        </div>
      </div>

      {/* Main panels */}
      <div className="flex gap-4 flex-1 min-h-0">
        {/* Left: Chunk browser */}
        <div className="w-80 flex-shrink-0 flex flex-col rounded-xl border border-border-card overflow-hidden" style={{ background: 'var(--bg-card)' }}>
          <div className="px-4 py-3 border-b border-border-card flex-shrink-0">
            <div className="flex items-center justify-between mb-2">
              <span className="text-sm font-semibold text-slate-700">文本块浏览器</span>
              {hasIndex && (
                <span className="text-xs px-2 py-0.5 rounded-full bg-violet-900/30 text-violet-400 border border-violet-800/40">
                  {chunkTotal} 块
                </span>
              )}
            </div>
            <form onSubmit={handleKeywordSearch} className="flex gap-1">
              <input
                value={keyword}
                onChange={e => setKeyword(e.target.value)}
                placeholder="关键词筛选..."
                disabled={!kgId || !hasIndex}
                className="flex-1 px-2 py-1.5 rounded text-xs border border-border-card text-slate-700 focus:outline-none focus:border-accent-primary disabled:opacity-40"
                style={{ background: 'var(--bg-base)' }}
              />
              <button type="submit" disabled={!kgId || !hasIndex}
                className="px-2 py-1.5 rounded text-xs text-white disabled:opacity-40"
                style={{ background: 'var(--accent-primary)' }}>
                搜
              </button>
            </form>
          </div>

          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {!kgId && (
              <div className="text-center py-10 text-slate-600 text-xs">请先选择知识图谱</div>
            )}
            {kgId && !hasIndex && !loadingChunks && (
              <div className="text-center py-10 text-xs">
                <p className="text-slate-500">该知识图谱尚无 RAG 索引</p>
                <p className="text-slate-600 mt-1">请重新上传文档以构建索引</p>
              </div>
            )}
            {loadingChunks && (
              <div className="text-center py-10 text-slate-600 text-xs">加载中...</div>
            )}
            {!loadingChunks && chunks.map((c, i) => (
              <div key={c.chunk_id}
                className="rounded-lg border border-border-card p-3 hover:border-accent-primary/40 transition-colors cursor-default"
                style={{ background: 'var(--bg-base)' }}>
                <div className="flex items-center gap-2 mb-1.5">
                  <span className="text-xs px-1.5 py-0.5 rounded bg-violet-900/30 text-violet-400 font-mono">
                    第 {(c.page_idx ?? 0) + 1} 页
                  </span>
                  <span className="text-xs text-slate-600 font-mono truncate">{c.chunk_id}</span>
                  <span className="ml-auto text-xs text-slate-600">{c.char_count}字</span>
                </div>
                <p className="text-xs text-slate-500 line-clamp-3 leading-relaxed">{c.text_preview}</p>
              </div>
            ))}
          </div>

          {totalPages > 1 && (
            <div className="px-4 py-3 border-t border-border-card flex items-center justify-between flex-shrink-0">
              <button onClick={() => loadChunks(chunkPage - 1, keyword)} disabled={chunkPage <= 1}
                className="text-xs px-2 py-1 rounded border border-border-card text-slate-500 disabled:opacity-30 hover:border-slate-500">
                ← 上一页
              </button>
              <span className="text-xs text-slate-600">{chunkPage} / {totalPages}</span>
              <button onClick={() => loadChunks(chunkPage + 1, keyword)} disabled={chunkPage >= totalPages}
                className="text-xs px-2 py-1 rounded border border-border-card text-slate-500 disabled:opacity-30 hover:border-slate-500">
                下一页 →
              </button>
            </div>
          )}
        </div>

        {/* Right: Retrieval inspector */}
        <div className="flex-1 flex flex-col rounded-xl border border-border-card overflow-hidden" style={{ background: 'var(--bg-card)' }}>
          {/* Query bar */}
          <div className="px-4 py-3 border-b border-border-card flex-shrink-0 flex gap-3 items-end">
            <div className="flex-1">
              <label className="text-xs text-slate-500 mb-1 block">查询语句</label>
              <input
                value={query}
                onChange={e => setQuery(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && handleRetrieve()}
                placeholder="输入问题或关键词，测试检索效果..."
                disabled={!kgId || !hasIndex}
                className="w-full px-3 py-2 rounded-lg text-sm border border-border-card text-slate-700 focus:outline-none focus:border-accent-primary disabled:opacity-40"
                style={{ background: 'var(--bg-base)' }}
              />
            </div>
            <div>
              <label className="text-xs text-slate-500 mb-1 block">Top-K</label>
              <select value={topK} onChange={e => setTopK(Number(e.target.value))}
                className="px-2 py-2 rounded-lg text-sm border border-border-card text-slate-700 focus:outline-none"
                style={{ background: 'var(--bg-base)' }}>
                {[3, 5, 8, 10].map(n => <option key={n}>{n}</option>)}
              </select>
            </div>
            <button
              onClick={handleRetrieve}
              disabled={!query.trim() || !kgId || !hasIndex || retrieving}
              className="px-4 py-2 rounded-lg text-sm font-semibold text-white disabled:opacity-40 flex items-center gap-2"
              style={{ background: 'var(--accent-primary)' }}
            >
              {retrieving ? <span className="animate-spin">⟳</span> : '检索'}
            </button>
          </div>

          {/* Results */}
          <div className="flex-1 overflow-auto">
            {!retrieveResult && !retrieving && (
              <div className="flex flex-col items-center justify-center h-full text-center py-16">
                <div className="text-4xl mb-3 opacity-20">🔍</div>
                <p className="text-slate-500 text-sm">输入查询词后点击检索</p>
                <p className="text-slate-600 text-xs mt-1">将展示 BM25 得分、语义相似度、RRF 融合得分</p>
              </div>
            )}

            {retrieveResult && (
              <div className="p-4">
                {/* Summary */}
                <div className="flex items-center gap-3 mb-4 flex-wrap">
                  <span className="text-xs px-2 py-1 rounded-full bg-slate-700/20 text-slate-500">
                    共 {retrieveResult.total_chunks} 块参与检索
                  </span>
                  <span className="text-xs px-2 py-1 rounded-full bg-emerald-900/30 text-emerald-400 border border-emerald-800/40">
                    ✓ 选中 Top-{retrieveResult.top_k} 块
                  </span>
                  <span className="text-xs text-slate-600">← BM25 + 语义向量 → RRF 融合</span>
                </div>

                {/* Legend */}
                <div className="flex gap-4 mb-3 text-xs text-slate-500">
                  <div className="flex items-center gap-1.5"><span className="w-3 h-1.5 rounded bg-blue-500 inline-block"/>BM25 得分</div>
                  <div className="flex items-center gap-1.5"><span className="w-3 h-1.5 rounded bg-violet-500 inline-block"/>语义相似度</div>
                  <div className="flex items-center gap-1.5"><span className="w-3 h-1.5 rounded bg-emerald-500 inline-block"/>RRF 融合分</div>
                  <div className="flex items-center gap-1.5 ml-auto">
                    <span className="w-2 h-2 rounded-full bg-emerald-500 inline-block"/>已选中
                    <span className="w-2 h-2 rounded-full bg-slate-600 inline-block ml-2"/>未选中
                  </div>
                </div>

                {/* Result rows */}
                <div className="space-y-2">
                  {(() => {
                    const maxRrf = Math.max(...retrieveResult.results.map(r => r.rrf_score), 1e-9)
                    return retrieveResult.results.map((r, i) => (
                    <div key={r.chunk_id}
                      className={`rounded-xl border p-3.5 transition-colors ${
                        r.selected
                          ? 'border-emerald-800/50 bg-emerald-900/10'
                          : 'border-border-card'
                      }`}
                      style={!r.selected ? { background: 'var(--bg-base)' } : {}}>
                      {/* Top row */}
                      <div className="flex items-start gap-3 mb-2.5">
                        <div className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0 mt-0.5 ${
                          r.selected ? 'bg-emerald-500 text-white' : 'bg-slate-700/40 text-slate-500'
                        }`}>
                          {i + 1}
                        </div>
                        <div className="flex-1 min-w-0">
                          <div className="flex items-center gap-2 mb-1 flex-wrap">
                            <span className="text-xs font-mono text-violet-400 truncate">{r.chunk_id}</span>
                            <span className="text-xs px-1.5 py-0.5 rounded bg-slate-700/30 text-slate-500">
                              第 {(r.page_idx ?? 0) + 1} 页
                            </span>
                            {r.selected && (
                              <span className="text-xs px-1.5 py-0.5 rounded bg-emerald-900/40 text-emerald-400 border border-emerald-800/40">
                                ✓ 已选中
                              </span>
                            )}
                          </div>
                          <p className="text-xs text-slate-500 line-clamp-2 leading-relaxed">{r.text_preview}</p>
                        </div>
                      </div>

                      {/* Score bars */}
                      <div className="grid grid-cols-3 gap-3 mt-2">
                        <div>
                          <div className="flex items-center justify-between mb-1">
                            <span className="text-xs text-slate-600">BM25</span>
                            <RankBadge rank={r.bm25_rank} />
                          </div>
                          <ScoreBar value={r.bm25_score} color="blue" />
                        </div>
                        <div>
                          <div className="flex items-center justify-between mb-1">
                            <span className="text-xs text-slate-600">语义</span>
                            <RankBadge rank={r.semantic_rank} />
                          </div>
                          <ScoreBar value={r.semantic_score} color="violet" />
                        </div>
                        <div>
                          <div className="flex items-center justify-between mb-1">
                            <span className="text-xs text-slate-600">RRF</span>
                            <span className="text-xs font-mono text-slate-500">{r.rrf_score.toFixed(5)}</span>
                          </div>
                          <ScoreBar value={r.rrf_score / maxRrf} color="emerald" />
                        </div>
                      </div>
                    </div>
                  ))
                  })()}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
