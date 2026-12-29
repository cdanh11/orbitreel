import { IconRefresh, IconTrash } from '../Icons'
import { StatusDot } from '../StatusDot'
import { Badge, Button, ProgressBar, SkeletonCard } from '../ui'
import type { ProductionProject } from '../../lib/api'
import { STATUS_DOT, STATUS_LABELS, typeBadge } from './studioHelpers'

interface StudioProjectListProps {
  projects: ProductionProject[]
  selectedId: number | null
  loading: boolean
  onSelect: (projectId: number) => void
  onDelete: (project: ProductionProject) => void
  onRefresh: () => void
}

export function StudioProjectList({
  projects,
  selectedId,
  loading,
  onSelect,
  onDelete,
  onRefresh,
}: StudioProjectListProps) {
  return (
    <section className="rounded-xl border border-edge bg-panel p-4 lg:col-span-4">
      <div className="mb-3 flex items-center justify-between">
        <h3 className="text-sm font-medium text-ink">
          Danh sách dự án ({projects.length})
        </h3>
        <Button variant="quiet" size="sm" onClick={onRefresh}>
          <IconRefresh size={13} />
          <span>Làm mới</span>
        </Button>
      </div>

      {loading ? (
        <div className="space-y-2">
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : projects.length === 0 ? (
        <p className="py-12 text-center text-xs text-ink-mute">
          Chưa có dự án nào. Hãy tạo sản phẩm, video Healing hoặc quét inbox/ ở trên.
        </p>
      ) : (
        <div className="max-h-[760px] space-y-2 overflow-y-auto pr-1">
          {projects.map((p) => {
            const badge = typeBadge(p.content_type)
            const isSelected = selectedId === p.id
            return (
              <div
                key={p.id}
                onClick={() => onSelect(p.id)}
                className={`cursor-pointer rounded-xl border p-3 transition-colors ${
                  isSelected
                    ? 'border-accent bg-raised'
                    : 'border-edge bg-deep hover:border-ink-mute'
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <Badge tone={badge.tone}>{badge.label}</Badge>
                      <span className="font-mono text-[11px] text-ink-mute">#{p.id}</span>
                      <StatusDot status={STATUS_DOT[p.status] ?? 'warn'} label={false} />
                    </div>
                    <div className="mt-1.5 truncate text-sm font-medium text-ink">
                      {p.title}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-ink-mute">
                      <span>{p.aspect_ratio}</span>
                      <span>·</span>
                      <span>{STATUS_LABELS[p.status] ?? p.status}</span>
                      {typeof p.qa_report?.score === 'number' ? (
                        <>
                          <span>·</span>
                          <span className={p.qa_report.passed ? 'text-pos' : 'text-neg'}>
                            QA {p.qa_report.score}
                          </span>
                        </>
                      ) : null}
                    </div>
                  </div>
                  <Button
                    variant="danger"
                    size="sm"
                    onClick={(e) => {
                      e.stopPropagation()
                      onDelete(p)
                    }}
                    title="Xoá dự án"
                  >
                    <IconTrash size={13} />
                  </Button>
                </div>
                <div className="mt-2">
                  <ProgressBar
                    value={p.progress}
                    tone={
                      p.status === 'failed' || p.status === 'rejected'
                        ? 'neg'
                        : p.status === 'approved' || p.status === 'awaiting_review'
                          ? 'ok'
                          : 'accent'
                    }
                  />
                </div>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}
