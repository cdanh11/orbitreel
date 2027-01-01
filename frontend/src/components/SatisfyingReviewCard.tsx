import { useEffect, useState } from 'react'
import { IconCheck, IconFilm, IconRadar, IconShield, IconX } from './Icons'
import { Badge, Button, Card, TextInput } from './ui'
import {
  selectProjectPackage,
  type HunterContentBrief,
  type HunterRawSignal,
  type HunterScoreBreakdown,
  type ProductionProject,
} from '../lib/api'

export const HUNTER_SCORE_AXES = [
  { key: 'outlier_signal', label: 'Outlier' },
  { key: 'visual_hook_2s', label: 'Hook 2s' },
  { key: 'escalation_climax', label: 'Climax' },
  { key: 'zero_cost_render_fit', label: 'Render Fit' },
  { key: 'brand_safety', label: 'Brand Safety' },
] as const

export const PHYSICS_QA_GATES = [
  { key: 'ball_conservation', label: 'Ball Conservation' },
  { key: 'no_interpenetration', label: 'No Interpenetration' },
  { key: 'no_stuck_bodies', label: 'No Stuck Bodies' },
  { key: 'no_frozen_screen', label: 'No Frozen Screen' },
  { key: 'audio_lufs_and_peak', label: 'Audio LUFS & Peak' },
  { key: 'native_resolution_fps', label: 'Native Resolution & FPS' },
] as const

export interface SatisfyingReviewCardProps {
  project: ProductionProject
  onApprove: (projectId: number, reason: string) => Promise<void> | void
  onReject?: (projectId: number, reason: string) => Promise<void> | void
  onSelectPackage?: (projectId: number, optionIndex: number) => Promise<void> | void
  onUpdated?: (updated: ProductionProject) => void
}

interface PackageOption {
  index: number
  title: string
  thumbnailUrl: string | null
}

function resolveGateStatus(
  checks: ProductionProject['qa_report']['checks'],
  gateKey: string,
): boolean | null {
  if (!checks) return null
  if (Array.isArray(checks)) {
    const match = checks.find((item) => item.key === gateKey || item.name === gateKey)
    if (!match) return null
    if (typeof match.passed === 'boolean') return match.passed
    if (match.status === 'pass' || match.status === 'ok') return true
    if (match.status === 'fail') return false
    return null
  }
  const value = checks[gateKey]
  return typeof value === 'boolean' ? value : null
}

function extractPackageOptions(project: ProductionProject): PackageOption[] {
  const pkg = project.social_package
  const titles = Array.isArray(pkg?.title_options) ? pkg.title_options : []
  const thumbs = Array.isArray(pkg?.thumbnail_options) ? pkg.thumbnail_options : []
  if (titles.length > 0 || thumbs.length > 0) {
    const count = Math.max(titles.length, thumbs.length)
    return Array.from({ length: count }, (_, idx) => ({
      index: idx,
      title: titles[idx] || `Option ${idx + 1}`,
      thumbnailUrl: thumbs[idx] || null,
    }))
  }

  const candidates = Array.isArray(pkg?.candidates) ? pkg.candidates : []
  return candidates.map((c, idx) => ({
    index: idx,
    title: c.title || `Option ${idx + 1}`,
    thumbnailUrl: c.thumbnail_url || c.thumbnail || c.thumbnail_path || null,
  }))
}

interface ExtractedHunterInfo {
  score: HunterScoreBreakdown | null
  sources: HunterRawSignal[]
  targetEngine: string | null
  templateId: string | null
}

function extractHunterInfo(project: ProductionProject): ExtractedHunterInfo {
  const brief = (project.brief_json?.content_brief ?? null) as HunterContentBrief | null
  const rawScore =
    project.qa_report?.hunter_score ??
    project.brief_json?.hunter_score ??
    brief?.score ??
    null
  const score =
    rawScore && typeof rawScore === 'object' && typeof rawScore.total === 'number'
      ? rawScore
      : null

  const rawSources =
    project.qa_report?.hunter_sources ??
    project.brief_json?.hunter_sources ??
    brief?.sources ??
    []
  const sources = Array.isArray(rawSources) ? rawSources : []

  return {
    score,
    sources,
    targetEngine: typeof brief?.target_engine === 'string' ? brief.target_engine : null,
    templateId: typeof brief?.template_id === 'string' ? brief.template_id : null,
  }
}

export function SatisfyingReviewCard({
  project,
  onApprove,
  onReject,
  onSelectPackage,
  onUpdated,
}: SatisfyingReviewCardProps) {
  const [watchedToEnd, setWatchedToEnd] = useState(false)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [packageBusyIdx, setPackageBusyIdx] = useState<number | null>(null)
  const [localSelectedIdx, setLocalSelectedIdx] = useState<number>(
    typeof project.social_package?.selected_option_index === 'number'
      ? project.social_package.selected_option_index
      : 0,
  )

  useEffect(() => {
    setWatchedToEnd(false)
    setReason('')
  }, [project.id])

  useEffect(() => {
    if (typeof project.social_package?.selected_option_index === 'number') {
      setLocalSelectedIdx(project.social_package.selected_option_index)
    }
  }, [project.social_package?.selected_option_index])

  const mediaUrl = project.media_url ?? undefined
  const options = extractPackageOptions(project)
  const hunterInfo = extractHunterInfo(project)
  const hasHunterInfo =
    hunterInfo.score !== null ||
    hunterInfo.sources.length > 0 ||
    hunterInfo.targetEngine !== null
  const canApprove = watchedToEnd && reason.trim().length > 0 && !busy

  const handleSelectOption = async (idx: number) => {
    setPackageBusyIdx(idx)
    setLocalSelectedIdx(idx)
    try {
      if (onSelectPackage) {
        await onSelectPackage(project.id, idx)
      } else {
        const updated = await selectProjectPackage(project.id, idx)
        onUpdated?.(updated)
      }
    } finally {
      setPackageBusyIdx(null)
    }
  }

  const handleApproveClick = async () => {
    if (!canApprove) return
    setBusy(true)
    try {
      await onApprove(project.id, reason.trim())
    } finally {
      setBusy(false)
    }
  }

  const handleRejectClick = async () => {
    if (!onReject || busy) return
    setBusy(true)
    try {
      await onReject(project.id, reason.trim())
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card className="border-edge/80 bg-deep/60 p-4" data-testid={`satisfying-review-card-${project.id}`}>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge/70 pb-3">
        <div className="flex items-center gap-2">
          <IconFilm size={15} className="text-accent" />
          <span className="font-mono text-xs text-ink-mute">#{project.id}</span>
          <h3 className="text-sm font-semibold text-ink">{project.title}</h3>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone={watchedToEnd ? 'emerald' : 'amber'}>
            {watchedToEnd ? 'Watched to end' : 'Watch full video to unlock Approve'}
          </Badge>
          {project.qa_report?.passed !== undefined ? (
            <Badge tone={project.qa_report.passed ? 'emerald' : 'red'}>
              QA {project.qa_report.passed ? 'PASS' : 'FAIL'}
            </Badge>
          ) : null}
        </div>
      </div>

      <div className="mt-3 grid gap-4 lg:grid-cols-12">
        {/* Video Player */}
        <div className="lg:col-span-5">
          {mediaUrl ? (
            <video
              controls
              src={mediaUrl}
              poster={project.thumbnail_url ?? undefined}
              onEnded={() => setWatchedToEnd(true)}
              className="w-full max-h-80 rounded-lg border border-edge bg-black object-contain"
            />
          ) : (
            <div className="flex h-48 items-center justify-center rounded-lg border border-dashed border-edge text-xs text-ink-mute">
              No rendered video available
            </div>
          )}
        </div>

        {/* QA Gates + Packaging + Approval */}
        <div className="flex flex-col justify-between gap-3 lg:col-span-7">
          {/* 6-Gate Physics QA Badges */}
          <div>
            <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-ink-dim">
              <IconShield size={13} className="text-accent" />
              <span>6-Gate Physics QA</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {PHYSICS_QA_GATES.map((gate) => {
                const status = resolveGateStatus(project.qa_report?.checks, gate.key)
                const tone = status === true ? 'emerald' : status === false ? 'red' : 'neutral'
                const suffix = status === true ? 'PASS' : status === false ? 'FAIL' : 'N/A'
                return (
                  <span key={gate.key} data-testid={`qa-gate-${gate.key}`}>
                    <Badge tone={tone}>
                      <span className="font-mono">{gate.key}</span>
                      <span>·</span>
                      <span>{suffix}</span>
                    </Badge>
                  </span>
                )
              })}
            </div>
          </div>

          {/* Trend Source & 5-Axis Hunter Score */}
          {hasHunterInfo ? (
            <div
              className="rounded-lg border border-edge/70 bg-panel/60 p-2.5"
              data-testid="hunter-score-panel"
            >
              <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 text-xs font-medium text-ink-dim">
                  <IconRadar size={13} className="text-accent" />
                  <span>Trend Source &amp; 5-Axis Hunter Score</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {hunterInfo.targetEngine ? (
                    <Badge tone="neutral">
                      <span className="font-mono">
                        {hunterInfo.targetEngine}
                        {hunterInfo.templateId ? ` · ${hunterInfo.templateId}` : ''}
                      </span>
                    </Badge>
                  ) : null}
                  {hunterInfo.score ? (
                    <Badge
                      tone={
                        hunterInfo.score.total >= 75
                          ? 'emerald'
                          : hunterInfo.score.total >= 50
                            ? 'amber'
                            : 'red'
                      }
                    >
                      <span className="font-mono">
                        Total {hunterInfo.score.total.toFixed(1)}/100
                      </span>
                    </Badge>
                  ) : null}
                </div>
              </div>

              {hunterInfo.sources.length > 0 ? (
                <div className="mb-1.5 flex flex-wrap gap-1.5">
                  {hunterInfo.sources.slice(0, 3).map((src, idx) => (
                    <span key={`${src.source}-${idx}`} data-testid="hunter-source-badge">
                      <Badge tone="violet">
                        <span className="font-mono">{src.source}</span>
                        {src.title ? <span>· {src.title}</span> : null}
                      </Badge>
                    </span>
                  ))}
                </div>
              ) : null}

              {hunterInfo.score ? (
                <div className="flex flex-wrap gap-1.5">
                  {HUNTER_SCORE_AXES.map((axis) => {
                    const val = hunterInfo.score?.[axis.key] ?? 0
                    const tone = val >= 75 ? 'emerald' : val >= 50 ? 'amber' : 'red'
                    return (
                      <span key={axis.key} data-testid={`hunter-axis-${axis.key}`}>
                        <Badge tone={tone}>
                          <span>{axis.label}</span>
                          <span>·</span>
                          <span className="font-mono">{Math.round(val)}</span>
                        </Badge>
                      </span>
                    )
                  })}
                </div>
              ) : null}
            </div>
          ) : null}

          {/* 3 Title & Thumbnail Options */}
          {options.length > 0 ? (
            <div>
              <div className="mb-1.5 text-xs font-medium text-ink-dim">
                Title &amp; Thumbnail Options (1-click select)
              </div>
              <div className="grid gap-2 sm:grid-cols-3">
                {options.map((opt) => {
                  const isSelected = localSelectedIdx === opt.index
                  return (
                    <button
                      key={opt.index}
                      type="button"
                      disabled={packageBusyIdx !== null}
                      onClick={() => void handleSelectOption(opt.index)}
                      data-testid={`package-option-${opt.index}`}
                      className={`flex flex-col gap-1.5 rounded-lg border p-2 text-left text-xs transition-colors ${
                        isSelected
                          ? 'border-accent bg-accent/10 text-ink'
                          : 'border-edge bg-panel text-ink-dim hover:border-ink-mute hover:text-ink'
                      }`}
                    >
                      {opt.thumbnailUrl ? (
                        <img
                          src={opt.thumbnailUrl}
                          alt={opt.title}
                          className="h-16 w-full rounded object-cover"
                        />
                      ) : null}
                      <span className="line-clamp-2 font-medium text-ink">{opt.title}</span>
                      <span className="font-mono text-[10px] text-ink-mute">
                        {isSelected ? 'Selected' : `Option ${opt.index + 1}`}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>
          ) : null}

          {/* Watch-to-End Gated Approval */}
          <div className="flex flex-col gap-2 border-t border-edge/60 pt-3 sm:flex-row sm:items-center">
            <TextInput
              aria-label="Approval reason"
              placeholder="Lý do duyệt / từ chối (bắt buộc để Approve)..."
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="flex-1"
            />
            <div className="flex items-center gap-2">
              <Button
                variant="success"
                size="sm"
                disabled={!canApprove}
                onClick={() => void handleApproveClick()}
              >
                <IconCheck size={13} />
                <span>Approve</span>
              </Button>
              {onReject ? (
                <Button
                  variant="danger"
                  size="sm"
                  disabled={busy}
                  onClick={() => void handleRejectClick()}
                >
                  <IconX size={13} />
                  <span>Reject</span>
                </Button>
              ) : null}
            </div>
          </div>
        </div>
      </div>
    </Card>
  )
}
