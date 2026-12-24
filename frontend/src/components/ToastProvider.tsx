import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { IconBolt, IconCheck, IconX } from './Icons'

type ToastTone = 'success' | 'error' | 'info'

interface ToastItem {
  id: number
  message: string
  tone: ToastTone
}

export interface ToastApi {
  success: (message: string) => void
  error: (message: string) => void
  info: (message: string) => void
}

const noop = () => {}
const ToastContext = createContext<ToastApi>({
  success: noop,
  error: noop,
  info: noop,
})

const TOAST_TTL_MS = 3500

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const nextIdRef = useRef(1)
  const timersRef = useRef<Map<number, number>>(new Map())

  const dismiss = useCallback((id: number) => {
    const timer = timersRef.current.get(id)
    if (timer !== undefined) {
      window.clearTimeout(timer)
      timersRef.current.delete(id)
    }
    setToasts((prev) => prev.filter((item) => item.id !== id))
  }, [])

  const push = useCallback(
    (tone: ToastTone, message: string) => {
      const id = nextIdRef.current++
      setToasts((prev) => [...prev.slice(-4), { id, message, tone }])
      const timer = window.setTimeout(() => {
        timersRef.current.delete(id)
        setToasts((prev) => prev.filter((item) => item.id !== id))
      }, TOAST_TTL_MS)
      timersRef.current.set(id, timer)
    },
    [],
  )

  useEffect(() => {
    const timers = timersRef.current
    return () => {
      timers.forEach((t) => window.clearTimeout(t))
      timers.clear()
    }
  }, [])

  const api: ToastApi = {
    success: useCallback((msg: string) => push('success', msg), [push]),
    error: useCallback((msg: string) => push('error', msg), [push]),
    info: useCallback((msg: string) => push('info', msg), [push]),
  }

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        className="pointer-events-none fixed right-5 bottom-5 z-50 flex w-full max-w-sm flex-col gap-2"
        aria-live="polite"
      >
        {toasts.map((toast) => {
          const styleMap: Record<ToastTone, string> = {
            success: 'border-pos/35 text-ink',
            error: 'border-neg/40 text-ink',
            info: 'border-edge text-ink',
          }
          const iconMap: Record<ToastTone, ReactNode> = {
            success: <IconCheck size={15} className="text-pos" />,
            error: <IconX size={15} className="text-neg" />,
            info: <IconBolt size={15} className="text-accent" />,
          }
          return (
            <div
              key={toast.id}
              role="status"
              className={`pointer-events-auto flex items-start gap-2.5 rounded-xl border bg-panel/95 px-3.5 py-2.5 text-sm shadow-2xl backdrop-blur-md transition-all duration-200 ${styleMap[toast.tone]}`}
            >
              <span className="mt-0.5">{iconMap[toast.tone]}</span>
              <span className="flex-1 leading-snug">{toast.message}</span>
              <button
                type="button"
                onClick={() => dismiss(toast.id)}
                aria-label="Đóng thông báo"
                className="rounded p-0.5 text-ink-mute transition-colors hover:bg-raised hover:text-ink"
              >
                <IconX size={14} />
              </button>
            </div>
          )
        })}
      </div>
    </ToastContext.Provider>
  )
}

export function useToast(): ToastApi {
  return useContext(ToastContext)
}
