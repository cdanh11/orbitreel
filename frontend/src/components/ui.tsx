import type {
  ButtonHTMLAttributes,
  HTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
} from 'react'

const controlClass =
  'h-9 w-full rounded-lg border border-edge bg-raised px-3 text-sm text-ink outline-none ' +
  'placeholder:text-ink-mute transition-colors duration-150 focus:border-accent'

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1.5 flex items-baseline justify-between gap-2 text-xs text-ink-dim">
        <span>{label}</span>
        {hint ? <span className="text-[11px] text-ink-mute">{hint}</span> : null}
      </span>
      {children}
    </label>
  )
}

export type ButtonVariant = 'primary' | 'ghost' | 'quiet' | 'danger' | 'ai' | 'success' | 'subtle'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: 'sm' | 'md' | 'lg'
}

export function Button({ variant = 'ghost', size = 'md', className = '', ...rest }: ButtonProps) {
  const base =
    'inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg text-sm transition-[color,background-color,border-color,opacity,transform] duration-150 ' +
    'active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50'
  const sizeStyles = {
    sm: 'h-7 px-2.5 text-xs',
    md: 'h-9 px-3.5',
    lg: 'h-10 px-4',
  }[size]
  const variantStyles: Record<ButtonVariant, string> = {
    primary: 'bg-accent font-medium text-deep hover:bg-accent/90',
    ghost: 'border border-edge bg-panel text-ink hover:border-ink-mute hover:bg-raised',
    quiet: 'text-ink-dim hover:bg-raised hover:text-ink',
    subtle: 'border border-edge/70 bg-raised/80 text-ink hover:border-ink-mute hover:bg-raised',
    danger: 'border border-neg/25 bg-neg/10 text-neg hover:bg-neg/20',
    ai: 'bg-ai font-medium text-ink hover:bg-ai/90',
    success: 'bg-pos font-medium text-deep hover:bg-pos/90',
  }
  return <button className={`${base} ${sizeStyles} ${variantStyles[variant]} ${className}`.trim()} {...rest} />
}

export type BadgeTone = 'amber' | 'violet' | 'emerald' | 'red' | 'neutral'

export function Badge({
  tone = 'neutral',
  className = '',
  children,
}: {
  tone?: BadgeTone
  className?: string
  children: ReactNode
}) {
  const toneStyles: Record<BadgeTone, string> = {
    amber: 'border-accent/30 bg-accent/12 text-accent',
    violet: 'border-ai/35 bg-ai/15 text-ai',
    emerald: 'border-pos/30 bg-pos/12 text-pos',
    red: 'border-neg/30 bg-neg/12 text-neg',
    neutral: 'border-edge bg-raised text-ink-dim',
  }
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium leading-4 ${toneStyles[tone]} ${className}`.trim()}
    >
      {children}
    </span>
  )
}

export function Kbd({ className = '', children }: { className?: string; children: ReactNode }) {
  return (
    <kbd
      className={`inline-flex items-center justify-center rounded border border-edge bg-raised px-1.5 py-0.5 font-mono text-[10px] leading-none text-ink-dim ${className}`.trim()}
    >
      {children}
    </kbd>
  )
}

export function Card({ className = '', children, ...rest }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={`rounded-xl border border-edge bg-panel p-5 ${className}`.trim()} {...rest}>
      {children}
    </div>
  )
}

export function TextInput({ className = '', ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={`${controlClass} ${className}`.trim()} />
}

export function Select({ className = '', ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={`${controlClass} ${className}`.trim()} />
}

export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm text-ink">
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="size-4 accent-accent"
      />
      {label}
    </label>
  )
}

export function ProgressBar({
  value,
  label,
  tone = 'accent',
}: {
  value: number
  label?: string
  tone?: 'accent' | 'ok' | 'neg'
}) {
  const clamped = Math.max(0, Math.min(100, value))
  const fill = { accent: 'bg-accent', ok: 'bg-pos', neg: 'bg-neg' }[tone]
  return (
    <div>
      {label ? (
        <div className="mb-1 flex items-center justify-between text-xs text-ink-mute">
          <span>{label}</span>
          <span className="font-mono tabular-nums">{clamped}%</span>
        </div>
      ) : null}
      <div
        className="h-1.5 w-full overflow-hidden rounded-full bg-raised"
        role="progressbar"
        aria-valuenow={clamped}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className={`h-full origin-left rounded-full transition-[transform] duration-500 ${fill}`}
          style={{ transform: `scaleX(${clamped / 100})` }}
        />
      </div>
    </div>
  )
}

export function Skeleton({ className = '' }: { className?: string }) {
  return <div className={`animate-pulse rounded bg-raised ${className}`} />
}

export function SkeletonText({ lines = 3, className = '' }: { lines?: number; className?: string }) {
  return (
    <div className={className}>
      {Array.from({ length: lines }).map((_, i) => (
        <Skeleton key={i} className="mb-2 h-4 w-full" />
      ))}
    </div>
  )
}

export function SkeletonCard({ className = '' }: { className?: string }) {
  return (
    <div className={`rounded-xl border border-edge bg-panel p-4 ${className}`}>
      <Skeleton className="mb-4 h-6 w-1/3" />
      <SkeletonText lines={3} />
    </div>
  )
}

export function SkeletonTableRow({ columns = 4, className = '' }: { columns?: number; className?: string }) {
  return (
    <tr className={className}>
      {Array.from({ length: columns }).map((_, i) => (
        <td key={i} className="px-5 py-3">
          <Skeleton className="h-4 w-full" />
        </td>
      ))}
    </tr>
  )
}
