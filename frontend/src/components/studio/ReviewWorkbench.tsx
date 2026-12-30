import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  IconCheck,
  IconExternal,
  IconFilm,
  IconFolder,
  IconRefresh,
  IconX,
} from '../Icons'
import { StatusDot } from '../StatusDot'
import { useToast } from '../ToastProvider'
import { Badge, Button, Kbd, ProgressBar, SkeletonCard, type BadgeTone } from '../ui'
import {
  approveProject,
  downloadProjectExportBundle,
  getProject,
  listProjects,
  rejectProject,
  runProject,
  type CheckStatus,
  type ProductionProject,
  type SocialPlatformKey,
} from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import {
  formatSocialPackageText,
  getFirstAvailablePlatform,
  SocialPackageCard,
} from './SocialPackageCard'

type FilterKey = 'awaiting_review' | 'running' | 'approved' | 'all'

const RUNNING_STATUSES = new Set([
  'draft',
  'analyzing',
  'scripting',
  'awaiting_script_approval',
  'sourcing',
  'rendering',
  'qa_checking',
])

const ACTIVE_POLL_STATUSES = new Set([
  'analyzing',
  'scripting',
  'sourcing',
  'rendering',
  'qa_checking',
])

const STATUS_LABELS: Record<string, string> = {
  draft: 'Nháp',
  analyzing: 'Phân tích AI',
  scripting: 'Viết kịch bản',
  awaiting_script_approval: 'Chờ duyệt kịch bản',
  sourcing: 'Tìm tư liệu',
  rendering: 'Đang render',
  qa_checking: 'Kiểm tra QA',
  awaiting_review: 'Chờ duyệt',
  approved: 'Đã duyệt',
  rejected: 'Từ chối',
  failed: 'Lỗi',
}

const STATUS_DOT: Record<string, CheckStatus> = {
  awaiting_review: 'warn',
  approved: 'ok',
  rejected: 'fail',
  failed: 'fail',
}

function contentTypeMeta(contentType: string): { label: string; tone: BadgeTone } {
  if (contentType === 'healing_random') {
    return { label: 'Healing', tone: 'emerald' }
  }
  if (contentType === 'trend_video') {
    return { label: 'Trend', tone: 'violet' }
  }
  return { label: 'Sản phẩm', tone: 'amber' }
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  const tag = target.tagName.toLowerCase()
  if (tag === 'input' || tag === 'textarea' || tag === 'select') return true
  if (target.isContentEditable) return true
  return Boolean(target.closest('input, textarea, select, [contenteditable="true"]'))
}

export function ReviewWorkbench({
  onReviewed,
  refreshTrigger = 0,
}: {
  onReviewed?: () => void
  refreshTrigger?: number
}) {
  const toast = useToast()
  const [projects, setProjects] = useState<ProductionProject[]>([])
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState<FilterKey>('awaiting_review')
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [selectedDetail, setSelectedDetail] = useState<ProductionProject | null>(null)
  const [activePlatform, setActivePlatform] = useState<SocialPlatformKey>('tiktok')
  const [busy, setBusy] = useState(false)

  const loadProjects = useCallback(async (keepLoading = false) => {
    if (!keepLoading) setLoading(true)
    try {
      const rows = await listProjects()
      setProjects(rows)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => {
    void loadProjects(projects.length > 0)
  }, [refreshTrigger]) // eslint-disable-line react-hooks/exhaustive-deps

  const counts = useMemo(() => {
    let awaiting = 0
    let running = 0
    let approved = 0
    for (const p of projects) {
      if (p.status === 'awaiting_review') awaiting += 1
      else if (RUNNING_STATUSES.has(p.status)) running += 1
      else if (p.status === 'approved') approved += 1
    }
    return { awaiting, running, approved, all: projects.length }
  }, [projects])

  const filtered = useMemo(() => {
    if (filter === 'awaiting_review') {
      return projects.filter((p) => p.status === 'awaiting_review')
    }
    if (filter === 'running') {
      return projects.filter((p) => RUNNING_STATUSES.has(p.status))
    }
    if (filter === 'approved') {
      return projects.filter((p) => p.status === 'approved')
    }
    return projects
  }, [projects, filter])

  // Auto-switch to 'all' on initial load if there are no awaiting_review items but other projects exist
  const [autoFallbackChecked, setAutoFallbackChecked] = useState(false)
  useEffect(() => {
    if (!loading && !autoFallbackChecked) {
      setAutoFallbackChecked(true)
      if (counts.awaiting === 0 && projects.length > 0) {
        if (counts.running > 0) setFilter('running')
        else setFilter('all')
      }
    }
  }, [loading, autoFallbackChecked, counts.awaiting, counts.running, projects.length])

  // Keep selectedId synchronized with filtered list
  useEffect(() => {
    if (filtered.length === 0) {
      setSelectedId(null)
      setSelectedDetail(null)
      return
    }
    if (selectedId === null || !filtered.some((p) => p.id === selectedId)) {
      setSelectedId(filtered[0].id)
    }
  }, [filtered, selectedId])

  // Fetch full project detail when selectedId changes
  useEffect(() => {
    if (selectedId === null) return
    const fallback = projects.find((p) => p.id === selectedId) ?? null
    if (fallback) {
      setSelectedDetail(fallback)
      setActivePlatform(getFirstAvailablePlatform(fallback.social_package))
    }
    let alive = true
    getProject(selectedId)
      .then((detail) => {
        if (!alive) return
        setSelectedDetail(detail)
        setActivePlatform(getFirstAvailablePlatform(detail.social_package))
      })
      .catch(() => {
        // Fallback summary remains visible
      })
    return () => {
      alive = false
    }
  }, [selectedId]) // eslint-disable-line react-hooks/exhaustive-deps

  // Live poll while any project is running
  const hasRunning = projects.some((p) => ACTIVE_POLL_STATUSES.has(p.status))
  useEffect(() => {
    if (!hasRunning) return
    const timer = window.setInterval(async () => {
      try {
        const rows = await listProjects()
        setProjects(rows)
        if (selectedId !== null) {
          const detail = await getProject(selectedId)
          setSelectedDetail(detail)
        }
      } catch {
        // Ignore transient poll errors
      }
    }, 2500)
    return () => window.clearInterval(timer)
  }, [hasRunning, selectedId])

  const selected = selectedDetail ?? filtered.find((p) => p.id === selectedId) ?? null

  const advanceSelectionAfterTriage = useCallback(
    (triagedId: number) => {
      if (filter !== 'awaiting_review') return
      const idx = filtered.findIndex((p) => p.id === triagedId)
      const remaining = filtered.filter((p) => p.id !== triagedId)
      if (remaining.length === 0) {
        setSelectedId(null)
        setSelectedDetail(null)
      } else {
        const nextIdx = Math.min(Math.max(idx, 0), remaining.length - 1)
        setSelectedId(remaining[nextIdx].id)
      }
    },
    [filter, filtered],
  )

  const handleApprove = useCallback(async () => {
    if (!selected || busy || !selected.output_id) return
    const reason = window.prompt(
      'Lý do duyệt xuất bản (bắt buộc):',
      'Admin đã kiểm tra nội dung, âm thanh và số liệu',
    )
    if (!reason || !reason.trim()) return
    setBusy(true)
    try {
      const updated = await approveProject(selected.id, reason.trim())
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      setSelectedDetail(updated)
      toast.success(`Đã duyệt video #${updated.id}`)
      advanceSelectionAfterTriage(updated.id)
      onReviewed?.()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBusy(false)
    }
  }, [selected, busy, toast, advanceSelectionAfterTriage, onReviewed])

  const handleReject = useCallback(async () => {
    if (!selected || busy) return
    setBusy(true)
    try {
      const updated = await rejectProject(selected.id, 'Từ chối từ Bàn duyệt nhanh')
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      setSelectedDetail(updated)
      toast.info(`Đã từ chối #${updated.id}`)
      advanceSelectionAfterTriage(updated.id)
      onReviewed?.()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBusy(false)
    }
  }, [selected, busy, toast, advanceSelectionAfterTriage, onReviewed])

  const handleRerun = useCallback(async () => {
    if (!selected || busy || ACTIVE_POLL_STATUSES.has(selected.status)) return
    setBusy(true)
    try {
      const updated = await runProject(selected.id, false)
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      setSelectedDetail(updated)
      toast.info(`Đang dựng lại dự án #${updated.id}`)
      onReviewed?.()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBusy(false)
    }
  }, [selected, busy, toast, onReviewed])

  const handleCopyActiveSocial = useCallback(async () => {
    if (!selected) return
    const pkg = selected.social_package ?? {}
    const platformKey = pkg[activePlatform] ? activePlatform : getFirstAvailablePlatform(pkg)
    const meta = pkg[platformKey]
    if (!meta) {
      toast.info('Chưa có gói social cho video này')
      return
    }
    try {
      await navigator.clipboard.writeText(formatSocialPackageText(meta))
      toast.success(`Đã copy trọn bộ ${platformKey.toUpperCase()}`)
    } catch {
      toast.error('Không thể copy vào clipboard')
    }
  }, [selected, activePlatform, toast])

  // Keyboard shortcuts: J/K navigate, A approve, R reject, C copy social
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return
      if (isEditableElement(e.target)) return

      const key = e.key.toLowerCase()
      if (key === 'j' || key === 'k') {
        if (filtered.length === 0) return
        e.preventDefault()
        const currentIdx = filtered.findIndex((p) => p.id === selectedId)
        const nextIdx =
          key === 'j'
            ? Math.min(filtered.length - 1, (currentIdx < 0 ? 0 : currentIdx) + 1)
            : Math.max(0, (currentIdx < 0 ? 0 : currentIdx) - 1)
        setSelectedId(filtered[nextIdx].id)
      } else if (key === 'a') {
        if (selected && selected.output_id) {
          e.preventDefault()
          void handleApprove()
        }
      } else if (key === 'r') {
        if (selected) {
          e.preventDefault()
          void handleReject()
        }
      } else if (key === 'c') {
        if (selected) {
          e.preventDefault()
          void handleCopyActiveSocial()
        }
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [filtered, selectedId, selected, handleApprove, handleReject, handleCopyActiveSocial])

  const filterTabs: Array<{ key: FilterKey; label: string; count: number }> = [
    { key: 'awaiting_review', label: 'Chờ duyệt', count: counts.awaiting },
    { key: 'running', label: 'Đang chạy', count: counts.running },
    { key: 'approved', label: 'Đã duyệt', count: counts.approved },
    { key: 'all', label: 'Tất cả', count: counts.all },
  ]

  const qaScore = selected?.qa_report?.score
  const qaPassed = selected?.qa_report?.passed

  return (
    <section className="rounded-xl border border-edge bg-panel overflow-hidden">
      {/* Workbench Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-edge bg-surface/60 px-5 py-3.5">
        <div className="flex items-center gap-2.5">
          <IconFilm size={17} className="text-accent" />
          <h2 className="text-sm font-medium text-ink">Bàn duyệt nhanh 30 phút</h2>
          {counts.awaiting > 0 ? (
            <Badge tone="amber">{counts.awaiting} chờ duyệt</Badge>
          ) : (
            <Badge tone="emerald">Sạch hàng chờ</Badge>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3 text-xs text-ink-mute">
          <span className="hidden sm:inline-flex items-center gap-1.5">
            <Kbd>J</Kbd>/<Kbd>K</Kbd> chuyển
          </span>
          <span className="hidden sm:inline-flex items-center gap-1.5">
            <Kbd>A</Kbd> duyệt
          </span>
          <span className="hidden sm:inline-flex items-center gap-1.5">
            <Kbd>R</Kbd> từ chối
          </span>
          <span className="hidden sm:inline-flex items-center gap-1.5">
            <Kbd>C</Kbd> copy
          </span>
          <Button
            variant="quiet"
            size="sm"
            onClick={() => void loadProjects(true)}
            title="Làm mới danh sách"
          >
            <IconRefresh size={14} />
            <span>Làm mới</span>
          </Button>
        </div>
      </div>

      {/* Split-Pane Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12">
        {/* Left column: Filter pills + Queue list */}
        <div className="border-b border-edge lg:col-span-4 lg:border-r lg:border-b-0 flex flex-col">
          <div className="flex flex-nowrap items-center gap-1 overflow-x-auto border-b border-edge/70 p-2.5">
            {filterTabs.map((t) => {
              const active = filter === t.key
              return (
                <button
                  key={t.key}
                  type="button"
                  onClick={() => setFilter(t.key)}
                  className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg px-2 py-1 text-[11px] transition-colors ${
                    active
                      ? 'bg-accent font-medium text-deep'
                      : 'bg-raised text-ink-dim hover:text-ink'
                  }`}
                >
                  <span>{t.label}</span>
                  <span
                    className={`font-mono text-[10px] tabular-nums ${
                      active ? 'text-deep/80' : 'text-ink-mute'
                    }`}
                  >
                    {t.count}
                  </span>
                </button>
              )
            })}
          </div>

          <div className="max-h-[600px] flex-1 space-y-1.5 overflow-y-auto p-3">
            {loading ? (
              <>
                <SkeletonCard />
                <SkeletonCard />
              </>
            ) : filtered.length === 0 ? (
              <div className="rounded-lg border border-dashed border-edge bg-deep px-4 py-10 text-center text-xs text-ink-mute">
                Không có video nào trong mục “
                {filterTabs.find((t) => t.key === filter)?.label}”.
              </div>
            ) : (
              filtered.map((item) => {
                const isSelected = selected?.id === item.id
                const meta = contentTypeMeta(item.content_type)
                const itemQaScore = item.qa_report?.score
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`flex w-full items-start gap-3 rounded-xl border p-2.5 text-left transition-colors ${
                      isSelected
                        ? 'border-accent bg-raised'
                        : 'border-edge/80 bg-deep hover:border-ink-mute hover:bg-surface'
                    }`}
                  >
                    <div className="relative h-16 w-11 shrink-0 overflow-hidden rounded-lg border border-edge bg-black">
                      {item.thumbnail_url ? (
                        <img
                          src={item.thumbnail_url}
                          alt={item.title}
                          className="size-full object-cover"
                        />
                      ) : (
                        <div className="flex size-full items-center justify-center text-[10px] text-ink-mute">
                          9:16
                        </div>
                      )}
                    </div>

                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <Badge tone={meta.tone}>{meta.label}</Badge>
                          {typeof itemQaScore === 'number' ? (
                            <Badge
                              tone={item.qa_report?.passed ? 'emerald' : 'red'}
                            >
                              QA {itemQaScore}
                            </Badge>
                          ) : null}
                        </div>
                        <span className="font-mono text-[11px] text-ink-mute">#{item.id}</span>
                      </div>

                      <div className="mt-1.5 truncate text-sm font-medium text-ink">
                        {item.title}
                      </div>

                      <div className="mt-1 flex items-center justify-between gap-2 text-[11px] text-ink-mute">
                        <span className="flex items-center gap-1.5 truncate">
                          <StatusDot
                            status={STATUS_DOT[item.status] ?? 'warn'}
                            label={false}
                          />
                          <span>{STATUS_LABELS[item.status] ?? item.status}</span>
                        </span>
                        <span className="shrink-0">{formatDateTime(item.created_at)}</span>
                      </div>

                      {ACTIVE_POLL_STATUSES.has(item.status) ? (
                        <div className="mt-2">
                          <ProgressBar value={item.progress} />
                        </div>
                      ) : null}
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </div>

        {/* Center + Right columns */}
        {!selected ? (
          <div className="flex min-h-[420px] items-center justify-center p-8 text-center text-sm text-ink-mute lg:col-span-8">
            Chọn một video bên trái để xem trước, chấm điểm và sao chép gói 5 nền tảng.
          </div>
        ) : (
          <>
            {/* Center stage: 9:16 player + QA + links */}
            <div className="flex flex-col items-center justify-between gap-4 border-b border-edge bg-deep/70 p-5 lg:col-span-4 lg:border-r lg:border-b-0">
              <div className="flex w-full items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="truncate text-sm font-medium text-ink">{selected.title}</div>
                  <div className="text-xs text-ink-mute">
                    {selected.channel_name} · {selected.aspect_ratio}
                  </div>
                </div>
                {typeof qaPassed === 'boolean' ? (
                  <Badge tone={qaPassed ? 'emerald' : 'red'}>
                    {qaPassed ? 'QA Đạt' : 'QA Cảnh báo'} · {qaScore ?? 0}/100
                  </Badge>
                ) : (
                  <Badge tone="neutral">
                    {STATUS_LABELS[selected.status] ?? selected.status}
                  </Badge>
                )}
              </div>

              <div className="flex w-full items-center justify-center">
                {selected.media_url ? (
                  <video
                    key={selected.media_url}
                    controls
                    playsInline
                    src={selected.media_url}
                    poster={selected.thumbnail_url ?? undefined}
                    className="aspect-[9/16] max-h-[540px] w-auto rounded-xl border border-edge bg-black shadow-xl"
                  />
                ) : (
                  <div className="flex aspect-[9/16] max-h-[480px] w-full max-w-[270px] flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-edge bg-panel p-6 text-center">
                    <span className="text-xs text-ink-dim">
                      {STATUS_LABELS[selected.status] ?? selected.status} ({selected.progress}%)
                    </span>
                    {ACTIVE_POLL_STATUSES.has(selected.status) ? (
                      <div className="w-full">
                        <ProgressBar value={selected.progress} />
                      </div>
                    ) : null}
                    {selected.error ? (
                      <p className="line-clamp-4 text-xs text-neg">{selected.error}</p>
                    ) : null}
                  </div>
                )}
              </div>

              <div className="flex w-full flex-wrap items-center justify-between gap-2 border-t border-edge/60 pt-3 text-xs">
                <div className="flex items-center gap-3">
                  {selected.media_url ? (
                    <a
                      href={selected.media_url}
                      download
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1.5 text-accent hover:underline"
                    >
                      <IconExternal size={13} />
                      <span>Tải MP4</span>
                    </a>
                  ) : (
                    <span className="text-ink-mute">Chưa có MP4</span>
                  )}
                  {selected.output_id ? (
                    <button
                      type="button"
                      onClick={() => {
                        void downloadProjectExportBundle(selected.id)
                          .then((fname) => toast.success(`Đã tải gói xuất bản ${fname}`))
                          .catch((exc) =>
                            toast.error(exc instanceof Error ? exc.message : String(exc)),
                          )
                      }}
                      className="inline-flex items-center gap-1 text-ink-dim hover:text-accent"
                    >
                      <IconFolder size={13} />
                      <span>Tải Gói .ZIP</span>
                    </button>
                  ) : null}
                </div>
                <Link
                  to={`/studio?id=${selected.id}`}
                  className="inline-flex items-center gap-1 text-ink-dim hover:text-ink"
                >
                  <span>Mở Storyboard ở AI Studio</span>
                  <IconExternal size={13} />
                </Link>
              </div>
            </div>

            {/* Right column: Actions + SocialPackageCard */}
            <div className="flex flex-col gap-4 p-4 lg:col-span-4">
              <div className="grid grid-cols-3 gap-2">
                <Button
                  variant="success"
                  disabled={busy || !selected.output_id}
                  onClick={() => void handleApprove()}
                  className="w-full"
                >
                  <IconCheck size={15} />
                  <span>Duyệt</span>
                  <Kbd className="border-deep/30 bg-deep/20 text-deep">A</Kbd>
                </Button>
                <Button
                  variant="danger"
                  disabled={busy}
                  onClick={() => void handleReject()}
                  className="w-full"
                >
                  <IconX size={15} />
                  <span>Từ chối</span>
                  <Kbd>R</Kbd>
                </Button>
                <Button
                  variant="ghost"
                  disabled={busy || ACTIVE_POLL_STATUSES.has(selected.status)}
                  onClick={() => void handleRerun()}
                  className="w-full"
                >
                  <IconRefresh size={14} />
                  <span>Dựng lại</span>
                </Button>
              </div>

              <SocialPackageCard
                socialPackage={selected.social_package}
                activePlatform={activePlatform}
                onPlatformChange={setActivePlatform}
                compact
                shortcutHint="C"
              />
            </div>
          </>
        )}
      </div>
    </section>
  )
}
