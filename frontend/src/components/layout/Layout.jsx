import { useState } from 'react'
import { Outlet } from 'react-router-dom'
import Sidebar from './Sidebar'

export default function Layout() {
  const [collapsed, setCollapsed] = useState(false)

  return (
    <div className="flex h-screen overflow-hidden" style={{ background: 'var(--bg-base)' }}>
      {/* Top bar */}
      <div className="fixed top-0 left-0 right-0 h-14 z-20 flex items-center px-4 gap-3 border-b border-border-card"
        style={{ background: 'rgba(255,255,255,0.92)', backdropFilter: 'blur(12px)' }}>
        <button
          onClick={() => setCollapsed(c => !c)}
          className="w-8 h-8 flex items-center justify-center rounded-lg text-slate-500 hover:text-slate-800 hover:bg-slate-100"
        >
          ☰
        </button>
        <div className="w-7 h-7 rounded-lg flex-shrink-0" style={{ background: 'linear-gradient(135deg,#a855f7,#6366f1)' }} />
        <span className="font-bold text-base text-slate-800">GraphRAG Agent</span>
        <div className="flex-1" />
        <div className="w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold text-white"
          style={{ background: 'linear-gradient(135deg,#a855f7,#6d28d9)' }}>
          G
        </div>
      </div>

      {/* Sidebar + Content */}
      <div className="flex flex-1 pt-14">
        <Sidebar collapsed={collapsed} />
        <main className="flex-1 overflow-y-auto p-6" style={{ background: 'var(--bg-base)' }}>
          <Outlet />
        </main>
      </div>
    </div>
  )
}
