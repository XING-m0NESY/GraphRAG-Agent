import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { listJobs, listGraphs, getSystemHealth } from '../api/client'
import Badge from '../components/common/Badge'

const STAT_ICONS = { docs: '📄', nodes: '⬡', edges: '⟶', rate: '✓' }

function StatCard({ icon, label, value, sub }) {
  return (
    <div className="rounded-xl border border-border-card p-5 flex flex-col gap-3" style={{ background: 'var(--bg-card)' }}>
      <div className="flex items-center justify-between">
        <span className="text-xs text-slate-400 font-medium">{label}</span>
        <span className="text-lg">{icon}</span>
      </div>
      <div className="flex items-end gap-1">
        <span className="text-3xl font-bold text-slate-800">{value}</span>
        {sub && <span className="text-sm text-slate-500 mb-1">{sub}</span>}
      </div>
    </div>
  )
}

function formatDuration(job) {
  const start = job.started_at ? new Date(job.started_at) : null
  const end = job.completed_at ? new Date(job.completed_at) : null
  if (!start) return null
  const ms = (end || new Date()) - start
  const s = Math.floor(ms / 1000)
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  const rem = s % 60
  return rem > 0 ? `${m}m${rem}s` : `${m}m`
}

export default function Dashboard() {
  const navigate = useNavigate()
  const [jobs, setJobs] = useState([])
  const [kgTotal, setKgTotal] = useState(0)
  const [health, setHealth] = useState({})
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    Promise.allSettled([
      listJobs({ page_size: 5 }),
      listGraphs({ page_size: 1 }),
      getSystemHealth(),
    ]).then(([j, g, h]) => {
      if (j.status === 'fulfilled') setJobs(j.value?.items || j.value || [])
      if (g.status === 'fulfilled') setKgTotal(g.value?.total || 0)
      if (h.status === 'fulfilled') setHealth(h.value || {})
      setLoading(false)
    })
  }, [])

  const doneJobs = jobs.filter(j => j.state === 'done')
  const successRate = jobs.length ? Math.round((doneJobs.length / jobs.length) * 100) : 0

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      {/* Hero */}
      <div className="rounded-xl border border-border-card p-6 flex items-center justify-between"
        style={{ background: 'linear-gradient(135deg,#ede9fe,#e0e7ff)' }}>
        <div>
          <h1 className="text-2xl font-bold text-slate-800 mb-1">GraphRAG Agent</h1>
          <p className="text-slate-400 text-sm">上传文档 → 知识图谱构建 → 智能问答</p>
        </div>
        <button
          onClick={() => navigate('/upload')}
          className="px-5 py-2.5 rounded-lg font-semibold text-sm text-white transition-all hover:brightness-110"
          style={{ background: 'var(--accent-primary)' }}
        >
          + 上传新文档
        </button>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-4 gap-4">
        <StatCard icon="📄" label="已处理文档" value={loading ? '—' : jobs.length} sub="个" />
        <StatCard icon="⬡" label="知识图谱" value={loading ? '—' : kgTotal} sub="个" />
        <StatCard icon="✓" label="处理成功率" value={loading ? '—' : successRate + '%'} />
        <StatCard icon="⟶" label="已完成任务" value={loading ? '—' : doneJobs.length} sub="个" />
      </div>

      {/* Recent tasks + System status */}
      <div className="grid grid-cols-5 gap-4">
        <div className="col-span-3 rounded-xl border border-border-card overflow-hidden" style={{ background: 'var(--bg-card)' }}>
          <div className="flex items-center justify-between px-5 py-4 border-b border-border-card">
            <h2 className="text-sm font-semibold text-slate-700">最近任务</h2>
            <button onClick={() => navigate('/history')} className="text-xs text-accent-secondary hover:underline">查看全部</button>
          </div>
          <div>
            {loading ? (
              <p className="text-center py-8 text-slate-500 text-sm">加载中...</p>
            ) : jobs.length === 0 ? (
              <p className="text-center py-8 text-slate-500 text-sm">暂无任务，<button className="text-accent-secondary hover:underline" onClick={() => navigate('/upload')}>上传文档</button>开始</p>
            ) : jobs.map(job => (
              <div key={job.job_id || job.id} className="flex items-center gap-3 px-5 py-3.5 border-b border-border-card last:border-0 hover:bg-slate-50 transition-colors">
                <span className="text-lg">📄</span>
                <span className="flex-1 text-sm text-slate-600 truncate">{job.options?.kg_name || job.file_id?.slice(0, 8) || '未知文件'}</span>
                <Badge state={job.state} />
                {formatDuration(job) && (
                  <span className="text-xs text-slate-400 flex-shrink-0 tabular-nums">
                    ⏱ {formatDuration(job)}
                  </span>
                )}
                <span className="text-xs text-slate-500 flex-shrink-0">
                  {job.created_at ? new Date(job.created_at).toLocaleDateString('zh-CN') : ''}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="col-span-2 rounded-xl border border-border-card p-5" style={{ background: 'var(--bg-card)' }}>
          <h2 className="text-sm font-semibold text-slate-700 mb-4">系统状态</h2>
          {[
            { label: 'DeepSeek API', key: 'deepseek_api' },
            { label: 'MinerU 服务',  key: 'mineru_api' },
            { label: '本地存储',      key: 'storage' },
          ].map(s => {
            const val = (health.dependencies ?? health)[s.key]
            const ok = val === 'ok' || val === 'configured'
            return (
              <div key={s.label} className="flex items-center gap-3 py-3 border-b border-border-card last:border-0">
                <span className={`w-2 h-2 rounded-full flex-shrink-0 ${ok ? 'bg-emerald-400' : 'bg-red-400'}`} />
                <span className="text-sm text-slate-600 flex-1">{s.label}</span>
                <span className={`text-xs ${ok ? 'text-emerald-400' : 'text-red-400'}`}>{ok ? '正常' : '异常'}</span>
              </div>
            )
          })}
          <div className="mt-4 pt-4 border-t border-border-card space-y-2">
            {[
              { label: '上传文档', onClick: () => navigate('/upload') },
              { label: '查看图谱', onClick: () => navigate('/graphs') },
              { label: '开始问答', onClick: () => navigate('/chat') },
            ].map(a => (
              <button key={a.label} onClick={a.onClick}
                className="w-full text-left px-3 py-2 rounded-lg text-sm text-slate-600 hover:bg-slate-100 border border-border-card transition-colors">
                {a.label} →
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}
