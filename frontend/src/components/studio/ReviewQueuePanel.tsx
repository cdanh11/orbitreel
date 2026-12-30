import { useState } from 'react'
import { IconCheck, IconFilm, IconX } from '../Icons'
import { Badge, Button, Card } from '../ui'
import {
  approveProject,
  rejectProject,
  type ProductionProject,
} from '../../lib/api'
import { formatDateTime } from '../../lib/format'

export interface ReviewQueuePanelProps {
  projects: ProductionProject[]
  onSelectProject: (project: ProductionProject) => void
  onUpdated: (updated: ProductionProject) => void
  onNotify?: (msg: string, tone?: 'success' | 'error' | 'info') => void
}

export function ReviewQueuePanel({
  projects,
  onSelectProject,
  onUpdated,
  onNotify,
}: ReviewQueuePanelProps) {
  const [busyId, setBusyId] = useState<number | null>(null)
  const [showAll, setShowAll] = useState(false)

  const awaiting = projects.filter((p) => p.status === 'awaiting_review')
  const items = showAll ? projects.slice(0, 20) : awaiting

  const handleApprove = async (project: ProductionProject) => {
    const reason = window.prompt(
      'Lý do duyệt xuất bản (bắt buộc):',
      'Admin đã kiểm tra nội dung, âm thanh và số liệu',
    )
    if (!reason || !reason.trim()) return
    setBusyId(project.id)
    try {
      const updated = await approveProject(project.id, reason.trim())
      onUpdated(updated)
      onNotify?.(`Đã duyệt #${project.id} (${project.title})`, 'success')
    } catch (exc) {
      onNotify?.(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setBusyId(null)
    }
  }

  const handleReject = async (project: ProductionProject) => {
    const reason = window.prompt('Lý do từ chối (tuỳ chọn):', '')
    if (reason === null) return
    setBusyId(project.id)
    try {
      const updated = await rejectProject(project.id, reason)
      onUpdated(updated)
      onNotify?.(`Đã từ chối #${project.id}`, 'info')
    } catch (exc) {
      onNotify?.(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setBusyId(null)
    }
  }

  return (
    <Card className="mb-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-edge pb-3">
        <div className="flex items-center gap-2">
          <IconFilm size={16} className="text-accent" />
          <h2 className="text-sm font-semibold text-ink">
            Hàng chờ duyệt (10–15 phút/ngày)
          </h2>
          <Badge tone={awaiting.length > 0 ? 'amber' : 'emerald'}>
            {awaiting.length} chờ duyệt
          </Badge>
        </div>
        <Button
          variant="quiet"
          size="sm"
          onClick={() => setShowAll((v) => !v)}
        >
          {showAll ? `Chỉ xem chờ duyệt (${awaiting.length})` : `Xem gần đây (${projects.length})`}
        </Button>
      </div>

      {items.length === 0 ? (
        <div className="py-6 text-center text-xs text-ink-mute">
          Không có video nào đang chờ duyệt. Tất cả hàng chờ đã sạch!
        </div>
      ) : (
        <div className="mt-3 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
          {items.map((p) => (
            <div
              key={p.id}
              className="flex flex-col justify-between gap-3 rounded-xl border border-edge bg-deep/60 p-3.5 text-xs"
            >
              <div>
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] text-ink-mute">
                    #{p.id} · {p.channel_name || `Kênh #${p.channel_id}`}
                  </span>
                  <Badge
                    tone={
                      p.status === 'awaiting_review'
                        ? 'amber'
                        : p.status === 'approved'
                          ? 'emerald'
                          : p.status === 'rejected' || p.status === 'failed'
                            ? 'red'
                            : 'neutral'
                    }
                  >
                    {p.status}
                  </Badge>
                </div>
                <button
                  type="button"
                  onClick={() => onSelectProject(p)}
                  className="mt-1.5 line-clamp-2 text-left text-sm font-medium text-ink hover:text-accent"
                >
                  {p.title}
                </button>
                <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-ink-mute">
                  <span>{p.aspect_ratio}</span>
                  <span>·</span>
                  <span>{formatDateTime(p.created_at)}</span>
                  {p.qa_report?.passed !== undefined ? (
                    <>
                      <span>·</span>
                      <span className={`font-mono ${p.qa_report.passed ? 'text-emerald-300' : 'text-amber-300'}`}>
                        QA {p.qa_report.passed ? 'PASS' : 'WARN'}
                      </span>
                    </>
                  ) : null}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 border-t border-edge/60 pt-2.5">
                <Button
                  variant="quiet"
                  size="sm"
                  onClick={() => onSelectProject(p)}
                >
                  Xem
                </Button>
                <Button
                  variant="success"
                  size="sm"
                  disabled={busyId === p.id || !p.output_id}
                  onClick={() => void handleApprove(p)}
                >
                  <IconCheck size={13} />
                  <span>Duyệt</span>
                </Button>
                <Button
                  variant="danger"
                  size="sm"
                  disabled={busyId === p.id}
                  onClick={() => void handleReject(p)}
                >
                  <IconX size={13} />
                  <span>Từ chối</span>
                </Button>
              </div>
            </div>
          ))}
        </div>
      )}
    </Card>
  )
}
