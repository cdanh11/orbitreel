import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  IconBolt,
  IconCalendar,
  IconFilm,
  IconLayers,
  IconMessage,
  IconRadar,
  IconSearch,
  IconSliders,
  IconSparkles,
} from './Icons'
import { useToast } from './ToastProvider'
import { Badge, Kbd } from './ui'

interface CommandItem {
  id: string
  group: 'Điều hướng Cockpit'
  label: string
  hint: string
  keywords: string
  icon: ReactNode
  badge?: string
  run: () => Promise<void> | void
}

export interface CommandPaletteProps {
  open: boolean
  onOpenChange: (open: boolean) => void
}

export function CommandPalette({ open, onOpenChange }: CommandPaletteProps) {
  const navigate = useNavigate()
  const toast = useToast()
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const [busyId, setBusyId] = useState<string | null>(null)

  const closePalette = useCallback(() => {
    setQuery('')
    setActiveIndex(0)
    onOpenChange(false)
  }, [onOpenChange])

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        if (open) {
          closePalette()
        } else {
          setQuery('')
          setActiveIndex(0)
          onOpenChange(true)
        }
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onOpenChange, closePalette])

  useEffect(() => {
    if (!open) return
    const id = window.setTimeout(() => inputRef.current?.focus(), 10)
    return () => window.clearTimeout(id)
  }, [open])

  const items = useMemo<CommandItem[]>(
    () => [
      {
        id: 'nav-tracker',
        group: 'Điều hướng Cockpit',
        label: 'Tổng quan & YPP 2027',
        hint: '/tracker',
        keywords: 'tong quan ypp 2027 tracker alerts retention analytics doi soat',
        icon: <IconRadar size={16} />,
        badge: 'Home',
        run: () => navigate('/tracker'),
      },
      {
        id: 'nav-studio',
        group: 'Điều hướng Cockpit',
        label: 'Xưởng sản xuất & Hàng chờ duyệt',
        hint: '/studio',
        keywords: 'studio duyet hang cho review queue experiment 3 pillar research',
        icon: <IconSparkles size={16} />,
        run: () => navigate('/studio'),
      },
      {
        id: 'nav-flow-studio',
        group: 'Điều hướng Cockpit',
        label: 'Kịch bản Flow Tuần (Copy-Paste 3D)',
        hint: '/flow-studio',
        keywords: 'flow prompt series 3d veo character anchor copy paste tuan',
        icon: <IconLayers size={16} />,
        run: () => navigate('/flow-studio'),
      },
      {
        id: 'nav-automation',
        group: 'Điều hướng Cockpit',
        label: 'Lịch & Worker Lease',
        hint: '/automation',
        keywords: 'automation lich worker lease autopilot cron',
        icon: <IconCalendar size={16} />,
        run: () => navigate('/automation'),
      },
      {
        id: 'nav-outputs',
        group: 'Điều hướng Cockpit',
        label: 'Thành phẩm, Drive & Đĩa',
        hint: '/outputs',
        keywords: 'outputs thanh pham drive disk usage cleanup dung luong dia',
        icon: <IconFilm size={16} />,
        run: () => navigate('/outputs'),
      },
      {
        id: 'nav-comments',
        group: 'Điều hướng Cockpit',
        label: 'Bình luận AI',
        hint: '/comments',
        keywords: 'comments binh luan ai reply youtube',
        icon: <IconMessage size={16} />,
        run: () => navigate('/comments'),
      },
      {
        id: 'nav-settings',
        group: 'Điều hướng Cockpit',
        label: 'Cài đặt, OAuth & API Key',
        hint: '/settings',
        keywords: 'settings cai dat oauth api key telegram discord doctor',
        icon: <IconSliders size={16} />,
        run: () => navigate('/settings'),
      },
    ],
    [navigate],
  )

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return items
    return items.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.hint.toLowerCase().includes(q) ||
        item.keywords.toLowerCase().includes(q),
    )
  }, [items, query])

  async function executeItem(item: CommandItem) {
    if (busyId) return
    setBusyId(item.id)
    try {
      await item.run()
      closePalette()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không thể thực thi lệnh')
    } finally {
      setBusyId(null)
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLDivElement>) {
    if (e.key === 'Escape') {
      e.preventDefault()
      closePalette()
      return
    }
    if (!filtered.length) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActiveIndex((prev) => (prev + 1) % filtered.length)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActiveIndex((prev) => (prev - 1 + filtered.length) % filtered.length)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      const target = filtered[activeIndex] ?? filtered[0]
      if (target) void executeItem(target)
    }
  }

  if (!open) return null

  const groups: Array<CommandItem['group']> = ['Điều hướng Cockpit']

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/70 px-4 pt-[14vh] backdrop-blur-xs"
      onClick={closePalette}
      onKeyDown={handleKeyDown}
      role="dialog"
      aria-modal="true"
      aria-label="Bảng lệnh nhanh"
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-2xl border border-edge bg-panel shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-edge px-4 py-3">
          <IconSearch size={16} className="text-ink-mute" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value)
              setActiveIndex(0)
            }}
            placeholder="Tìm trang, chạy hành động nhanh..."
            className="flex-1 bg-transparent text-sm text-ink outline-none placeholder:text-ink-mute"
          />
          <Kbd>Esc</Kbd>
        </div>

        <div className="max-h-[380px] overflow-y-auto p-2">
          {filtered.length === 0 ? (
            <div className="px-4 py-8 text-center text-sm text-ink-mute">Không tìm thấy lệnh phù hợp.</div>
          ) : (
            groups.map((groupName) => {
              const groupItems = filtered.filter((item) => item.group === groupName)
              if (groupItems.length === 0) return null
              return (
                <div key={groupName} className="mb-2 last:mb-0">
                  <div className="px-2.5 py-1.5 text-[11px] font-medium tracking-wide text-ink-mute uppercase">
                    {groupName}
                  </div>
                  <div className="space-y-0.5">
                    {groupItems.map((item) => {
                      const idx = filtered.indexOf(item)
                      const isActive = idx === activeIndex
                      const isBusy = busyId === item.id
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onMouseEnter={() => setActiveIndex(idx)}
                          onClick={() => void executeItem(item)}
                          disabled={busyId !== null}
                          className={`flex w-full items-center justify-between gap-3 rounded-lg px-3 py-2 text-left transition-colors ${
                            isActive ? 'bg-raised text-ink' : 'text-ink-dim hover:bg-raised/60 hover:text-ink'
                          }`}
                        >
                          <div className="flex min-w-0 items-center gap-2.5">
                            <span className="flex size-7 shrink-0 items-center justify-center rounded-md border border-edge bg-surface">
                              {isBusy ? <IconBolt size={14} className="animate-pulse text-accent" /> : item.icon}
                            </span>
                            <div className="min-w-0">
                              <div className="truncate text-sm font-medium text-ink">{item.label}</div>
                              <div className="truncate text-xs text-ink-mute">{item.hint}</div>
                            </div>
                          </div>
                          {item.badge ? (
                            <Badge tone="amber">{isBusy ? 'Đang chạy...' : item.badge}</Badge>
                          ) : (
                            isActive && <Kbd>Enter</Kbd>
                          )}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )
            })
          )}
        </div>

        <div className="flex items-center justify-between border-t border-edge bg-deep/60 px-4 py-2 text-[11px] text-ink-mute">
          <div className="flex items-center gap-3">
            <span className="flex items-center gap-1">
              <Kbd>↑</Kbd>
              <Kbd>↓</Kbd> di chuyển
            </span>
            <span className="flex items-center gap-1">
              <Kbd>Enter</Kbd> chọn
            </span>
          </div>
          <span className="flex items-center gap-1">
            <Kbd>Ctrl+K</Kbd> bật/tắt
          </span>
        </div>
      </div>
    </div>
  )
}
