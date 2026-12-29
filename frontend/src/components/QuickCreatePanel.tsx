import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button, ProgressBar } from './ui'
import {
  getJob,
  listChannels,
  quickStart,
  type Channel,
  type Job,
  type JobStatus,
} from '../lib/api'

const TEMPLATE_LABELS: Record<string, string> = {
  title_card: 'Title card',
  karaoke: 'Karaoke',
  minimal_hook: 'Hook tối giản',
}

const STATUS_LABELS: Record<JobStatus, string> = {
  queued: 'Đang chờ',
  running: 'Đang render',
  done: 'Xong',
  failed: 'Lỗi',
}

const isTerminal = (job: Job) => job.status === 'done' || job.status === 'failed'

export function QuickCreatePanel({ onFinished }: { onFinished?: () => void }) {
  const [channels, setChannels] = useState<Channel[]>([])
  const [selected, setSelected] = useState<number[]>([])
  const [requestedCount, setRequestedCount] = useState(1)
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [jobs, setJobs] = useState<Job[]>([])
  const [loadingChannels, setLoadingChannels] = useState(true)
  const finishedRef = useRef(onFinished)

  useEffect(() => {
    finishedRef.current = onFinished
  }, [onFinished])

  useEffect(() => {
    let alive = true
    listChannels()
      .then((rows) => {
        if (!alive) return
        const active = rows.filter((c) => c.active)
        setChannels(active)
        setSelected(active.slice(0, 3).map((c) => c.id))
      })
      .catch((exc: unknown) => {
        if (alive) setError(exc instanceof Error ? exc.message : String(exc))
      })
      .finally(() => {
        if (alive) setLoadingChannels(false)
      })
    return () => {
      alive = false
    }
  }, [])

  const pollJobs = useCallback(async (ids: number[]) => {
    if (ids.length === 0) return
    try {
      const rows = await Promise.all(ids.map((id) => getJob(id)))
      setJobs(rows)
      if (rows.every(isTerminal)) {
        finishedRef.current?.()
      }
    } catch {
      // Lỗi mạng tạm thời: để vòng poll sau thử lại.
    }
  }, [])

  useEffect(() => {
    const ids = jobs.map((j) => j.id)
    if (ids.length === 0 || jobs.every(isTerminal)) return
    const timer = window.setInterval(() => void pollJobs(ids), 1500)
    return () => window.clearInterval(timer)
  }, [jobs, pollJobs])

  const toggle = (id: number) => {
    setSelected((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id)
      if (prev.length >= 3) return prev
      return [...prev, id]
    })
  }

  const handleCreate = async () => {
    if (selected.length === 0) return
    setCreating(true)
    setError(null)
    setNotice(null)
    setJobs([])
    try {
      const result = await quickStart({
        channel_ids: selected,
        requested_count: requestedCount,
      })
      setJobs(result.jobs)
      if (result.skipped.length > 0) {
        setNotice(
          result.skipped.map((s) => `Bỏ qua kênh #${s.channel_id}: ${s.reason}`).join(' · '),
        )
      }
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreating(false)
    }
  }

  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Kênh #${id}`
  const running = jobs.some((j) => !isTerminal(j))
  const doneCount = jobs.filter((j) => j.status === 'done').length

  return (
    <section className="rounded-xl border border-edge bg-panel p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-medium">Tạo video một chạm</h2>
          <p className="mt-1 max-w-xl text-sm text-ink-dim">
            Chọn tối đa 3 kênh. Mỗi kênh nhận clip, nhạc và caption ngẫu nhiên, video xong nằm trong
            Thành phẩm.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <label className="text-xs text-ink-mute" htmlFor="quick-count">
            Ứng viên
          </label>
          <select
            id="quick-count"
            value={requestedCount}
            onChange={(e) => setRequestedCount(Number(e.target.value))}
            className="h-8 rounded-lg border border-edge bg-raised px-2 text-sm text-ink outline-none focus:border-ink-mute"
            disabled={running || creating}
          >
            <option value={1}>1</option>
            <option value={2}>2</option>
            <option value={3}>3</option>
          </select>
          <Button
            variant="primary"
            onClick={() => void handleCreate()}
            disabled={creating || running || selected.length === 0}
          >
            {creating ? 'Đang tạo…' : running ? 'Đang render…' : 'Tạo video'}
          </Button>
        </div>
      </div>

      {loadingChannels ? (
        <p className="mt-4 text-sm text-ink-mute">Đang tải kênh…</p>
      ) : channels.length === 0 ? (
        <p className="mt-4 text-sm text-ink-dim">
          Chưa có kênh nào đang bật. Bật kênh ở trang Kênh trước.
        </p>
      ) : (
        <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {channels.map((channel) => {
            const active = selected.includes(channel.id)
            return (
              <button
                key={channel.id}
                type="button"
                onClick={() => toggle(channel.id)}
                disabled={running || creating}
                className={`flex items-start gap-3 rounded-lg border px-3 py-3 text-left transition-colors duration-150 disabled:opacity-60 ${
                  active
                    ? 'border-accent/70 bg-raised'
                    : 'border-edge bg-panel hover:border-ink-mute'
                }`}
              >
                <span
                  className="mt-1 size-2.5 shrink-0 rounded-full"
                  style={{ backgroundColor: channel.accent_color }}
                />
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium">{channel.name}</span>
                  <span className="mt-0.5 block text-xs text-ink-mute">
                    {TEMPLATE_LABELS[channel.template] ?? channel.template} ·{' '}
                    {channel.duration_s}s
                    {channel.music_mood ? ` · ${channel.music_mood}` : ''}
                  </span>
                </span>
              </button>
            )
          })}
        </div>
      )}

      {error ? <p className="mt-4 text-sm text-neg">{error}</p> : null}
      {notice ? <p className="mt-4 text-sm text-warn">{notice}</p> : null}

      {jobs.length > 0 ? (
        <div className="mt-5 space-y-3 border-t border-edge/60 pt-4">
          <div className="flex items-center justify-between text-xs text-ink-mute">
            <span>
              {doneCount}/{jobs.length} video xong
            </span>
            {!running ? (
              <Link to="/outputs" className="text-accent hover:underline">
                Mở Thành phẩm
              </Link>
            ) : null}
          </div>
          {jobs.map((job) => (
            <div key={job.id} className="rounded-lg border border-edge bg-raised px-3 py-3">
              <div className="mb-2 flex items-center justify-between gap-3 text-sm">
                <span className="flex min-w-0 items-center gap-2">
                  <span className="font-mono text-xs text-ink-mute">#{job.id}</span>
                  <span className="truncate">{channelName(job.channel_id)}</span>
                </span>
                <span
                  className={
                    job.status === 'failed'
                      ? 'text-neg'
                      : job.status === 'done'
                        ? 'text-pos'
                        : 'text-ink-dim'
                  }
                >
                  {STATUS_LABELS[job.status]}
                </span>
              </div>
              <ProgressBar
                value={job.progress}
                tone={job.status === 'failed' ? 'neg' : job.status === 'done' ? 'ok' : 'accent'}
              />
              {job.status === 'failed' && job.error ? (
                <p className="mt-2 line-clamp-2 text-xs text-neg" title={job.error}>
                  {job.error}
                </p>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}
    </section>
  )
}
