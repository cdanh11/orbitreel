export function FrameGlyph({ className = '' }: { className?: string }) {
  return (
    <svg width="14" height="18" viewBox="0 0 14 18" aria-hidden="true" className={className}>
      <rect x="0.75" y="0.75" width="12.5" height="16.5" rx="2.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
      <line x1="3" y1="4.6" x2="11" y2="4.6" stroke="currentColor" strokeWidth="1" opacity="0.55" />
      <line x1="3" y1="13.4" x2="11" y2="13.4" stroke="currentColor" strokeWidth="1" opacity="0.55" />
    </svg>
  )
}

/* Khung 9:16 với vạch vùng an toàn thật: y 250-1550/1920 và chừa 140/1080 bên phải. */
export function FrameMark({ label }: { label?: string }) {
  return (
    <div>
      <div className="relative aspect-9/16 w-full rounded-xl border border-edge bg-deep">
        <div className="absolute inset-x-3 top-[13%] border-t border-dashed border-ink-mute/50" />
        <div className="absolute inset-x-3 bottom-[19.3%] border-t border-dashed border-ink-mute/50" />
        <div className="absolute inset-y-3 right-[13%] border-r border-dashed border-ink-mute/50" />
        <div className="absolute inset-x-7 top-1/2 h-1 -translate-y-3 rounded-full bg-ink/25" />
        <div className="absolute inset-x-10 top-1/2 translate-y-1 rounded-full bg-ink/12 h-1" />
      </div>
      {label ? <p className="mt-3 text-center font-mono text-xs text-ink-mute">{label}</p> : null}
    </div>
  )
}
