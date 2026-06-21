import { useEffect, useRef, useState, useCallback } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { getGraphNodes, getGraphEdges, searchGraph, getNodeRelations } from '../api/client'
import { useToast } from '../context/ToastContext'

const ENTITY_COLORS = {
  Organization: '#6366f1',
  Person:       '#f59e0b',
  Location:     '#10b981',
  Event:        '#ec4899',
  Amount:       '#06b6d4',
  Value:        '#06b6d4',
  Other:        '#64748b',
}
function nodeColor(n) {
  const type = n.entity_type || (n.attributes?.entity_type) || 'Other'
  return ENTITY_COLORS[type] || '#64748b'
}

export default function GraphDetail() {
  const { kgId } = useParams()
  const navigate = useNavigate()
  const { addToast } = useToast()
  const containerRef = useRef()
  const networkRef = useRef()
  const nodesRef = useRef()
  const edgesRef = useRef()

  const [loading, setLoading] = useState(true)
  const [summary, setSummary] = useState({ nodes: 0, edges: 0 })
  const [selected, setSelected] = useState(null)
  const [relations, setRelations] = useState(null)
  const [searchQ, setSearchQ] = useState('')
  const [searching, setSearching] = useState(false)

  useEffect(() => {
    if (!kgId) return
    loadGraph()
  }, [kgId])

  const loadGraph = async () => {
    try {
      const [nodesData, edgesData] = await Promise.all([
        getGraphNodes(kgId, { page_size: 500 }),
        getGraphEdges(kgId, { page_size: 1000 }),
      ])
      const nodes = (nodesData?.items || nodesData || [])
      const edges = (edgesData?.items || edgesData || [])
      setSummary({ nodes: nodes.length, edges: edges.length })
      renderGraph(nodes, edges)
      setLoading(false)
    } catch (err) {
      addToast('加载图谱失败：' + err.message, 'error', 5000)
      setLoading(false)
    }
  }

  const renderGraph = useCallback((nodes, edges) => {
    if (!containerRef.current) return
    Promise.all([import('vis-network'), import('vis-data')]).then(([{ Network }, { DataSet }]) => {
      const visNodes = new DataSet(nodes.map(n => ({
        id: n.node_id,
        label: n.label || n.node_id,
        title: `${n.entity_type || n.attributes?.entity_type || ''}\n${JSON.stringify(n.attributes || {})}`,
        color: {
          background: nodeColor(n) + (n.provisional ? '55' : 'dd'),
          border: nodeColor(n),
          highlight: { background: nodeColor(n), border: '#333' },
        },
        borderDashes: n.provisional ? [4, 2] : false,
        font: { color: '#111111', size: 13 },
        shape: 'ellipse',
      })))

      const validIds = new Set(nodes.map(n => n.node_id))
      const visEdges = new DataSet(
        edges
          .filter(e => validIds.has(e.source_node_id) && validIds.has(e.target_node_id))
          .map((e, i) => ({
            id: i,
            from: e.source_node_id,
            to: e.target_node_id,
            label: e.relation,
            arrows: 'to',
            color: { color: '#555555', highlight: '#6366f1' },
            font: { color: '#333333', size: 11, background: 'white' },
          }))
      )

      nodesRef.current = visNodes
      edgesRef.current = visEdges

      if (networkRef.current) networkRef.current.destroy()
      const h = (containerRef.current.offsetHeight || 600) + 'px'
      const w = (containerRef.current.offsetWidth || 900) + 'px'
      networkRef.current = new Network(
        containerRef.current,
        { nodes: visNodes, edges: visEdges },
        {
          physics: { stabilization: { iterations: 200 }, barnesHut: { gravitationalConstant: -3000 } },
          interaction: { hover: true },
          height: h,
          width: w,
        }
      )
      networkRef.current.on('click', ({ nodes: clicked }) => {
        if (clicked.length) {
          const n = nodes.find(x => x.node_id === clicked[0])
          if (n) {
            setSelected(n)
            getNodeRelations(kgId, n.node_id).then(setRelations).catch(() => setRelations(null))
          }
        } else {
          setSelected(null); setRelations(null)
        }
      })
      networkRef.current.on('doubleClick', ({ nodes: clicked }) => {
        if (!clicked.length) return
        const connectedIds = new Set([clicked[0]])
        visEdges.get().forEach(e => {
          if (e.from === clicked[0]) connectedIds.add(e.to)
          if (e.to   === clicked[0]) connectedIds.add(e.from)
        })
        visNodes.update(visNodes.get().map(n => ({
          id: n.id,
          opacity: connectedIds.has(n.id) ? 1 : 0.15,
        })))
      })
      setTimeout(() => { networkRef.current?.redraw(); networkRef.current?.fit() }, 150)
    })
  }, [kgId])

  const doSearch = async () => {
    if (!searchQ.trim()) return
    setSearching(true)
    try {
      const res = await searchGraph(kgId, searchQ)
      const matchIds = new Set((res?.items || res || []).map(n => n.node_id))
      if (nodesRef.current) {
        nodesRef.current.update(nodesRef.current.get().map(n => ({
          id: n.id,
          opacity: matchIds.size === 0 || matchIds.has(n.id) ? 1 : 0.1,
          borderWidth: matchIds.has(n.id) ? 3 : 1,
        })))
      }
      addToast(`找到 ${matchIds.size} 个匹配节点`, 'info')
    } catch (err) {
      addToast('搜索失败：' + err.message, 'error')
    }
    setSearching(false)
  }

  const resetView = () => {
    networkRef.current?.fit()
    if (nodesRef.current) {
      nodesRef.current.update(nodesRef.current.get().map(n => ({ id: n.id, opacity: 1, borderWidth: 1 })))
    }
    setSearchQ('')
  }

  return (
    <div className="flex flex-col h-full -m-6">
      {/* Toolbar */}
      <div className="flex items-center gap-3 px-4 py-3 border-b border-border-card flex-shrink-0"
        style={{ background: 'rgba(255,255,255,0.95)', borderBottom: '1px solid #e2e8f0' }}>
        <button onClick={() => navigate('/graphs')} className="text-slate-400 hover:text-slate-200 text-sm">← 返回</button>
        <span className="text-slate-600">|</span>
        <span className="text-sm text-slate-600 font-medium">图谱详情</span>
        <span className="text-xs text-slate-500">节点 {summary.nodes} · 边 {summary.edges}</span>
        <div className="flex-1" />
        <div className="flex items-center gap-2">
          <input value={searchQ} onChange={e => setSearchQ(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && doSearch()}
            placeholder="搜索实体..."
            className="px-3 py-1.5 rounded-lg text-sm border border-border-card text-slate-600 placeholder-slate-600 focus:outline-none focus:border-accent-primary w-44"
            style={{ background: 'var(--bg-card)' }} />
          <button onClick={doSearch} disabled={searching}
            className="px-3 py-1.5 rounded-lg text-sm border border-border-card text-slate-600 hover:bg-slate-100 disabled:opacity-40">
            {searching ? '...' : '搜索'}
          </button>
          <button onClick={resetView} className="px-3 py-1.5 rounded-lg text-sm border border-border-card text-slate-400 hover:bg-slate-100">重置</button>
        </div>
        <button onClick={() => navigate(`/chat?kg=${kgId}`)}
          className="px-4 py-1.5 rounded-lg text-sm font-semibold text-white"
          style={{ background: 'var(--accent-primary)' }}>
          开始问答
        </button>
      </div>

      {/* Canvas + Panel */}
      <div className="flex flex-1 overflow-hidden">
        <div className="flex-1 relative" style={{ background: '#ffffff' }}>
          {loading && (
            <div className="absolute inset-0 flex items-center justify-center text-slate-500">
              加载图谱数据...
            </div>
          )}
          <div ref={containerRef} className="w-full h-full" />
        </div>

        {/* Detail panel */}
        <div className="w-72 border-l border-border-card flex flex-col overflow-y-auto flex-shrink-0"
          style={{ background: 'var(--bg-sidebar)' }}>
          {!selected ? (
            <div className="flex items-center justify-center h-full text-center px-6">
              <div>
                <div className="text-4xl mb-3 opacity-20">⬡</div>
                <p className="text-sm text-slate-500">点击节点查看详情</p>
                <p className="text-xs text-slate-600 mt-1">双击节点高亮邻居</p>
              </div>
            </div>
          ) : (
            <div className="p-4 space-y-4">
              <div className="pb-4 border-b border-border-card">
                <p className="text-xs text-slate-500 mb-1">节点详情</p>
                <div className="flex items-center gap-2">
                  <div className="w-3 h-3 rounded-full flex-shrink-0" style={{ background: nodeColor(selected) }} />
                  <h3 className="text-lg font-bold text-slate-800 break-all">{selected.label || selected.node_id}</h3>
                </div>
                <div className="flex flex-wrap gap-1 mt-2">
                  {(selected.entity_type || selected.attributes?.entity_type) && (
                    <span className="px-2 py-0.5 rounded-full text-xs bg-violet-900/40 text-violet-300 border border-violet-800/50">
                      {selected.entity_type || selected.attributes?.entity_type}
                    </span>
                  )}
                  {selected.provisional && (
                    <span className="px-2 py-0.5 rounded-full text-xs bg-slate-800 text-slate-400">待审核</span>
                  )}
                </div>
              </div>

              {selected.attributes && Object.keys(selected.attributes).length > 0 && (
                <div className="space-y-2">
                  <p className="text-xs font-semibold text-slate-400">属性信息</p>
                  {Object.entries(selected.attributes).map(([k, v]) => (
                    <div key={k} className="flex gap-2 text-xs">
                      <span className="text-slate-500 w-20 flex-shrink-0">{k}</span>
                      <span className="text-slate-600 break-all">{String(v)}</span>
                    </div>
                  ))}
                </div>
              )}

              {relations && (
                <div className="space-y-2">
                  <p className="text-xs font-semibold text-slate-400">
                    关联关系 ({(relations.out_edges?.length || 0) + (relations.in_edges?.length || 0)})
                  </p>
                  {(relations.out_edges || []).map((e, i) => (
                    <div key={'out' + i} className="flex items-center gap-2 text-xs p-2 rounded-lg bg-slate-50">
                      <span className="text-violet-400">→</span>
                      <span className="text-slate-500">{e.relation}</span>
                      <span className="text-slate-600 flex-1 truncate">{e.target_label || e.target_node_id}</span>
                    </div>
                  ))}
                  {(relations.in_edges || []).map((e, i) => (
                    <div key={'in' + i} className="flex items-center gap-2 text-xs p-2 rounded-lg bg-slate-50">
                      <span className="text-blue-400">←</span>
                      <span className="text-slate-500">{e.relation}</span>
                      <span className="text-slate-600 flex-1 truncate">{e.source_label || e.source_node_id}</span>
                    </div>
                  ))}
                </div>
              )}

              <button onClick={() => navigate(`/chat?kg=${kgId}`)}
                className="w-full py-2 rounded-lg text-sm font-semibold text-white mt-2"
                style={{ background: 'var(--accent-primary)' }}>
                基于此图谱问答
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
