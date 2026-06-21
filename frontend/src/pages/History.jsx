import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { listJobs, deleteGraph } from '../api/client'
import { useToast } from '../context/ToastContext'
import Badge from '../components/common/Badge'
import Modal from '../components/common/Modal'

const STATE_OPTS = ['全部', 'done', 'parsing', 'extracting', 'building', 'failed', 'pending']
const STATE_LABELS = { done: '已完成', parsing: '解析中', extracting: '抽取中', building: '构建中', failed: '失败', pending: '排队中' }

export default function History() {
  const navigate = useNavigate()
  const { addToast } = useToast()
  const [jobs, setJobs] = useState([])
  const [loading, setLoading] = useState(true)
  const [search, setSearch] = useState('')
  const [stateFilter, setStateFilter] = useState('全部')
  const [page, setPage] = useState(1)
  const [total, setTotal] = useState(0)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [menuOpen, setMenuOpen] = useState(null)
  const PAGE_SIZE = 15

  const load = () => {
    const params = { page, page_size: PAGE_SIZE }
    if (stateFilter !== '全部') params.state = stateFilter
    listJobs(params).then(d => {
      setJobs(d?.items || d || [])
      setTotal(d?.total || 0)
      setLoading(false)
    }).catch(() => setLoading(false))
  }
  useEffect(() => { setLoading(true); load() }, [page, stateFilter])

  const filtered = jobs.filter(j =>
    (j.options?.kg_name || j.file_id || '').toLowerCase().includes(search.toLowerCase())
  )

  const handleDelete = async () => {
    if (!deleteTarget?.kg_id) return
    try {
      await deleteGraph(deleteTarget.kg_id)
      setJobs(prev => prev.filter(j => j.job_id !== deleteTarget.job_id))
      addToast('已删除', 'success')
    } catch (err) {
      addToast(err.message, 'error', 5000)
    }
    setDeleteTarget(null)
  }

  return (
    <div className="max-w-6xl mx-auto space-y-5" onClick={() => setMenuOpen(null)}>
      <div className="flex items-center gap-4">
        <h1 className="text-2xl font-bold text-slate-800">历史记录</h1>
        <span className="text-xs text-slate-500">{total} 条记录</span>
      </div>

      {/* Filter bar */}
      <div className="flex items-center gap-3 flex-wrap">
        <div className="relative">
          <input value={search} onChange={e => setSearch(e.target.value)}
            placeholder="搜索文件名..."
            className="pl-8 pr-4 py-2 rounded-lg text-sm border border-border-card text-slate-600 placeholder-slate-600 focus:outline-none focus:border-accent-primary"
            style={{ background: 'var(--bg-card)' }} />
          <span className="absolute left-2.5 top-2.5 text-slate-500 text-xs">🔍</span>
        </div>
        <div className="flex gap-1">
          {STATE_OPTS.map(s => (
            <button key={s} onClick={() => { setStateFilter(s); setPage(1) }}
              className={`px-3 py-1.5 rounded-lg text-xs transition-colors
                ${stateFilter === s ? 'text-white' : 'border border-border-card text-slate-400 hover:text-slate-200 hover:bg-slate-100'}`}
              style={stateFilter === s ? { background: 'var(--accent-primary)' } : {}}>
              {STATE_LABELS[s] || s}
            </button>
          ))}
        </div>
        <div className="flex-1" />
        <button onClick={() => navigate('/upload')}
          className="px-4 py-2 rounded-lg text-sm font-semibold text-white"
          style={{ background: 'var(--accent-primary)' }}>
          + 上传文档
        </button>
      </div>

      {/* Table */}
      <div className="rounded-xl border border-border-card overflow-hidden" style={{ background: 'var(--bg-card)' }}>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-border-card" style={{ background: '#f1f5f9' }}>
              {['任务 ID','文件名','状态','节点','边','处理时间','操作'].map(h => (
                <th key={h} className="text-left px-4 py-3 text-xs font-medium text-slate-400">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={7} className="text-center py-12 text-slate-500">加载中...</td></tr>
            ) : filtered.length === 0 ? (
              <tr><td colSpan={7} className="text-center py-12">
                <div className="text-3xl mb-2 opacity-20">📋</div>
                <p className="text-slate-500 text-sm">暂无记录</p>
              </td></tr>
            ) : filtered.map(job => (
              <tr key={job.job_id} className="border-b border-slate-800/50 hover:bg-slate-50 transition-colors">
                <td className="px-4 py-3.5 text-slate-500 font-mono text-xs">{job.job_id?.slice(0, 8)}...</td>
                <td className="px-4 py-3.5 text-slate-600 max-w-[200px]">
                  <p className="truncate">{job.options?.kg_name || job.file_id?.slice(0, 8) || '—'}</p>
                </td>
                <td className="px-4 py-3.5"><Badge state={job.state} /></td>
                <td className="px-4 py-3.5 text-slate-400">{job.node_count ?? '—'}</td>
                <td className="px-4 py-3.5 text-slate-400">{job.edge_count ?? '—'}</td>
                <td className="px-4 py-3.5 text-slate-500 text-xs">
                  {job.created_at ? new Date(job.created_at).toLocaleString('zh-CN', { dateStyle: 'short', timeStyle: 'short' }) : '—'}
                </td>
                <td className="px-4 py-3.5">
                  <div className="relative" onClick={e => e.stopPropagation()}>
                    <button onClick={() => setMenuOpen(menuOpen === job.job_id ? null : job.job_id)}
                      className="px-2 py-1 rounded text-slate-400 hover:text-slate-200 hover:bg-slate-100 text-base">
                      ⋯
                    </button>
                    {menuOpen === job.job_id && (
                      <div className="absolute right-0 z-20 w-40 rounded-lg border border-border-card shadow-xl py-1"
                        style={{ background: '#f8fafc' }}>
                        {job.state === 'done' && job.kg_id && <>
                          <button onClick={() => navigate(`/graphs/${job.kg_id}`)}
                            className="w-full text-left px-3 py-2 text-xs text-slate-600 hover:bg-slate-100">
                            ⬡ 探索图谱
                          </button>
                          <button onClick={() => navigate(`/chat?kg=${job.kg_id}`)}
                            className="w-full text-left px-3 py-2 text-xs text-slate-600 hover:bg-slate-100">
                            💬 开始问答
                          </button>
                          <div className="flex items-center justify-between px-3 py-2 text-xs text-slate-500 cursor-not-allowed">
                            <span>↓ nodes.json</span>
                            <span className="px-1 py-0.5 rounded text-[10px] bg-slate-800 text-slate-500 border border-slate-700">未开发</span>
                          </div>
                          <div className="flex items-center justify-between px-3 py-2 text-xs text-slate-500 cursor-not-allowed">
                            <span>↓ edges.json</span>
                            <span className="px-1 py-0.5 rounded text-[10px] bg-slate-800 text-slate-500 border border-slate-700">未开发</span>
                          </div>
                          <hr className="border-border-card my-1" />
                        </>}
                        {job.state === 'failed' && (
                          <button className="w-full text-left px-3 py-2 text-xs text-amber-400 hover:bg-slate-100">
                            查看错误详情
                          </button>
                        )}
                        {job.kg_id && (
                          <button onClick={() => { setMenuOpen(null); setDeleteTarget(job) }}
                            className="w-full text-left px-3 py-2 text-xs text-red-400 hover:bg-red-950/30">
                            删除记录
                          </button>
                        )}
                      </div>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      {total > PAGE_SIZE && (
        <div className="flex items-center justify-center gap-2 text-sm text-slate-400">
          <button onClick={() => setPage(p => Math.max(1, p - 1))} disabled={page === 1}
            className="px-3 py-1.5 rounded border border-border-card hover:bg-slate-100 disabled:opacity-30">«</button>
          <span>{page} / {Math.ceil(total / PAGE_SIZE)}</span>
          <button onClick={() => setPage(p => p + 1)} disabled={page * PAGE_SIZE >= total}
            className="px-3 py-1.5 rounded border border-border-card hover:bg-slate-100 disabled:opacity-30">»</button>
        </div>
      )}

      {deleteTarget && (
        <Modal title="确认删除" onClose={() => setDeleteTarget(null)}>
          <p className="text-sm text-slate-400 mb-4">
            此操作将删除图谱及所有产物文件，关联的问答会话历史也将无法继续使用。确认删除「{deleteTarget.options?.kg_name || deleteTarget.file_id?.slice(0, 8)}」？
          </p>
          <div className="flex gap-3 justify-end">
            <button onClick={() => setDeleteTarget(null)}
              className="px-4 py-2 rounded-lg text-sm border border-border-card text-slate-400 hover:bg-slate-100">取消</button>
            <button onClick={handleDelete}
              className="px-4 py-2 rounded-lg text-sm font-semibold bg-red-600 hover:bg-red-500 text-white">确认删除</button>
          </div>
        </Modal>
      )}
    </div>
  )
}
