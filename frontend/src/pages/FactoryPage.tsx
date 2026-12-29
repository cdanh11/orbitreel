import { useCallback, useEffect, useState } from 'react'
import { PageShell } from '../components/PageShell'
import { Button, Field, Select, SkeletonCard, TextInput } from '../components/ui'
import { StatusDot } from '../components/StatusDot'
import {
  createJob,
  deleteJob,
  deleteUnpickedOutputs,
  getJob,
  getQueueStatus,
  listChannels,
  listClips,
  listJobOutputs,
  listJobs,
  pickOutput,
  retryJob,
  type Channel,
  type Clip,
  type Job,
  type JobCreate,
  type JobStatus,
  type Output,
  type CheckStatus,
} from '../lib/api'
import { formatDuration, mediaOutUrl } from '../lib/format'

const STATUS_COLORS: Record<JobStatus, CheckStatus> = {
  queued: 'warn',
  running: 'ok',
  done: 'ok',
  failed: 'fail',
}

const STATUS_LABELS: Record<JobStatus, string> = {
  queued: 'Đang chờ',
  running: 'Đang chạy',
  done: 'Hoàn thành',
  failed: 'Thất bại',
}

const MODE_LABELS: Record<string, string> = {
  auto: 'Tự động (auto)',
  manual: 'Tự chọn clip (manual)',
  own_video: 'Video của mình (own_video)',
}

export function FactoryPage() {
  const [channels, setChannels] = useState<Channel[]>([])
  const [clips, setClips] = useState<Clip[]>([])
  const [jobs, setJobs] = useState<Job[]>([])
  const [selectedJob, setSelectedJob] = useState<Job | null>(null)
  const [jobOutputs, setJobOutputs] = useState<Output[]>([])
  const [queueStatus, setQueueStatus] = useState<{ pending: number; worker_alive: boolean } | null>(null)

  const [form, setForm] = useState<JobCreate>({ channel_id: 0, mode: 'auto', requested_count: 1 })
  const [creating, setCreating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [polling, setPolling] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [loadingJobs, setLoadingJobs] = useState(true)

  const reloadJobs = useCallback(async () => {
    setJobs(await listJobs())
  }, [])

  const loadQueueStatus = useCallback(async () => {
    setQueueStatus(await getQueueStatus())
  }, [])

  const loadClips = useCallback(async () => {
    setClips(await listClips())
  }, [])

  useEffect(() => {
    let alive = true
    const fail = (exc: unknown) => {
      if (alive) setError(exc instanceof Error ? exc.message : String(exc))
    }
    listChannels()
      .then((rows) => {
        if (alive) setChannels(rows)
      })
      .catch(fail)
    listJobs()
      .then((rows) => {
        if (alive) setJobs(rows)
      })
      .catch(fail)
      .finally(() => {
        if (alive) setLoadingJobs(false)
      })
    getQueueStatus()
      .then((s) => {
        if (alive) setQueueStatus(s)
      })
      .catch(fail)
    loadClips().catch(fail)
    return () => {
      alive = false
    }
  }, [loadClips])

  useEffect(() => {
    if (!polling) return
    const interval = setInterval(() => {
      const fail = (exc: unknown) => setError(exc instanceof Error ? exc.message : String(exc))
      reloadJobs().catch(fail)
      loadQueueStatus().catch(fail)
      if (selectedJob) {
        getJob(selectedJob.id).then((j) => {
          setSelectedJob(j)
          if (j.status === 'done' || j.status === 'failed') {
            setPolling(false)
            loadClips().catch(fail)
          }
        }).catch(fail)
        listJobOutputs(selectedJob.id).then(setJobOutputs).catch(fail)
      }
    }, 2000)
    return () => clearInterval(interval)
  }, [polling, selectedJob, reloadJobs, loadQueueStatus])

  const handleCreateJob = async () => {
    if (!form.channel_id) return
    setCreating(true)
    setError(null)
    try {
      const job = await createJob(form)
      setSelectedJob(job)
      setJobOutputs([])
      setPolling(true)
      await reloadJobs()
      await loadQueueStatus()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreating(false)
    }
  }

  const handleSelectJob = async (job: Job) => {
    setSelectedJob(job)
    setJobOutputs(await listJobOutputs(job.id))
    if (job.status === 'running' || job.status === 'queued') {
      setPolling(true)
    }
  }

  const handleRetry = async (job: Job) => {
    const newJob = await retryJob(job.id)
    setSelectedJob(newJob)
    setJobOutputs([])
    setPolling(true)
    await reloadJobs()
  }

  const handleDelete = async (job: Job) => {
    if (!window.confirm(`Xoá job #${job.id}?`)) return
    await deleteJob(job.id)
    if (selectedJob?.id === job.id) {
      setSelectedJob(null)
      setJobOutputs([])
    }
    await reloadJobs()
  }

  const handleRefreshQueue = async () => {
    await loadQueueStatus()
    await reloadJobs()
  }

  const handleClipSelect = (clipId: number) => {
    if (form.mode !== 'manual') return
    const current = form.selected_clip_ids ?? []
    const updated = current.includes(clipId)
      ? current.filter((id) => id !== clipId)
      : [...current, clipId]
    setForm({ ...form, selected_clip_ids: updated })
  }

  const handleVideoUpload = async (file: File) => {
    if (!selectedJob) return
    setUploading(true)
    try {
      const job = await (await import('../lib/api')).uploadJobVideo(selectedJob.id, file)
      setSelectedJob(job)
      setError(null)
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setUploading(false)
    }
  }

  const handlePickOutput = async (output: Output) => {
    if (!selectedJob) return
    try {
      const picked = await pickOutput(selectedJob.id, output.id)
      setJobOutputs(jobOutputs.map((o) => (o.id === output.id ? picked : o)))
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleDeleteUnpicked = async () => {
    if (!selectedJob) return
    if (!window.confirm('Xoá tất cả ứng viên chưa được chọn?')) return
    try {
      await deleteUnpickedOutputs(selectedJob.id)
      setJobOutputs(jobOutputs.filter((o) => o.status === 'picked'))
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const canCreateJob = () => {
    if (!form.channel_id) return false
    if (form.mode === 'manual' && (!form.selected_clip_ids || form.selected_clip_ids.length === 0)) return false
    if (form.mode === 'own_video' && !form.own_video_path) return false
    return true
  }

  return (
    <PageShell
      title="Xưởng sản xuất"
      subtitle="Ghép clip, nhạc và chữ thành một video dọc hoàn chỉnh"
    >
      {error ? <p className="mb-4 text-sm text-neg">{error}</p> : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="lg:col-span-1 rounded-xl border border-edge bg-panel p-5">
          <h3 className="mb-4 font-medium">Tạo job mới</h3>
          <div className="space-y-4">
            <Field label="Kênh">
              <Select
                value={String(form.channel_id)}
                onChange={(e) => setForm({ ...form, channel_id: Number(e.target.value) })}
              >
                <option value="0">— Chọn kênh —</option>
                {channels.map((c) => (
                  <option key={c.id} value={String(c.id)}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>

            <Field label="Chế độ">
              <Select
                value={form.mode}
                onChange={(e) => setForm({ ...form, mode: e.target.value as JobCreate['mode'] })}
              >
                <option value="auto">Tự động (auto)</option>
                <option value="manual">Tự chọn clip (manual)</option>
                <option value="own_video">Video của mình (own_video)</option>
              </Select>
            </Field>

            <Field label="Số ứng viên">
              <TextInput
                type="number"
                min={1}
                max={5}
                value={form.requested_count ?? 1}
                onChange={(e) => setForm({ ...form, requested_count: Number(e.target.value) })}
              />
            </Field>

            {form.mode === 'manual' && (
              <div className="space-y-2">
                <Field label="Chọn clip ({form.selected_clip_ids?.length ?? 0})">
                  <div className="max-h-48 overflow-y-auto space-y-1 border border-edge/60 rounded p-2">
                    {clips.filter((c) => c.orientation === 'portrait').map((clip) => (
                      <label key={clip.id} className="flex items-center gap-2 cursor-pointer text-sm">
                        <input
                          type="checkbox"
                          checked={form.selected_clip_ids?.includes(clip.id) ?? false}
                          onChange={() => handleClipSelect(clip.id)}
                          className="accent-accent"
                        />
                        <span className="truncate">{clip.path?.split('/').pop() ?? '—'}</span>
                      </label>
                    ))}
                    {clips.filter((c) => c.orientation === 'portrait').length === 0 && (
                      <p className="text-ink-dim text-sm">Chưa có clip dọc nào. Hãy tải clip ở trang Kho clip.</p>
                    )}
                  </div>
                </Field>
              </div>
            )}

            {form.mode === 'own_video' && (
              <div className="space-y-2">
                <Field label="Video của bạn">
                  <div className="border-2 border-dashed border-edge/60 rounded-lg p-4 text-center">
                    <input
                      type="file"
                      accept="video/mp4,video/quicktime,video/x-matroska,video/webm"
                      onChange={(e) => {
                        const file = e.target.files?.[0]
                        if (file) handleVideoUpload(file)
                      }}
                      disabled={uploading || !selectedJob}
                      className="hidden"
                      id="video-upload"
                    />
                    <label
                      htmlFor="video-upload"
                      className="cursor-pointer text-accent hover:underline"
                      style={{ display: selectedJob ? 'block' : 'none' }}
                    >
                      {uploading ? 'Đang tải...' : 'Chọn file video (MP4, MOV, MKV, WebM)'}
                    </label>
                    {!selectedJob && (
                      <p className="text-ink-dim text-sm">Tạo job trước để upload video</p>
                    )}
                    {form.own_video_path && (
                      <p className="mt-2 text-sm text-ink-dim">Đã chọn: {form.own_video_path.split('/').pop()}</p>
                    )}
                  </div>
                </Field>
              </div>
            )}

            <div className="pt-2 border-t border-edge/60">
              <Button variant="primary" className="w-full" onClick={handleCreateJob} disabled={creating || !canCreateJob()}>
                {creating ? 'Đang tạo...' : 'Tạo job'}
              </Button>
            </div>
          </div>
        </div>

        <div className="lg:col-span-2 rounded-xl border border-edge bg-panel p-5 flex flex-col">
          <div className="flex items-center justify-between mb-4">
            <h3 className="font-medium">Danh sách job</h3>
            <div className="flex items-center gap-4 text-sm text-ink-dim">
              <span>Queue: {queueStatus?.pending ?? 0} pending</span>
              <StatusDot status={queueStatus?.worker_alive ? 'ok' : 'fail'} />
              <Button variant="quiet" size="sm" onClick={handleRefreshQueue}>
                Làm mới
              </Button>
            </div>
          </div>

          <div className="flex-1 overflow-y-auto min-h-[300px]">
            {loadingJobs ? (
              <div className="space-y-2">
                {Array.from({ length: 3 }).map((_, i) => (
                  <SkeletonCard key={i} />
                ))}
              </div>
            ) : jobs.length === 0 ? (
              <div className="text-center text-ink-mute py-12">
                Chưa có job nào. Chọn kênh và bấm "Tạo job" để bắt đầu.
              </div>
            ) : (
              <div className="space-y-2">
                {jobs.map((job) => (
                  <div
                    key={job.id}
                    className={`rounded-lg border p-3 cursor-pointer transition-colors ${
                      selectedJob?.id === job.id ? 'border-accent bg-raised' : 'border-edge hover:border-ink-mute'
                    }`}
                    onClick={() => handleSelectJob(job)}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs text-ink-dim">#{job.id}</span>
                        <StatusDot status={STATUS_COLORS[job.status]} label={false} />
                        <span className="text-sm text-ink-dim">{STATUS_LABELS[job.status]}</span>
                        <span className="px-2 py-0.5 text-xs text-ink-mute bg-deep rounded">
                          {MODE_LABELS[job.mode] ?? job.mode}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 text-xs text-ink-mute">
                        <span>Tiến độ: {job.progress}%</span>
                        {job.status === 'failed' && job.error && (
                          <span className="text-neg truncate max-w-xs" title={job.error}>
                            {job.error}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="mt-2 flex items-center gap-4 text-xs text-ink-dim">
                      <span>Ứng viên: {job.requested_count}</span>
                      {job.started_at && <span>Bắt đầu: {new Date(job.started_at).toLocaleString()}</span>}
                      {job.finished_at && <span>Kết thúc: {new Date(job.finished_at).toLocaleString()}</span>}
                    </div>
                    {job.status === 'failed' && (
                      <div className="mt-2 flex gap-2">
                        <Button variant="quiet" size="sm" onClick={(e) => { e.stopPropagation(); handleRetry(job); }}>
                          Thử lại
                        </Button>
                        <Button variant="danger" size="sm" onClick={(e) => { e.stopPropagation(); handleDelete(job); }}>
                          Xoá
                        </Button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {selectedJob && (
        <div className="mt-6 rounded-xl border border-edge bg-panel p-5">
          <div className="flex items-center justify-between mb-4">
            <h3 className="font-medium">Ứng viên của job #{selectedJob.id}</h3>
            {jobOutputs.some((o) => o.status === 'draft') && (
              <Button variant="danger" size="sm" onClick={handleDeleteUnpicked}>
                Xoá ứng viên chưa chọn
              </Button>
            )}
          </div>
          {jobOutputs.length === 0 ? (
            <p className="text-ink-dim">Chưa có ứng viên nào. Job đang chạy...</p>
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {jobOutputs.map((output) => (
                <div
                  key={output.id}
                  className={`rounded-lg border p-4 transition-colors ${
                    output.status === 'picked' ? 'border-accent bg-raised' : 'border-edge bg-raised'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 mb-2">
                    <span className="font-mono text-sm">Ứng viên #{output.candidate_index + 1}</span>
                    <StatusDot status={output.status === 'picked' ? 'ok' : 'warn'} label={false} />
                  </div>
                  <p className="text-sm text-ink-dim mb-2 truncate">{output.caption_text || '—'}</p>
                  <div className="flex items-center justify-between text-xs text-ink-mute">
                    <span>{formatDuration(output.duration_s)}</span>
                    <div className="flex items-center gap-2">
                      <a
                        href={mediaOutUrl(output.path) ?? undefined}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-accent hover:underline"
                      >
                        Xem / Tải
                      </a>
                      {output.status === 'draft' && (
                        <Button variant="quiet" size="sm" onClick={() => handlePickOutput(output)}>
                          Chọn
                        </Button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </PageShell>
  )
}