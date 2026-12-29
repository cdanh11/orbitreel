import type { CheckStatus } from '../lib/api'

const DOT: Record<CheckStatus, string> = {
  ok: 'bg-pos',
  warn: 'bg-warn',
  fail: 'bg-neg',
}

const LABEL: Record<CheckStatus, string> = {
  ok: 'Ổn',
  warn: 'Cảnh báo',
  fail: 'Lỗi',
}

export function StatusDot({ status, label = true }: { status: CheckStatus; label?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2 text-xs whitespace-nowrap">
      <span className={`size-2 rounded-full ${DOT[status]}`} />
      {label ? <span className="text-ink-dim">{LABEL[status]}</span> : null}
    </span>
  )
}
