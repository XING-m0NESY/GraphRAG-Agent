import { useState, useRef, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { uploadDocument, createIndexJob, getJob } from '../api/client'
import { useToast } from '../context/ToastContext'

const ALLOWED = ['pdf', 'docx', 'pptx', 'txt', 'md', 'png', 'jpg', 'jpeg']

const STAGE_LABEL = {
  pending:    '任务排队中',
  parsing:    'MinerU 解析中',
  extracting: '实体抽取中',
  building:   '构建知识图谱',
  indexing:   'RAG 索引中',
  done:       '处理完成',
  failed:     '处理失败',
}

function validate(file) {
  const ext = file.name.split('.').pop().toLowerCase()
  if (!ALLOWED.includes(ext)) return `不支持的格式：${ext}`
  if (file.size > 100 * 1024 * 1024) return '文件超过 100MB 限制'
  return null
}

function stateColor(state) {
  if (state === 'done') return 'text-emerald-400'
  if (state === 'failed') return 'text-red-400'
  return 'text-blue-400'
}

function ProgressBar({ pct, state }) {
  const color = state === 'done' ? 'bg-emerald-500' : state === 'failed' ? 'bg-red-500' : 'bg-blue-500'
  return (
    <div className="h-1.5 rounded-full bg-slate-700 overflow-hidden">
      <div className={`h-full transition-all duration-500 rounded-full ${color}`} style={{ width: `${pct || 0}%` }} />
    </div>
  )
}

export default function Upload() {
  const navigate = useNavigate()
  const { addToast } = useToast()
  const [files, setFiles] = useState([])
  const [dragging, setDragging] = useState(false)
  const [processing, setProcessing] = useState(false)
  const [tasks, setTasks] = useState([])
  const fileRef = useRef()
  const pollRef = useRef()

  const addFiles = useCallback((incoming) => {
    const mapped = Array.from(incoming).map(f => ({ file: f, error: validate(f) }))
    setFiles(prev => {
      const existing = new Set(prev.map(x => x.file.name))
      return [...prev, ...mapped.filter(x => !existing.has(x.file.name))]
    })
  }, [])

  const onDrop = (e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files) }
  const removeFile = (name) => setFiles(f => f.filter(x => x.file.name !== name))

  const updateTask = (fileName, patch) => {
    setTasks(prev => prev.map(t => t.fileName === fileName ? { ...t, ...patch } : t))
  }

  const startProcessing = async () => {
    const valid = files.filter(f => !f.error)
    if (!valid.length) return
    setProcessing(true)

    // Init task list
    const initial = valid.map(({ file }) => ({
      fileName: file.name,
      fileId: null,
      jobId: null,
      state: 'uploading',
      detail: '上传中...',
      progress: 2,
      kgId: null,
      errorStep: null,
    }))
    setTasks(initial)

    // Upload all files and create jobs sequentially
    const jobIds = []
    for (const { file } of valid) {
      try {
        const fd = new FormData()
        fd.append('file', file)
        const data = await uploadDocument(fd)
        const fileId = data.file_id
        updateTask(file.name, { fileId, state: 'pending', detail: '创建索引任务...', progress: 5 })

        const job = await createIndexJob(fileId, { kg_name: file.name })
        updateTask(file.name, { jobId: job.job_id, state: 'pending', detail: '任务排队中', progress: 8 })
        jobIds.push({ fileName: file.name, jobId: job.job_id })
      } catch (err) {
        updateTask(file.name, { state: 'failed', detail: err.message, progress: 0 })
        addToast(`${file.name} 上传失败：${err.message}`, 'error', 5000)
      }
    }

    if (!jobIds.length) {
      setProcessing(false)
      return
    }

    // Poll all jobs
    pollRef.current = setInterval(async () => {
      const pending = jobIds.filter(({ jobId }) => jobId)
      let allDone = true

      for (const { fileName, jobId } of pending) {
        try {
          const job = await getJob(jobId)
          const pct = job.progress?.percent ?? 0
          const detail = job.state === 'failed'
            ? (job.error?.message || STAGE_LABEL[job.state])
            : (job.progress?.step_detail || STAGE_LABEL[job.state] || job.state)
          updateTask(fileName, {
            state: job.state,
            detail,
            progress: pct,
            kgId: job.kg_id || null,
            errorStep: job.error?.step || null,
          })
          if (job.state !== 'done' && job.state !== 'failed') allDone = false
        } catch {
          allDone = false
        }
      }

      if (allDone) {
        clearInterval(pollRef.current)
        setProcessing(false)
      }
    }, 3000)
  }

  const allDone = tasks.length > 0 && tasks.every(t => t.state === 'done' || t.state === 'failed')
  const anyProcessing = processing || (tasks.length > 0 && !allDone)

  if (tasks.length > 0) {
    return (
      <div className="max-w-4xl mx-auto space-y-6">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-slate-800">文档处理中</h1>
          {allDone && (
            <button
              onClick={() => { setTasks([]); setFiles([]); setProcessing(false) }}
              className="px-4 py-2 rounded-lg text-sm border border-border-card text-slate-400 hover:bg-slate-100"
            >
              继续上传
            </button>
          )}
        </div>

        <div className="rounded-xl border border-border-card overflow-hidden" style={{ background: 'var(--bg-card)' }}>
          <div className="px-5 py-3 border-b border-border-card">
            <span className="text-sm font-medium text-slate-500">
              共 {tasks.length} 个文件 · 完成 {tasks.filter(t => t.state === 'done').length} · 失败 {tasks.filter(t => t.state === 'failed').length}
            </span>
          </div>

          {tasks.map(task => (
            <div key={task.fileName} className="px-5 py-4 border-b border-border-card last:border-0">
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm text-slate-700 font-medium truncate max-w-xs">{task.fileName}</span>
                <span className={`text-xs font-semibold ${stateColor(task.state)}`}>
                  {STAGE_LABEL[task.state] || task.state}
                </span>
              </div>

              <ProgressBar pct={task.progress} state={task.state} />

              <div className="flex items-center justify-between mt-1.5">
                <span className="text-xs text-slate-500 truncate">{task.detail}</span>
                <span className="text-xs text-slate-500 ml-2 flex-shrink-0">{Math.round(task.progress || 0)}%</span>
              </div>

              {task.state === 'failed' && task.errorStep && (
                <p className="text-xs text-red-400 mt-1">失败步骤：{task.errorStep}</p>
              )}

              {task.state === 'done' && task.kgId && (
                <div className="flex gap-2 mt-2">
                  <button
                    onClick={() => navigate(`/graphs/${task.kgId}`)}
                    className="px-3 py-1 rounded text-xs font-semibold text-white"
                    style={{ background: 'var(--accent-primary)' }}
                  >
                    查看图谱
                  </button>
                  <button
                    onClick={() => navigate('/chat')}
                    className="px-3 py-1 rounded text-xs border border-border-card text-slate-600 hover:bg-slate-100"
                  >
                    开始问答
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    )
  }

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <h1 className="text-2xl font-bold text-slate-800">上传文档</h1>

      <div
        onDrop={onDrop}
        onDragOver={e => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onClick={() => fileRef.current.click()}
        className={`rounded-xl border-2 border-dashed p-12 text-center cursor-pointer transition-colors
          ${dragging ? 'border-accent-primary bg-accent-primary/5' : 'border-border-card hover:border-slate-500'}`}
        style={{ background: 'var(--bg-card)' }}
      >
        <div className="text-5xl mb-4 opacity-60">📁</div>
        <p className="text-slate-700 font-semibold mb-2">拖拽文件到此处，或点击选择</p>
        <p className="text-slate-500 text-sm mb-4">支持 PDF · DOCX · PPTX · TXT · MD · PNG · JPG</p>
        <p className="text-slate-600 text-xs">单文件最大 100MB · 批量最多 10 个文件</p>
        <input ref={fileRef} type="file" multiple className="hidden"
          accept=".pdf,.docx,.pptx,.txt,.md,.png,.jpg,.jpeg"
          onChange={e => addFiles(e.target.files)} />
      </div>

      {files.length > 0 && (
        <div className="rounded-xl border border-border-card overflow-hidden" style={{ background: 'var(--bg-card)' }}>
          <div className="px-5 py-3 border-b border-border-card">
            <span className="text-sm text-slate-700 font-medium">已选文件 ({files.length})</span>
          </div>
          {files.map(({ file, error }) => (
            <div key={file.name} className={`flex items-center gap-3 px-5 py-3 border-b border-border-card last:border-0
              ${error ? 'bg-red-950/20' : ''}`}>
              <span className="text-lg">{['png','jpg','jpeg'].includes(file.name.split('.').pop().toLowerCase()) ? '🖼️' : '📄'}</span>
              <div className="flex-1 min-w-0">
                <p className="text-sm text-slate-700 truncate">{file.name}</p>
                {error ? <p className="text-xs text-red-400">{error}</p>
                       : <p className="text-xs text-slate-500">{(file.size / 1024 / 1024).toFixed(1)} MB</p>}
              </div>
              <button onClick={() => removeFile(file.name)} className="text-slate-600 hover:text-red-400 text-sm">✕</button>
            </div>
          ))}
        </div>
      )}

      <button
        onClick={startProcessing}
        disabled={!files.some(f => !f.error)}
        className="w-full py-3 rounded-lg font-semibold text-white transition-all hover:brightness-110 disabled:opacity-40 disabled:cursor-not-allowed"
        style={{ background: 'var(--accent-primary)' }}
      >
        开始处理 {files.filter(f => !f.error).length > 0 ? `(${files.filter(f => !f.error).length} 个文件)` : ''}
      </button>
    </div>
  )
}
