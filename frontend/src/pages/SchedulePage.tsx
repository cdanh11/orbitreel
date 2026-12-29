import { useCallback, useEffect, useState } from 'react'
import { PageShell } from '../components/PageShell'
import { Button, Field, Select, SkeletonCard, TextInput, Toggle } from '../components/ui'
import { StatusDot } from '../components/StatusDot'
import { EmptyState } from '../components/PageShell'
import { formatDateTime } from '../lib/format'
import {
  createSchedule,
  deleteSchedule,
  getSchedulerStatus,
  listChannels,
  listSchedules,
  listScheduleLogs,
  startScheduler,
  stopScheduler,
  updateSchedule,
  type Channel,
  type Schedule,
  type ScheduleCreate,
  type ScheduleLog,
  type CheckStatus,
} from '../lib/api'

const STATUS_LABELS: Record<string, string> = {
  started: 'Đang chạy',
  success: 'Thành công',
  failed: 'Thất bại',
}

const STATUS_COLORS: Record<string, CheckStatus> = {
  started: 'ok',
  success: 'ok',
  failed: 'fail',
}

export function SchedulePage() {
  const [channels, setChannels] = useState<Channel[]>([])
  const [schedules, setSchedules] = useState<Schedule[]>([])
  const [schedulerStatus, setSchedulerStatus] = useState<{ running: boolean; jobs: number } | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadingData, setLoadingData] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const [showCreateModal, setShowCreateModal] = useState(false)
  const [editingSchedule, setEditingSchedule] = useState<Schedule | null>(null)
  const [viewLogsFor, setViewLogsFor] = useState<number | null>(null)
  const [logs, setLogs] = useState<ScheduleLog[]>([])

  const [form, setForm] = useState<ScheduleCreate>({ channel_id: 0, cron: '0 6 * * *', enabled: false, requested_count: 1 })

  const loadChannels = useCallback(async () => {
    try {
      const rows = await listChannels()
      setChannels(rows.filter((c) => c.active))
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }, [])

  const loadSchedules = useCallback(async () => {
    try {
      const rows = await listSchedules()
      setSchedules(rows)
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoadingData(false)
    }
  }, [])

  const loadSchedulerStatus = useCallback(async () => {
    try {
      const status = await getSchedulerStatus()
      setSchedulerStatus(status)
    } catch {
      // ignore
    }
  }, [])

  useEffect(() => {
    loadChannels()
    loadSchedules()
    loadSchedulerStatus()
  }, [loadChannels, loadSchedules, loadSchedulerStatus])

  const handleCreate = async () => {
    if (!form.channel_id) return
    setLoading(true)
    setError(null)
    try {
      await createSchedule(form)
      setShowCreateModal(false)
      setForm({ channel_id: 0, cron: '0 6 * * *', enabled: false, requested_count: 1 })
      await loadSchedules()
      await loadSchedulerStatus()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }

  const handleUpdate = async (schedule: Schedule) => {
    if (!editingSchedule) return
    setLoading(true)
    setError(null)
    try {
      await updateSchedule(schedule.id, {
        cron: schedule.cron,
        enabled: schedule.enabled,
        requested_count: schedule.requested_count,
      })
      setEditingSchedule(null)
      await loadSchedules()
      await loadSchedulerStatus()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }

  const handleDelete = async (id: number) => {
    if (!window.confirm('Xoá lịch này?')) return
    try {
      await deleteSchedule(id)
      await loadSchedules()
      await loadSchedulerStatus()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleToggleEnable = async (schedule: Schedule) => {
    try {
      await updateSchedule(schedule.id, { enabled: !schedule.enabled })
      await loadSchedules()
      await loadSchedulerStatus()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleViewLogs = async (scheduleId: number) => {
    setViewLogsFor(scheduleId)
    try {
      const logRows = await listScheduleLogs(scheduleId)
      setLogs(logRows)
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleStartScheduler = async () => {
    try {
      await startScheduler()
      await loadSchedulerStatus()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleStopScheduler = async () => {
    try {
      await stopScheduler()
      await loadSchedulerStatus()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const cronDescriptions: Record<string, string> = {
    '0 6 * * *': 'Mỗi ngày 06:00 sáng',
    '0 12 * * *': 'Mỗi ngày 12:00 trưa',
    '0 18 * * *': 'Mỗi ngày 18:00 chiều',
    '0 22 * * *': 'Mỗi ngày 22:00 tối',
    '0 */6 * * *': 'Mỗi 6 giờ',
    '0 */4 * * *': 'Mỗi 4 giờ',
    '0 */2 * * *': 'Mỗi 2 giờ',
  }

  return (
    <PageShell
      title="Lịch chạy"
      subtitle="Tự sinh video mỗi ngày cho từng kênh"
      actions={
        <div className="flex items-center gap-2">
          {schedulerStatus?.running ? (
            <Button variant="ghost" size="sm" onClick={handleStopScheduler}>
              Dừng scheduler
            </Button>
          ) : (
            <Button variant="ghost" size="sm" onClick={handleStartScheduler}>
              Khởi động scheduler
            </Button>
          )}
          <Button variant="primary" onClick={() => setShowCreateModal(true)}>
            Tạo lịch mới
          </Button>
        </div>
      }
    >
      {error ? <p className="mb-4 text-sm text-neg">{error}</p> : null}

      <div className="mb-6 rounded-xl border border-edge bg-panel p-4">
        <h3 className="mb-3 font-medium">Trạng thái scheduler</h3>
        <div className="grid gap-4 sm:grid-cols-3 text-sm">
          <div>
            <span className="text-ink-mute">Trạng thái: </span>
            <span className="inline-flex items-center gap-2">
              <StatusDot status={schedulerStatus?.running ? 'ok' : 'fail'} label={false} />
              <span className={schedulerStatus?.running ? 'text-pos' : 'text-neg'}>
                {schedulerStatus?.running ? 'Đang chạy' : 'Đã dừng'}
              </span>
            </span>
          </div>
          <div>
            <span className="text-ink-mute">Số job đã lên lịch: </span>
            <span className="font-mono tabular-nums">{schedulerStatus?.jobs ?? 0}</span>
          </div>
          <div>
            <span className="text-ink-mute">Múi giờ: </span>
            <span className="font-mono">Asia/Ho_Chi_Minh</span>
          </div>
        </div>
      </div>

      {loadingData ? (
        <div className="space-y-4">
          {Array.from({ length: 2 }).map((_, i) => (
            <SkeletonCard key={i} />
          ))}
        </div>
      ) : schedules.length === 0 ? (
        <EmptyState
          lead="Chưa có lịch nào"
          detail="Mỗi kênh sẽ có một giờ chạy riêng, bật tắt được, kèm lần chạy kế tiếp và nhật ký những lần đã chạy."
          frameLabel="mỗi ngày một video"
        />
      ) : (
        <div className="space-y-4">
          {schedules.map((schedule) => (
            <div
              key={schedule.id}
              className="rounded-xl border border-edge bg-panel p-5"
            >
              <div className="flex items-start justify-between gap-4">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-3">
                    <span className="font-medium">{schedule.channel_name}</span>
                    <Toggle
                      checked={schedule.enabled}
                      onChange={() => handleToggleEnable(schedule)}
                      label={schedule.enabled ? 'Đang bật' : 'Đang tắt'}
                    />
                    <span className="text-xs text-ink-mute">
                      {cronDescriptions[schedule.cron] ?? schedule.cron}
                    </span>
                  </div>
                  <div className="mt-2 flex items-center gap-4 text-xs text-ink-dim">
                    <span>Ứng viên/lần: {schedule.requested_count}</span>
                    {schedule.last_run_at && (
                      <span>Lần trước: {formatDateTime(schedule.last_run_at)}</span>
                    )}
                    {schedule.next_run_at && (
                      <span className="text-accent font-medium">
                        Lần sau: {formatDateTime(schedule.next_run_at)}
                      </span>
                    )}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <Button variant="quiet" size="sm" onClick={() => handleViewLogs(schedule.id)}>
                    Nhật ký
                  </Button>
                  {schedule.enabled && (
                    <Button variant="quiet" size="sm" onClick={() => setEditingSchedule(schedule)}>
                      Sửa
                    </Button>
                  )}
                  <Button variant="danger" size="sm" onClick={() => handleDelete(schedule.id)}>
                    Xoá
                  </Button>
                </div>
              </div>

              {editingSchedule?.id === schedule.id && (
                <div className="mt-4 pt-4 border-t border-edge flex gap-4 flex-wrap">
                  <Field label="Cron">
                    <TextInput
                      value={editingSchedule.cron}
                      onChange={(e) => setEditingSchedule({ ...editingSchedule, cron: e.target.value })}
                      placeholder="0 6 * * *"
                    />
                  </Field>
                  <Field label="Ứng viên">
                    <TextInput
                      type="number"
                      min={1}
                      max={5}
                      value={String(editingSchedule.requested_count)}
                      onChange={(e) => setEditingSchedule({ ...editingSchedule, requested_count: Number(e.target.value) })}
                    />
                  </Field>
                  <div className="flex items-end">
                    <Button variant="primary" size="sm" onClick={() => handleUpdate(editingSchedule)} disabled={loading}>
                      Lưu
                    </Button>
                    <Button variant="quiet" size="sm" onClick={() => setEditingSchedule(null)}>
                      Huỷ
                    </Button>
                  </div>
                </div>
              )}

              {viewLogsFor === schedule.id && (
                <div className="mt-4 pt-4 border-t border-edge">
                  <div className="flex items-center justify-between mb-2">
                    <h4 className="font-medium">Nhật ký chạy</h4>
                    <Button variant="quiet" size="sm" onClick={() => setViewLogsFor(null)}>
                      Đóng
                    </Button>
                  </div>
                  {logs.length === 0 ? (
                    <p className="text-sm text-ink-dim">Chưa có lần chạy nào.</p>
                  ) : (
                    <div className="space-y-2 max-h-60 overflow-y-auto">
                      {logs.map((log) => (
                        <div
                          key={log.id}
                          className="flex items-center gap-3 text-sm rounded-lg border border-edge bg-raised p-3"
                        >
                          <StatusDot status={STATUS_COLORS[log.status]} />
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="font-medium">{STATUS_LABELS[log.status] ?? log.status}</span>
                              {log.started_at && (
                                <span className="text-ink-dim">{formatDateTime(log.started_at)}</span>
                              )}
                            </div>
                            {log.error && (
                              <div className="text-neg truncate">{log.error}</div>
                            )}
                          </div>
                          {log.job_id && (
                            <span className="font-mono text-xs text-ink-dim">Job #{log.job_id}</span>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {showCreateModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
          <div className="rounded-xl border border-edge bg-panel p-6 w-full max-w-md">
            <h3 className="mb-4 font-medium">Tạo lịch chạy mới</h3>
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

              <Field label="Cron (múi giờ Asia/Ho_Chi_Minh)">
                <Select
                  value={form.cron}
                  onChange={(e) => setForm({ ...form, cron: e.target.value })}
                >
                  <option value="0 6 * * *">Mỗi ngày 06:00 sáng</option>
                  <option value="0 12 * * *">Mỗi ngày 12:00 trưa</option>
                  <option value="0 18 * * *">Mỗi ngày 18:00 chiều</option>
                  <option value="0 22 * * *">Mỗi ngày 22:00 tối</option>
                  <option value="0 */6 * * *">Mỗi 6 giờ</option>
                  <option value="0 */4 * * *">Mỗi 4 giờ</option>
                  <option value="0 */2 * * *">Mỗi 2 giờ</option>
                </Select>
                <p className="mt-1 text-xs text-ink-dim">Định dạng cron: phút giờ ngày tháng thứ</p>
              </Field>

              <Field label="Ứng viên mỗi lần">
                <TextInput
                  type="number"
                  min={1}
                  max={5}
                  value={String(form.requested_count)}
                  onChange={(e) => setForm({ ...form, requested_count: Number(e.target.value) })}
                />
              </Field>

              <Field label="Bật ngay">
                <Toggle
                  checked={form.enabled ?? false}
                  onChange={(checked) => setForm({ ...form, enabled: checked })}
                  label="Bật lịch này ngay sau khi tạo"
                />
              </Field>

              <div className="flex gap-2 pt-2">
                <Button variant="primary" className="flex-1" onClick={handleCreate} disabled={loading || !form.channel_id}>
                  {loading ? 'Đang tạo...' : 'Tạo lịch'}
                </Button>
                <Button variant="quiet" className="flex-1" onClick={() => setShowCreateModal(false)}>
                  Huỷ
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}
    </PageShell>
  )
}