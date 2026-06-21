const STATE_MAP = {
  done:        { bg: 'bg-emerald-950', text: 'text-emerald-400', label: '已完成' },
  parsing:     { bg: 'bg-blue-950',    text: 'text-blue-400',    label: '解析中' },
  extracting:  { bg: 'bg-violet-950',  text: 'text-violet-400',  label: '抽取中' },
  building:    { bg: 'bg-amber-950',   text: 'text-amber-400',   label: '构建中' },
  failed:      { bg: 'bg-red-950',     text: 'text-red-400',     label: '失败' },
  pending:     { bg: 'bg-stone-900',   text: 'text-stone-400',   label: '排队中' },
}

export default function Badge({ state, label }) {
  const cfg = STATE_MAP[state] || { bg: 'bg-slate-800', text: 'text-slate-400', label: state }
  return (
    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${cfg.bg} ${cfg.text}`}>
      {label || cfg.label}
    </span>
  )
}
