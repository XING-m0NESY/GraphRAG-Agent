const API_BASE = '/api/v1'
const FLASK_BASE = '/api/jobs'

async function request(url, options = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...options.headers },
    ...options,
  })
  const json = await res.json().catch(() => ({}))
  if (!res.ok || (json.code !== undefined && json.code !== 0)) {
    throw new Error(json.msg || json.detail || json.error || `HTTP ${res.status}`)
  }
  return json.data !== undefined ? json.data : json
}

// Documents
export const uploadDocument = (formData) =>
  fetch(`${API_BASE}/documents/upload`, { method: 'POST', body: formData })
    .then(r => {
      if (!r.ok && r.status === 0) throw new Error('无法连接后端服务，请确认后端已启动')
      return r.json().catch(() => { throw new Error(`服务器返回非 JSON 响应 (HTTP ${r.status})`) })
    })
    .then(j => { if (j.code !== 0) throw new Error(j.msg || j.detail); return j.data })

// Index jobs
export const createIndexJob = (fileId, options = {}) =>
  request(`${API_BASE}/index/jobs`, {
    method: 'POST',
    body: JSON.stringify({ file_id: fileId, options }),
  })

export const getJob = (jobId) => request(`${API_BASE}/index/jobs/${jobId}`)
export const listJobs = (params = {}) => {
  const q = new URLSearchParams(params).toString()
  return request(`${API_BASE}/index/jobs${q ? '?' + q : ''}`)
}

// Knowledge graphs
export const listGraphs = (params = {}) => {
  const q = new URLSearchParams(params).toString()
  return request(`${API_BASE}/kg${q ? '?' + q : ''}`)
}
export const getGraphNodes = (kgId, params = {}) => {
  const q = new URLSearchParams(params).toString()
  return request(`${API_BASE}/kg/${kgId}/nodes${q ? '?' + q : ''}`)
}
export const getGraphEdges = (kgId, params = {}) => {
  const q = new URLSearchParams(params).toString()
  return request(`${API_BASE}/kg/${kgId}/edges${q ? '?' + q : ''}`)
}
export const searchGraph = (kgId, q) =>
  request(`${API_BASE}/kg/${kgId}/search?q=${encodeURIComponent(q)}`)
export const getNodeRelations = (kgId, nodeId) =>
  request(`${API_BASE}/kg/${kgId}/nodes/${nodeId}/relations`)
export const getGraphPath = (kgId, from, to) =>
  request(`${API_BASE}/kg/${kgId}/path?from_node=${from}&to_node=${to}`)
export const deleteGraph = (kgId) =>
  request(`${API_BASE}/kg/${kgId}`, { method: 'DELETE' })
export const getGraphSource = (kgId, docId) =>
  request(`${API_BASE}/kg/${kgId}/source/${docId}`)

// QA
export const createSession = (kgId, sessionName, mode = 'graphrag') =>
  request(`${API_BASE}/qa/sessions`, {
    method: 'POST',
    body: JSON.stringify({ kg_id: kgId, session_name: sessionName, mode }),
  })
export const listSessions = (params = {}) => {
  const q = new URLSearchParams(params).toString()
  return request(`${API_BASE}/qa/sessions${q ? '?' + q : ''}`)
}
export const deleteSession = (sessionId) =>
  request(`${API_BASE}/qa/sessions/${sessionId}`, { method: 'DELETE' })
export const getSessionTurns = (sessionId) =>
  request(`${API_BASE}/qa/sessions/${sessionId}/turns`)

// RAG Inspector
export const getRagChunks = (kgId, params = {}) => {
  const q = new URLSearchParams(params).toString()
  return request(`${API_BASE}/rag/${kgId}/chunks${q ? '?' + q : ''}`)
}
export const ragRetrieve = (kgId, query, topK = 5) =>
  request(`${API_BASE}/rag/${kgId}/retrieve`, {
    method: 'POST',
    body: JSON.stringify({ query, top_k: topK }),
  })

// System
export const getSystemHealth = () => request(`${API_BASE}/system/health`)

// Flask SSE URL (used with EventSource directly, legacy)
export const getJobEventsUrl = (jobId) => `${FLASK_BASE}/${jobId}/events`

// SSE for QA ask (POST + ReadableStream)
export async function* askQuestion(sessionId, question) {
  const res = await fetch(`${API_BASE}/qa/sessions/${sessionId}/ask`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, stream: true }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buf = ''
  let currentEvent = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    const lines = buf.split('\n')
    buf = lines.pop()
    for (const line of lines) {
      if (line.startsWith('event:')) {
        currentEvent = line.slice(6).trim()
      } else if (line.startsWith('data:')) {
        const data = line.slice(5).trim()
        if (data && data !== '[DONE]') {
          try { yield { event: currentEvent, data: JSON.parse(data) } } catch { /* skip */ }
        }
      }
    }
  }
}
