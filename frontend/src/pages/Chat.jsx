import { useState, useEffect, useRef } from 'react'
import { useSearchParams, useNavigate } from 'react-router-dom'
import { listGraphs, createSession, askQuestion, getSessionTurns } from '../api/client'
import { useToast } from '../context/ToastContext'

const QUICK_PROMPTS_GRAPHRAG = [
  '请介绍这份文档中的知识图谱结构，有哪些主要实体？',
  '文档中出现频次最高的实体有哪些，它们之间有什么关系？',
  '文档中描述了哪些重要的事件或合作？',
]

const QUICK_PROMPTS_RAG = [
  '请总结这份文档的主要内容。',
  '文档中有哪些关键数据或结论？',
  '文档中提到的核心观点是什么？',
]

function ToolCard({ step }) {
  const [open, setOpen] = useState(true)
  return (
    <div className={`rounded-lg border text-xs mb-2 overflow-hidden transition-colors
      ${step.status === 'done' ? 'border-border-card' : 'border-accent-primary/40'}`}
      style={{ background: step.status === 'active' ? 'rgba(99,102,241,0.08)' : 'var(--bg-base)' }}>
      <button onClick={() => setOpen(v => !v)}
        className="w-full flex items-center gap-2 px-3 py-2 text-left">
        <span className={step.status === 'done' ? 'text-emerald-400' : 'text-accent-secondary'}>
          {step.status === 'done' ? '✓' : step.status === 'active' ? '⟳' : '○'}
        </span>
        <span className="font-mono text-violet-300 flex-1">{step.tool}</span>
        <span className="text-slate-600">{open ? '▲' : '▼'}</span>
      </button>
      {open && (
        <div className="px-3 pb-2 space-y-1">
          {step.args && <p className="text-slate-500 font-mono">{JSON.stringify(step.args)}</p>}
          {step.result && <p className="text-slate-400 line-clamp-3">{step.result}</p>}
        </div>
      )}
    </div>
  )
}

function ChunkCard({ chunk, index }) {
  const [open, setOpen] = useState(index === 0)
  return (
    <div className="rounded-lg border border-border-card text-xs mb-2 overflow-hidden"
      style={{ background: 'var(--bg-base)' }}>
      <button onClick={() => setOpen(v => !v)}
        className="w-full flex items-center gap-2 px-3 py-2 text-left">
        <span className="text-emerald-400">✓</span>
        <span className="font-mono text-violet-300 flex-1">
          片段 {index + 1} · 第 {(chunk.page_idx ?? 0) + 1} 页
        </span>
        <span className="text-slate-600">{open ? '▲' : '▼'}</span>
      </button>
      {open && (
        <div className="px-3 pb-2">
          <p className="text-slate-400 line-clamp-4">{chunk.text}</p>
        </div>
      )}
    </div>
  )
}

export default function Chat() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { addToast } = useToast()
  const kgParam = params.get('kg')

  const [graphs, setGraphs] = useState([])
  const [kgId, setKgId] = useState(kgParam || '')
  const [mode, setMode] = useState('graphrag')
  const [sessionId, setSessionId] = useState(null)
  const [messages, setMessages] = useState([])
  const [steps, setSteps] = useState([])
  const [ragChunks, setRagChunks] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [streaming, setStreaming] = useState(false)
  const msgEndRef = useRef()

  useEffect(() => {
    listGraphs({ page_size: 50 }).then(d => setGraphs(d?.items || d || [])).catch(() => {})
  }, [])

  useEffect(() => {
    msgEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const initSession = async (kg, m) => {
    if (!kg) return
    try {
      const sess = await createSession(kg, undefined, m)
      setSessionId(sess.session_id)
      const graph = graphs.find(g => g.kg_id === kg)
      const modeLabel = m === 'rag' ? 'RAG' : 'GraphRAG'
      setMessages([{
        role: 'ai',
        content: `你好！已加载知识图谱${graph ? '「' + (graph.kg_name || graph.source_filename) + '」' : ''}，当前模式：${modeLabel}。请开始提问。`,
      }])
      setSteps([])
      setRagChunks([])
    } catch (err) {
      addToast('创建会话失败：' + err.message, 'error')
    }
  }

  useEffect(() => {
    if (kgId && graphs.length) initSession(kgId, mode)
  }, [kgId, graphs])

  const switchMode = (newMode) => {
    if (newMode === mode) return
    setMode(newMode)
    setSessionId(null)
    setMessages([])
    setSteps([])
    setRagChunks([])
    if (kgId) initSession(kgId, newMode)
  }

  const send = async (question) => {
    if (!question.trim() || !sessionId || streaming) return
    setInput('')
    setMessages(prev => [...prev, { role: 'user', content: question }])
    setSteps([])
    setRagChunks([])
    setStreaming(true)

    const aiMsg = { role: 'ai', content: '', evidence: [] }
    setMessages(prev => [...prev, aiMsg])

    try {
      for await (const event of askQuestion(sessionId, question)) {
        const { event: evType, data } = event
        if (evType === 'rag_retrieval') {
          setRagChunks(data.chunks || [])
        } else if (evType === 'agent_thinking') {
          setSteps(prev => [...prev, { tool: data.tool_name || data.tool, args: data.tool_input || data.args, status: 'active', result: null }])
        } else if (evType === 'agent_observation') {
          setSteps(prev => prev.map((s, i) =>
            i === prev.length - 1 ? { ...s, status: 'done', result: data.tool_output || data.result || '' } : s
          ))
        } else if (evType === 'answer_token') {
          setMessages(prev => {
            const copy = [...prev]
            const last = { ...copy[copy.length - 1] }
            last.content = (last.content || '') + (data.token || '')
            copy[copy.length - 1] = last
            return copy
          })
        } else if (evType === 'answer_done') {
          if (data.evidence?.length) {
            setMessages(prev => {
              const copy = [...prev]
              const last = { ...copy[copy.length - 1] }
              last.evidence = data.evidence
              copy[copy.length - 1] = last
              return copy
            })
          }
        } else if (evType === 'error') {
          addToast(data.message || '问答出错', 'error', 5000)
        }
      }
    } catch (err) {
      addToast(err.message, 'error', 5000)
    }
    setStreaming(false)
  }

  const quickPrompts = mode === 'rag' ? QUICK_PROMPTS_RAG : QUICK_PROMPTS_GRAPHRAG

  return (
    <div className="flex gap-0 h-full -m-6 overflow-hidden">
      {/* Left: chat */}
      <div className="flex flex-col flex-1 border-r border-border-card">
        {/* Graph selector + mode toggle */}
        <div className="flex items-center gap-3 px-5 py-3 border-b border-border-card flex-shrink-0"
          style={{ background: 'rgba(248,250,252,0.95)' }}>
          <span className="text-xs text-slate-500">图谱：</span>
          <select
            value={kgId}
            onChange={e => { setKgId(e.target.value); setSessionId(null); setMessages([]) }}
            className="flex-1 px-3 py-1.5 rounded-lg text-sm border border-border-card text-slate-700 focus:outline-none focus:border-accent-primary"
            style={{ background: 'var(--bg-card)' }}
          >
            <option value="">— 选择知识图谱 —</option>
            {graphs.map(g => (
              <option key={g.kg_id} value={g.kg_id}>{g.kg_name || g.source_filename}</option>
            ))}
          </select>
          {graphs.length === 0 && (
            <button onClick={() => navigate('/upload')} className="text-xs text-accent-secondary hover:underline flex-shrink-0">
              上传文档
            </button>
          )}

          {/* Mode toggle */}
          <div className="flex rounded-lg border border-border-card overflow-hidden flex-shrink-0 text-xs">
            <button
              onClick={() => switchMode('graphrag')}
              className={`px-3 py-1.5 font-semibold transition-colors ${
                mode === 'graphrag'
                  ? 'text-white'
                  : 'text-slate-500 hover:text-slate-700'
              }`}
              style={mode === 'graphrag' ? { background: 'var(--accent-primary)' } : { background: 'var(--bg-card)' }}
            >
              GraphRAG
            </button>
            <button
              onClick={() => switchMode('rag')}
              className={`px-3 py-1.5 font-semibold transition-colors ${
                mode === 'rag'
                  ? 'text-white'
                  : 'text-slate-500 hover:text-slate-700'
              }`}
              style={mode === 'rag' ? { background: 'var(--accent-primary)' } : { background: 'var(--bg-card)' }}
            >
              RAG
            </button>
          </div>
        </div>

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
          {messages.length === 0 && (
            <div className="text-center py-12">
              <div className="text-5xl mb-3 opacity-20">💬</div>
              <p className="text-slate-500 text-sm">选择知识图谱后开始对话</p>
            </div>
          )}
          {messages.map((m, i) => (
            <div key={i} className={`flex gap-3 ${m.role === 'user' ? 'flex-row-reverse' : ''}`}>
              <div className={`w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0 text-sm
                ${m.role === 'ai' ? 'text-white' : 'bg-slate-700 text-slate-700'}`}
                style={m.role === 'ai' ? { background: 'linear-gradient(135deg,#8b5cf6,#6366f1)' } : {}}>
                {m.role === 'ai' ? '🤖' : '👤'}
              </div>
              <div className={`max-w-[75%] rounded-xl p-3.5 text-sm leading-relaxed
                ${m.role === 'user'
                  ? 'bg-accent-primary/20 border border-accent-primary/30 text-slate-700'
                  : 'border border-border-card text-slate-700'}`}
                style={m.role === 'ai' ? { background: 'var(--bg-card)' } : {}}>
                <p className="whitespace-pre-wrap">{m.content}</p>
                {streaming && i === messages.length - 1 && m.role === 'ai' && (
                  <span className="inline-block w-1.5 h-4 bg-accent-secondary ml-0.5 animate-pulse" />
                )}
                {m.evidence?.length > 0 && (
                  <div className="mt-3 pt-3 border-t border-border-card space-y-1">
                    <p className="text-xs text-slate-500 mb-1">证据来源：</p>
                    {m.evidence.map((ev, j) => (
                      <div key={j} className="text-xs px-2 py-1 rounded bg-violet-900/20 border border-violet-800/30 text-violet-300">
                        第 {(ev.page_idx || 0) + 1} 页 · {ev.source_text?.slice(0, 60)}...
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          <div ref={msgEndRef} />
        </div>

        {/* Quick prompts */}
        {messages.length <= 1 && sessionId && (
          <div className="px-5 pb-3 flex flex-wrap gap-2">
            {quickPrompts.map(p => (
              <button key={p} onClick={() => send(p)}
                className="text-xs px-3 py-1.5 rounded-full border border-border-card text-slate-400 hover:text-slate-700 hover:border-slate-500 transition-colors">
                {p.slice(0, 14)}...
              </button>
            ))}
          </div>
        )}

        {/* Input */}
        <div className="px-5 py-4 border-t border-border-card flex gap-3 flex-shrink-0"
          style={{ background: 'rgba(248,250,252,0.95)' }}>
          <input
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && !e.shiftKey && send(input)}
            placeholder={sessionId ? '输入问题，Enter 发送...' : '请先选择知识图谱'}
            disabled={!sessionId || streaming}
            className="flex-1 px-4 py-2.5 rounded-lg text-sm border border-border-card text-slate-700 placeholder-slate-600 focus:outline-none focus:border-accent-primary disabled:opacity-40"
            style={{ background: 'var(--bg-card)' }}
          />
          <button
            onClick={() => send(input)}
            disabled={!input.trim() || !sessionId || streaming}
            className="px-4 py-2.5 rounded-lg text-sm font-semibold text-white disabled:opacity-40"
            style={{ background: 'var(--accent-primary)' }}
          >
            发送
          </button>
        </div>
      </div>

      {/* Right panel */}
      <div className="w-80 flex flex-col flex-shrink-0" style={{ background: 'var(--bg-sidebar)' }}>
        <div className="flex items-center gap-2 px-4 py-3.5 border-b border-border-card">
          <span className="text-sm font-semibold text-slate-700">
            {mode === 'rag' ? '检索片段' : '推理过程'}
          </span>
          {streaming && (
            <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-900/40 text-emerald-400 border border-emerald-800/50">
              ● 实时
            </span>
          )}
          {mode === 'rag' && ragChunks.length > 0 && !streaming && (
            <span className="text-xs px-2 py-0.5 rounded-full bg-violet-900/40 text-violet-400 border border-violet-800/50 ml-auto">
              {ragChunks.length} 片段
            </span>
          )}
        </div>

        <div className="flex-1 overflow-y-auto p-4">
          {mode === 'rag' ? (
            ragChunks.length === 0 ? (
              <div className="text-center py-8 text-slate-600 text-xs">
                <p>发送问题后</p>
                <p>此处展示混合检索结果</p>
                <p className="mt-2 text-slate-700">BM25 + 语义向量 → RRF 融合</p>
              </div>
            ) : (
              ragChunks.map((chunk, i) => <ChunkCard key={chunk.chunk_id || i} chunk={chunk} index={i} />)
            )
          ) : (
            steps.length === 0 ? (
              <div className="text-center py-8 text-slate-600 text-xs">
                <p>发送问题后</p>
                <p>此处展示推理步骤</p>
              </div>
            ) : (
              <>
                {steps.map((s, i) => <ToolCard key={i} step={s} />)}
                {streaming && steps.length > 0 && (
                  <p className="text-xs text-slate-500 text-center py-2 status-pulse">生成回答中...</p>
                )}
              </>
            )
          )}
        </div>

        {mode === 'graphrag' && steps.length > 0 && !streaming && (
          <div className="px-4 py-3 border-t border-border-card">
            <p className="text-xs text-slate-500">共调用 {steps.length} 个工具</p>
          </div>
        )}
        {mode === 'rag' && ragChunks.length > 0 && !streaming && (
          <div className="px-4 py-3 border-t border-border-card">
            <p className="text-xs text-slate-500">BM25 + 语义检索 · RRF 融合 · Top-{ragChunks.length}</p>
          </div>
        )}
      </div>
    </div>
  )
}
