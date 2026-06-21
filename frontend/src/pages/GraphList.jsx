import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { listGraphs, deleteGraph } from '../api/client'
import { useToast } from '../context/ToastContext'
import Modal from '../components/common/Modal'

export default function GraphList() {
  const navigate = useNavigate()
  const { addToast } = useToast()
  const [graphs, setGraphs] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [deleteTarget, setDeleteTarget] = useState(null)

  const load = () => {
    listGraphs({ page: 1, page_size: 20 })
      .then(d => { setGraphs(d?.items || d || []); setLoading(false) })
      .catch(() => { setLoading(false) })
  }
  useEffect(load, [])

  const filtered = graphs.filter(g =>
    (g.kg_name || g.source_filename || '').toLowerCase().includes(search.toLowerCase())
  )

  const handleDelete = async () => {
    if (!deleteTarget) return
    try {
      await deleteGraph(deleteTarget.kg_id)
      setGraphs(prev => prev.filter(g => g.kg_id !== deleteTarget.kg_id))
      addToast('图谱已删除', 'success')
    } catch (err) {
      addToast(err.message, 'error', 5000)
    }
    setDeleteTarget(null)
  }

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      <div className="flex items-center gap-4">
        <h1 className="text-2xl font-bold text-slate-800">知识图谱</h1>
        {!loading && (
          <span className="px-2 py-0.5 rounded-full text-xs bg-violet-900/40 text-violet-300 border border-violet-800/50">
            {graphs.length} 个图谱
          </span>
        )}
        <div className="flex-1" />
        <div className="relative">
          <input
            value={search} onChange={e => setSearch(e.target.value)}
            placeholder="搜索图谱..."
            className="pl-8 pr-4 py-2 rounded-lg text-sm border border-border-card text-slate-600 placeholder-slate-600 focus:outline-none focus:border-accent-primary"
            style={{ background: 'var(--bg-card)' }}
          />
          <span className="absolute left-2.5 top-2.5 text-slate-500 text-xs">🔍</span>
        </div>
        <button onClick={() => navigate('/upload')}
          className="px-4 py-2 rounded-lg text-sm font-semibold text-white"
          style={{ background: 'var(--accent-primary)' }}>
          + 上传文档
        </button>
      </div>

      {loading ? (
        <div className="text-center py-16 text-slate-500">加载中...</div>
      ) : filtered.length === 0 ? (
        <div className="text-center py-16">
          <div className="text-5xl mb-3 opacity-20">⬡</div>
          <p className="text-slate-500 text-sm">暂无知识图谱</p>
          <button onClick={() => navigate('/upload')} className="mt-3 text-accent-secondary text-sm hover:underline">
            上传文档开始构建
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-3 gap-4">
          {filtered.map(g => (
            <GraphCard key={g.kg_id} graph={g}
              onExplore={() => navigate(`/graphs/${g.kg_id}`)}
              onChat={() => navigate(`/chat?kg=${g.kg_id}`)}
              onDelete={() => setDeleteTarget(g)}
            />
          ))}
        </div>
      )}

      {deleteTarget && (
        <Modal title="确认删除图谱" onClose={() => setDeleteTarget(null)}>
          <p className="text-sm text-slate-400 mb-4">
            此操作将删除图谱「{deleteTarget.kg_name || deleteTarget.source_filename}」及所有产物文件（nodes.json、edges.json、graph.graphml），
            关联的问答会话历史也将无法继续使用。
          </p>
          <div className="flex gap-3 justify-end">
            <button onClick={() => setDeleteTarget(null)}
              className="px-4 py-2 rounded-lg text-sm border border-border-card text-slate-400 hover:bg-slate-100">
              取消
            </button>
            <button onClick={handleDelete}
              className="px-4 py-2 rounded-lg text-sm font-semibold bg-red-600 hover:bg-red-500 text-white">
              确认删除
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}

function GraphCard({ graph, onExplore, onChat, onDelete }) {
  const [showMenu, setShowMenu] = useState(false)
  const name = graph.kg_name || graph.source_filename || '未知图谱'
  const grounded = graph.grounded_percent != null ? Math.round(graph.grounded_percent) : null

  return (
    <div className="rounded-xl border border-border-card p-5 space-y-4 hover:border-slate-500 transition-colors relative"
      style={{ background: 'var(--bg-card)' }}>
      <div className="flex items-start gap-2">
        <span className="text-xl">📄</span>
        <div className="flex-1 min-w-0">
          <p className="text-sm font-semibold text-slate-800 truncate">{name}</p>
          <p className="text-xs text-slate-500 mt-0.5">
            {graph.created_at ? new Date(graph.created_at).toLocaleDateString('zh-CN') : ''}
          </p>
        </div>
        <div className="relative">
          <button onClick={() => setShowMenu(v => !v)}
            className="w-7 h-7 flex items-center justify-center rounded-md text-slate-500 hover:text-slate-600 hover:bg-slate-100">
            ⋯
          </button>
          {showMenu && (
            <div className="absolute right-0 top-8 z-10 w-44 rounded-lg border border-border-card shadow-xl py-1"
              style={{ background: '#f8fafc' }}>
              {['下载 nodes.json', '下载 edges.json', '下载 graph.graphml'].map(label => (
                <div key={label} className="flex items-center justify-between px-3 py-2 text-xs text-slate-500 cursor-not-allowed">
                  <span>↓ {label}</span>
                  <span className="px-1 py-0.5 rounded text-[10px] bg-slate-800 text-slate-500 border border-slate-700">未开发</span>
                </div>
              ))}
              <hr className="border-border-card my-1" />
              <button onClick={() => { setShowMenu(false); onDelete() }}
                className="w-full text-left px-3 py-2 text-xs text-red-400 hover:bg-red-950/30 transition-colors">
                删除图谱
              </button>
            </div>
          )}
        </div>
      </div>

      <div className="flex gap-5">
        <div>
          <p className="text-xl font-bold text-violet-300">{graph.node_count ?? '—'}</p>
          <p className="text-xs text-slate-500">节点数量</p>
        </div>
        <div>
          <p className="text-xl font-bold text-blue-300">{graph.edge_count ?? '—'}</p>
          <p className="text-xs text-slate-500">边数量</p>
        </div>
        {grounded != null && (
          <div>
            <p className="text-xl font-bold text-emerald-300">{grounded}%</p>
            <p className="text-xs text-slate-500">已对齐</p>
          </div>
        )}
      </div>

      <div className="flex gap-2">
        <button onClick={onExplore}
          className="flex-1 py-2 rounded-lg text-xs font-semibold text-violet-300 border border-violet-800/50 bg-violet-900/20 hover:bg-violet-900/40 transition-colors">
          探索图谱
        </button>
        <button onClick={onChat}
          className="flex-1 py-2 rounded-lg text-xs font-semibold text-blue-300 border border-blue-800/50 bg-blue-900/20 hover:bg-blue-900/40 transition-colors">
          智能问答
        </button>
      </div>
    </div>
  )
}
