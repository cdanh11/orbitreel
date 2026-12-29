import { useCallback, useEffect, useState } from 'react'
import { PageShell } from '../components/PageShell'
import { Badge, Button, Card, Field, Select, SkeletonCard } from '../components/ui'
import { StatusDot } from '../components/StatusDot'
import { SocialPackageTabs } from '../components/studio/SocialPackageCard'
import {
  archiveExpiredOutputs,
  cleanupIntermediateDisk,
  deleteOutput,
  getArchivalStatus,
  getDiskUsage,
  listChannels,
  listOutputs,
  markOutputPublished,
  type ArchivalStatus,
  type Channel,
  type CheckStatus,
  type DiskUsageReport,
  type Output,
  type OutputStatus,
} from '../lib/api'
import { formatDateTime, formatDuration, hashtagLabel, mediaOutUrl } from '../lib/format'

const STATUS_COLORS: Record<OutputStatus, CheckStatus> = {
  draft: 'warn',
  picked: 'ok',
  published: 'ok',
}

const STATUS_LABELS: Record<OutputStatus, string> = {
  draft: 'Nháp',
  picked: 'Đã chọn',
  published: 'Đã đăng',
}

export function OutputsPage() {
  const [channels, setChannels] = useState<Channel[]>([])
  const [outputs, setOutputs] = useState<Output[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [archivalStatus, setArchivalStatus] = useState<ArchivalStatus | null>(null)
  const [archiving, setArchiving] = useState(false)
  const [diskUsage, setDiskUsage] = useState<DiskUsageReport | null>(null)
  const [cleaningDisk, setCleaningDisk] = useState(false)
  const [socialModalOutput, setSocialModalOutput] = useState<Output | null>(null)

  const [filters, setFilters] = useState({
    channel_id: 0,
    status: '' as OutputStatus | '',
    page: 1,
    page_size: 20,
  })
  const [pagination, setPagination] = useState({ total: 0, page: 1, page_size: 20 })

  const loadChannels = useCallback(async () => {
    try {
      const rows = await listChannels()
      setChannels(rows)
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }, [])

  const loadOutputs = useCallback(async () => {
    setError(null)
    setLoading(true)
    try {
      const res = await listOutputs({
        channel_id: filters.channel_id || undefined,
        status: filters.status || undefined,
        page: filters.page,
        page_size: filters.page_size,
      })
      setOutputs(res.items)
      setPagination({ total: res.total, page: res.page, page_size: res.page_size })
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }, [filters])

  const loadArchival = useCallback(async () => {
    try {
      setArchivalStatus(await getArchivalStatus())
    } catch {
      // ignore optional archival fetch failures
    }
  }, [])

  const loadDiskUsage = useCallback(async () => {
    try {
      setDiskUsage(await getDiskUsage())
    } catch {
      // ignore optional disk usage fetch failures
    }
  }, [])

  useEffect(() => {
    loadChannels()
    loadOutputs()
    void loadArchival()
    void loadDiskUsage()
  }, [loadChannels, loadOutputs, loadArchival, loadDiskUsage])

  const handleCleanupDisk = async () => {
    setCleaningDisk(true)
    setError(null)
    setNotice(null)
    try {
      const res = await cleanupIntermediateDisk()
      const freedMb = ((res.freed_bytes || 0) / (1024 * 1024)).toFixed(1)
      setNotice(
        `Đã dọn ${res.removed_files} file trung gian (${freedMb} MB), giữ nguyên toàn bộ final_*.mp4 & out/.`,
      )
      if (res.disk_usage) {
        setDiskUsage(res.disk_usage)
      } else {
        await loadDiskUsage()
      }
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCleaningDisk(false)
    }
  }

  const handleArchiveExpired = async () => {
    setArchiving(true)
    setError(null)
    setNotice(null)
    try {
      const res = await archiveExpiredOutputs({ dry_run: false })
      if (res.errors.length > 0 && res.archived === 0) {
        setError(res.errors.join(' · '))
      } else {
        setNotice(
          `Lưu trữ Drive: tìm thấy ${res.found}, đã đẩy ${res.archived}, bỏ qua ${res.skipped}.`,
        )
      }
      await loadOutputs()
      await loadArchival()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setArchiving(false)
    }
  }

  const handleFilterChange = (key: keyof typeof filters, value: string | number) => {
    setFilters((prev) => ({ ...prev, [key]: value, page: 1 }))
  }

  const handlePageChange = (page: number) => {
    setFilters((prev) => ({ ...prev, page }))
  }

  const handleMarkPublished = async (output: Output) => {
    try {
      await markOutputPublished(output.id)
      setOutputs((prev) =>
        prev.map((o) =>
          o.id === output.id
            ? { ...o, status: 'published', published_at: new Date().toISOString() }
            : o,
        ),
      )
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleDelete = async (output: Output) => {
    if (!window.confirm(`Xoá video "${output.filename}"? File trên đĩa cũng sẽ bị xoá.`)) return
    try {
      await deleteOutput(output.id)
      setOutputs((prev) => prev.filter((o) => o.id !== output.id))
      setPagination((prev) => ({ ...prev, total: prev.total - 1 }))
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const copyToClipboard = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setNotice('Đã copy caption và hashtag')
    } catch {
      setError('Không thể copy, hãy thử lại.')
    }
  }

  const formatHashtags = (tags: string[]) => tags.map(hashtagLabel).join(' ')

  return (
    <PageShell
      title="Thành phẩm"
      subtitle="Video đã render, kèm caption & gói social 5 nền tảng để copy khi đăng"
      actions={
        <div className="flex items-center gap-3">
          {archivalStatus ? (
            <span className="text-xs text-ink-mute">
              Chờ lưu trữ (&gt;{archivalStatus.retention_days} ngày):{' '}
              <strong className="text-ink">{archivalStatus.pending_archival_count}</strong>
            </span>
          ) : null}
          <Button onClick={() => void handleArchiveExpired()} disabled={archiving}>
            {archiving ? 'Đang lưu trữ…' : 'Lưu trữ video >7 ngày lên Drive'}
          </Button>
        </div>
      }
    >
      {error ? <p className="mb-4 text-sm text-neg">{error}</p> : null}
      {notice ? <p className="mb-4 text-sm text-pos">{notice}</p> : null}

      <Card className="mb-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-medium text-ink">Dung lượng đĩa local (Mục tiêu &lt; 10 GB)</h2>
              {diskUsage ? (
                <Badge tone={diskUsage.over_cap ? 'red' : diskUsage.usage_pct >= 80 ? 'amber' : 'emerald'}>
                  {diskUsage.total_gb.toFixed(2)} / {diskUsage.disk_cap_gb.toFixed(0)} GB ({diskUsage.usage_pct.toFixed(1)}%)
                </Badge>
              ) : (
                <Badge tone="neutral">Đang đo...</Badge>
              )}
            </div>
            <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-deep">
              <div
                className={`h-full transition-all ${
                  diskUsage?.over_cap
                    ? 'bg-neg'
                    : (diskUsage?.usage_pct ?? 0) >= 80
                      ? 'bg-warn'
                      : 'bg-pos'
                }`}
                style={{ width: `${Math.min(100, diskUsage?.usage_pct ?? 0)}%` }}
              />
            </div>
            {diskUsage ? (
              <div className="mt-2 flex flex-wrap gap-4 font-mono text-[11px] text-ink-mute">
                {Object.entries(diskUsage.directories).map(([name, dir]) => (
                  <span key={name}>
                    {name}/: <strong className="text-ink-dim">{dir.mb.toFixed(1)} MB</strong>
                  </span>
                ))}
              </div>
            ) : null}
          </div>
          <Button
            variant="ghost"
            size="sm"
            disabled={cleaningDisk}
            onClick={() => void handleCleanupDisk()}
          >
            {cleaningDisk ? 'Đang dọn…' : 'Dọn file trung gian'}
          </Button>
        </div>
      </Card>

      <div className="mb-6 rounded-xl border border-edge bg-panel p-4">
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Kênh">
            <Select
              value={String(filters.channel_id)}
              onChange={(e) => handleFilterChange('channel_id', Number(e.target.value))}
            >
              <option value="0">Tất cả kênh</option>
              {channels.map((c) => (
                <option key={c.id} value={String(c.id)}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>

          <Field label="Trạng thái">
            <Select
              value={filters.status}
              onChange={(e) => handleFilterChange('status', e.target.value as OutputStatus | '')}
            >
              <option value="">Tất cả trạng thái</option>
              <option value="draft">Nháp</option>
              <option value="picked">Đã chọn</option>
              <option value="published">Đã đăng</option>
            </Select>
          </Field>

          <Field label="Số mỗi trang">
            <Select
              value={String(filters.page_size)}
              onChange={(e) => handleFilterChange('page_size', Number(e.target.value))}
            >
              <option value="10">10 video</option>
              <option value="20">20 video</option>
              <option value="50">50 video</option>
            </Select>
          </Field>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-edge/60 pt-3 text-sm">
          <span className="font-mono tabular-nums text-ink-mute">
            {pagination.total} video
          </span>
          <div className="flex items-center gap-1">
            <Button variant="quiet" size="sm" onClick={() => handlePageChange(1)} disabled={filters.page === 1}>
              Đầu
            </Button>
            <Button
              variant="quiet"
              size="sm"
              onClick={() => handlePageChange(filters.page - 1)}
              disabled={filters.page === 1}
            >
              Trước
            </Button>
            <span className="px-3 font-mono text-xs text-ink-dim tabular-nums">
              {filters.page} / {Math.ceil(pagination.total / filters.page_size) || 1}
            </span>
            <Button
              variant="quiet"
              size="sm"
              onClick={() => handlePageChange(filters.page + 1)}
              disabled={filters.page >= Math.ceil(pagination.total / filters.page_size)}
            >
              Sau
            </Button>
            <Button
              variant="quiet"
              size="sm"
              onClick={() => handlePageChange(Math.ceil(pagination.total / filters.page_size))}
              disabled={filters.page >= Math.ceil(pagination.total / filters.page_size)}
            >
              Cuối
            </Button>
          </div>
        </div>
      </div>

      {loading ? (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 3 }).map((_, i) => (
            <SkeletonCard key={i} className="min-h-[320px]" />
          ))}
        </div>
      ) : outputs.length === 0 ? (
        <div className="rounded-xl border border-edge bg-panel p-12 text-center text-ink-dim">
          Chưa có video thành phẩm nào.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {outputs.map((output) => {
            const videoUrl = mediaOutUrl(output.path)
            const thumbUrl = mediaOutUrl(output.thumbnail_path)
            return (
              <article key={output.id} className="overflow-hidden rounded-xl border border-edge bg-panel">
                <a
                  href={videoUrl ?? undefined}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="group relative block aspect-[9/16] bg-deep"
                >
                  {thumbUrl ? (
                    <img
                      src={thumbUrl}
                      alt={`Khung hình ${output.filename}`}
                      loading="lazy"
                      className="size-full object-cover"
                    />
                  ) : (
                    <div className="flex size-full items-center justify-center text-ink-mute">
                      Chưa có ảnh xem trước
                    </div>
                  )}
                  <div className="absolute inset-x-0 bottom-0 flex items-end bg-gradient-to-t from-black/70 to-transparent px-3 py-2 text-xs text-white">
                    <span className="font-mono tabular-nums">{formatDuration(output.duration_s)}</span>
                  </div>
                </a>

                <div className="space-y-3 p-4">
                  <div className="flex items-start justify-between gap-3">
                    <span className="truncate text-sm font-medium">{output.channel_name}</span>
                    <span className="flex shrink-0 items-center gap-2 text-xs text-ink-mute">
                      {STATUS_LABELS[output.status]}
                      <StatusDot status={STATUS_COLORS[output.status]} label={false} />
                    </span>
                  </div>

                  <p className="line-clamp-2 text-sm text-ink-dim">{output.caption_text || '—'}</p>

                  <div className="flex flex-wrap gap-1 text-xs">
                    {output.hashtags.map((tag) => (
                      <span key={tag} className="rounded bg-edge px-2 py-0.5 text-ink-dim">
                        {hashtagLabel(tag)}
                      </span>
                    ))}
                  </div>

                  <div className="flex items-center justify-between border-t border-edge/60 pt-3 text-xs text-ink-mute">
                    <span>Tạo {formatDateTime(output.created_at)}</span>
                    {output.published_at ? <span>Đăng {formatDateTime(output.published_at)}</span> : null}
                  </div>

                  {output.archived_at && output.drive_url ? (
                    <div className="flex items-center justify-between rounded-lg border border-pos/30 bg-pos/10 px-2.5 py-1.5 text-xs">
                      <span className="text-pos">Đã lưu trữ Google Drive</span>
                      <a
                        href={output.drive_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="font-medium text-accent hover:underline"
                      >
                        Mở Drive
                      </a>
                    </div>
                  ) : null}

                  <div className="flex flex-wrap gap-2">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="flex-1"
                      onClick={() =>
                        void copyToClipboard(
                          `${output.caption_text}\n\n${formatHashtags(output.hashtags)}`,
                        )
                      }
                    >
                      Copy caption
                    </Button>
                    {output.social_package && Object.keys(output.social_package).length > 0 ? (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setSocialModalOutput(output)}
                      >
                        Social 5 nền tảng
                      </Button>
                    ) : null}
                    {output.status !== 'published' ? (
                      <Button variant="quiet" size="sm" onClick={() => void handleMarkPublished(output)}>
                        Đánh dấu đăng
                      </Button>
                    ) : null}
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => void handleDelete(output)}
                    >
                      Xoá
                    </Button>
                  </div>

                  {videoUrl ? (
                    <a
                      href={videoUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="block text-center text-sm text-ink-dim transition-colors duration-150 hover:text-ink"
                    >
                      Mở video
                    </a>
                  ) : output.drive_url ? (
                    <a
                      href={output.drive_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="block text-center text-sm text-accent transition-colors duration-150 hover:underline"
                    >
                      Xem trên Google Drive
                    </a>
                  ) : null}
                </div>
              </article>
            )
          })}
        </div>
      )}

      {socialModalOutput ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4"
          onClick={() => setSocialModalOutput(null)}
        >
          <div
            className="w-full max-w-2xl rounded-xl border border-edge bg-panel p-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-4 flex items-center justify-between">
              <div>
                <h3 className="font-medium">Gói Social 5 nền tảng · {socialModalOutput.channel_name}</h3>
                <p className="text-xs text-ink-mute">{socialModalOutput.filename}</p>
              </div>
              <Button variant="quiet" size="sm" onClick={() => setSocialModalOutput(null)}>
                Đóng
              </Button>
            </div>
            <SocialPackageTabs
              socialPackage={socialModalOutput.social_package}
              onCopy={(msg) => setNotice(msg)}
            />
          </div>
        </div>
      ) : null}
    </PageShell>
  )
}