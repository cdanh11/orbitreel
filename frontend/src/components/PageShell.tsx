import type { ReactNode } from 'react'
import { FrameMark } from './FrameMark'

export function PageShell({
  title,
  subtitle,
  badge,
  actions,
  children,
}: {
  title: string
  subtitle?: string
  badge?: ReactNode
  actions?: ReactNode
  children?: ReactNode
}) {
  return (
    <div className="mx-auto max-w-[1440px] px-8 py-7">
      <header className="mb-7 flex flex-wrap items-start justify-between gap-4 border-b border-edge/70 pb-5">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[26px] leading-[1.15] font-medium tracking-tight text-ink">{title}</h1>
            {badge}
          </div>
          {subtitle ? <p className="mt-1.5 max-w-prose text-sm text-ink-dim">{subtitle}</p> : null}
        </div>
        {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
      </header>
      {children}
    </div>
  )
}

export function EmptyState({ lead, detail, frameLabel }: { lead: string; detail: string; frameLabel?: string }) {
  return (
    <div className="flex flex-col items-center rounded-xl border border-dashed border-edge bg-panel px-8 py-12 text-center">
      <div className="w-40">
        <FrameMark label={frameLabel} />
      </div>
      <p className="mt-6 text-sm font-medium text-ink">{lead}</p>
      <p className="mt-2 max-w-md text-sm text-ink-dim">{detail}</p>
    </div>
  )
}
