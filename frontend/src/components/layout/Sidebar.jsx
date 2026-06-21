import { NavLink } from 'react-router-dom'
import { useState, useEffect } from 'react'
import { getSystemHealth } from '../../api/client'

const NAV = [
  { to: '/',              icon: '▦',  label: '仪表盘' },
  { to: '/upload',        icon: '↑',  label: '文档上传' },
  { to: '/graphs',        icon: '⬡',  label: '知识图谱' },
  { to: '/chat',          icon: '💬', label: '智能问答' },
  { to: '/rag-inspector', icon: '⊙',  label: 'RAG 检视器' },
  { to: '/history',       icon: '☰',  label: '历史记录' },
]

export default function Sidebar({ collapsed }) {
  const [health, setHealth] = useState(null)

  useEffect(() => {
    getSystemHealth().then(setHealth).catch(() => setHealth(null))
  }, [])

  return (
    <aside
      className="flex flex-col h-full border-r border-border-card transition-all duration-200"
      style={{ background: 'var(--bg-sidebar)', width: collapsed ? 64 : 200 }}
    >
      <nav className="flex-1 py-4 flex flex-col gap-1 px-2">
        {NAV.map(item => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.to === '/'}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-colors
               ${isActive
                 ? 'bg-accent-primary/15 text-accent-primary border-l-2 border-accent-primary ml-0 pl-2.5'
                 : 'text-slate-500 hover:text-slate-800 hover:bg-slate-100'}`
            }
          >
            <span className="text-base w-5 text-center flex-shrink-0">{item.icon}</span>
            {!collapsed && <span className="truncate">{item.label}</span>}
          </NavLink>
        ))}
      </nav>

      {!collapsed && (
        <div className="p-3 mx-2 mb-4 rounded-lg border border-border-card" style={{ background: 'var(--bg-card)' }}>
          <p className="text-xs text-slate-600 mb-2 font-medium">系统状态</p>
          {[
            { label: 'DeepSeek API', key: 'llm' },
            { label: 'MinerU 服务',  key: 'mineru' },
            { label: '存储',          key: 'storage' },
          ].map(s => {
            const ok = health ? health[s.key] !== false : null
            return (
              <div key={s.label} className="flex items-center gap-2 text-xs text-slate-600 mb-1">
                <span className={`w-1.5 h-1.5 rounded-full flex-shrink-0 ${ok === null ? 'bg-slate-600' : ok ? 'bg-emerald-400' : 'bg-red-400'}`} />
                {s.label}
              </div>
            )
          })}
        </div>
      )}
    </aside>
  )
}
