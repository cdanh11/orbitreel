import { useEffect, useRef, useState } from 'react'
import {
  IconCheck,
  IconExternal,
  IconFolder,
  IconRefresh,
  IconShield,
  IconSparkles,
  IconUpload,
  IconX,
} from '../Icons'
import { StatusDot } from '../StatusDot'
import { Badge, Button, Field, Select, TextInput } from '../ui'
import {
  approveProject,
  downloadProjectExportBundle,
  patchProjectScript,
  regenerateProjectThumbnail,
  rejectProject,
  runProject,
  uploadSceneAsset,
  type EditorialAuditItem,
  type ProductionProject,
  type ProjectScene,
} from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { SocialPackageCard } from './SocialPackageCard'
import {
  ACTIVE_STATUSES,
  SCENE_MOTION_OPTIONS,
  SCENE_SFX_OPTIONS,
  STATUS_DOT,
  STATUS_LABELS,
  type InspectorTab,
  type NotifyFn,
} from './studioHelpers'

interface StudioProjectDetailProps {
  selected: ProductionProject | null
  audits: EditorialAuditItem[]
  tab: InspectorTab
  onTabChange: (tab: InspectorTab) => void
  onProjectUpdated: (updated: ProductionProject) => void
  onNotify: NotifyFn
}

export function StudioProjectDetail({
  selected,
  audits,
  tab,
  onTabChange,
  onProjectUpdated,
  onNotify,
}: StudioProjectDetailProps) {
  const [draftTitle, setDraftTitle] = useState('')
  const [draftScenes, setDraftScenes] = useState<ProjectScene[]>([])
  const [savingScript, setSavingScript] = useState(false)
  const [uploadingSceneId, setUploadingSceneId] = useState<number | null>(null)
  const [actionBusy, setActionBusy] = useState(false)
  const [thumbHeadline, setThumbHeadline] = useState('')
  const [thumbBadge, setThumbBadge] = useState('')
  const [thumbBusy, setThumbBusy] = useState(false)
  const [thumbBust, setThumbBust] = useState(0)
  const [exportBusy, setExportBusy] = useState(false)

  const prevSelectedIdRef = useRef<number | null>(null)
  const prevStatusRef = useRef<string | null>(null)

  useEffect(() => {
    if (!selected) {
      prevSelectedIdRef.current = null
      prevStatusRef.current = null
      setDraftTitle('')
      setDraftScenes([])
      setThumbHeadline('')
      setThumbBadge('')
      return
    }
    const idChanged = prevSelectedIdRef.current !== selected.id
    const wasActive = prevStatusRef.current !== null && ACTIVE_STATUSES.has(prevStatusRef.current)
    const nowIdle = !ACTIVE_STATUSES.has(selected.status)

    if (idChanged || (wasActive && nowIdle)) {
      setDraftTitle(selected.title)
      setDraftScenes(selected.scenes ?? [])
      setThumbHeadline(selected.social_package?.youtube?.thumbnail_text || selected.title || '')
      if (idChanged) setThumbBadge('')
    }

    prevSelectedIdRef.current = selected.id
    prevStatusRef.current = selected.status
  }, [selected])

  const syncAfterMutation = (updated: ProductionProject) => {
    setDraftTitle(updated.title)
    setDraftScenes(updated.scenes ?? [])
    setThumbHeadline(updated.social_package?.youtube?.thumbnail_text || updated.title || '')
    onProjectUpdated(updated)
  }

  const handleSceneChange = (sceneId: number, patch: Partial<ProjectScene>) => {
    setDraftScenes((prev) => prev.map((s) => (s.id === sceneId ? { ...s, ...patch } : s)))
  }

  const handleSaveScript = async () => {
    if (!selected) return
    setSavingScript(true)
    try {
      const updated = await patchProjectScript(selected.id, {
        title: draftTitle,
        scenes: draftScenes.map((s) => ({
          id: s.id,
          scene_index: s.scene_index,
          role: s.role,
          narration_text: s.narration_text,
          on_screen_text: s.on_screen_text,
          visual_type: s.visual_type,
          visual_query: s.visual_query,
          visual_prompt: s.visual_prompt,
          motion_effect: s.motion_effect,
          transition_in: s.transition_in,
          sfx_cue: s.sfx_cue,
          duration_s: Number(s.duration_s) || 5,
          overlay_badge: s.overlay_badge,
        })),
      })
      syncAfterMutation(updated)
      onNotify('Đã lưu kịch bản & storyboard', 'success')
    } catch (exc) {
      onNotify(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setSavingScript(false)
    }
  }

  const handleRun = async (resumeAfterScript = false) => {
    if (!selected) return
    setActionBusy(true)
    try {
      const updated = await runProject(selected.id, resumeAfterScript)
      syncAfterMutation(updated)
      onNotify(`Đã đưa dự án #${updated.id} vào hàng đợi xử lý`, 'info')
    } catch (exc) {
      onNotify(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setActionBusy(false)
    }
  }

  const handleUploadSceneAsset = async (sceneId: number, file: File) => {
    if (!selected) return
    setUploadingSceneId(sceneId)
    try {
      const updated = await uploadSceneAsset(selected.id, sceneId, file)
      syncAfterMutation(updated)
      onNotify('Đã tải tư liệu / clip AI cho cảnh', 'success')
    } catch (exc) {
      onNotify(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setUploadingSceneId(null)
    }
  }

  const handleApprove = async () => {
    if (!selected) return
    const reason = window.prompt(
      'Lý do duyệt xuất bản (bắt buộc):',
      'Admin đã kiểm tra nội dung, âm thanh và số liệu',
    )
    if (!reason || !reason.trim()) return
    setActionBusy(true)
    try {
      const updated = await approveProject(selected.id, reason.trim())
      syncAfterMutation(updated)
      onNotify(`Đã duyệt video #${updated.id}`, 'success')
    } catch (exc) {
      onNotify(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setActionBusy(false)
    }
  }

  const handleReject = async () => {
    if (!selected) return
    setActionBusy(true)
    try {
      const updated = await rejectProject(selected.id, 'Từ chối từ giao diện Studio')
      syncAfterMutation(updated)
      onNotify(`Đã từ chối dự án #${updated.id}`, 'info')
    } catch (exc) {
      onNotify(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setActionBusy(false)
    }
  }

  const handleRegenerateThumbnail = async () => {
    if (!selected) return
    setThumbBusy(true)
    try {
      const res = await regenerateProjectThumbnail(selected.id, {
        headline: thumbHeadline.trim() || selected.title,
        badge_text: thumbBadge.trim() || undefined,
      })
      setThumbBust(Date.now())
      onProjectUpdated({
        ...selected,
        thumbnail_url: res.thumbnail_url || selected.thumbnail_url,
      })
      onNotify('Đã tạo lại Thumbnail CTR chất lượng cao', 'success')
    } catch (exc) {
      onNotify(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setThumbBusy(false)
    }
  }

  const handleExportBundle = async () => {
    if (!selected) return
    setExportBusy(true)
    try {
      const filename = await downloadProjectExportBundle(selected.id)
      onNotify(`Đã tải gói xuất bản ${filename}`, 'success')
    } catch (exc) {
      onNotify(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setExportBusy(false)
    }
  }

  if (!selected) {
    return (
      <section className="rounded-xl border border-edge bg-panel p-5 lg:col-span-8">
        <div className="py-20 text-center text-sm text-ink-mute">
          Chọn một dự án ở danh sách bên trái để xem video, chỉnh storyboard hoặc phân tích AI.
        </div>
      </section>
    )
  }

  const projAudit = audits.find((a) => a.project_id === selected.id)
  const safety =
    projAudit?.safety_score ??
    (typeof selected.brief_json?.editorial_safety_score === 'number'
      ? (selected.brief_json.editorial_safety_score as number)
      : null)

  return (
    <section className="rounded-xl border border-edge bg-panel p-5 lg:col-span-8">
      <div className="space-y-5">
        {/* Project Header */}
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-edge pb-4">
          <div>
            <div className="flex flex-wrap items-center gap-2 text-xs text-ink-mute">
              <span className="font-mono">#{selected.id}</span>
              <span>·</span>
              <span>{selected.channel_name}</span>
              <span>·</span>
              <span>{selected.aspect_ratio}</span>
              <span>·</span>
              <span>{formatDateTime(selected.created_at)}</span>
            </div>
            <h3 className="mt-1 text-lg font-medium text-ink">{selected.title}</h3>
            <div className="mt-1 flex flex-wrap items-center gap-2 text-xs">
              <StatusDot status={STATUS_DOT[selected.status] ?? 'warn'} label={false} />
              <span className="text-ink-dim">
                {STATUS_LABELS[selected.status] ?? selected.status} ({selected.progress}%)
              </span>
              {safety !== null ? (
                <Badge tone={safety >= 90 ? 'emerald' : safety >= 70 ? 'amber' : 'red'}>
                  <IconShield size={11} />
                  <span>An toàn {safety}/100</span>
                </Badge>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            {selected.status === 'awaiting_script_approval' ? (
              <Button
                variant="primary"
                size="sm"
                disabled={actionBusy}
                onClick={() => void handleRun(true)}
              >
                Duyệt kịch bản & Render
              </Button>
            ) : (
              <Button
                variant="ghost"
                size="sm"
                disabled={actionBusy || ACTIVE_STATUSES.has(selected.status)}
                onClick={() => void handleRun(false)}
              >
                <IconRefresh size={13} />
                <span>Render lại</span>
              </Button>
            )}
            <Button
              variant="success"
              size="sm"
              disabled={actionBusy || !selected.output_id}
              onClick={() => void handleApprove()}
            >
              <IconCheck size={14} />
              <span>Duyệt video</span>
            </Button>
            <Button
              variant="danger"
              size="sm"
              disabled={actionBusy}
              onClick={() => void handleReject()}
            >
              <IconX size={14} />
              <span>Từ chối</span>
            </Button>
          </div>
        </div>

        {selected.error ? (
          <div className="rounded-lg border border-neg/40 bg-neg/10 px-3 py-2 text-xs text-neg">
            {selected.error}
          </div>
        ) : null}

        {/* Inspector Tabs */}
        <div className="flex flex-wrap gap-2 border-b border-edge pb-2.5">
          {(
            [
              { key: 'preview', label: 'Video & QA & 5 MXH' },
              {
                key: 'storyboard',
                label: `Storyboard & Slot Clip AI (${draftScenes.length})`,
              },
              { key: 'analysis', label: 'Phân tích đối tượng' },
            ] as const
          ).map((t) => (
            <button
              key={t.key}
              type="button"
              onClick={() => onTabChange(t.key)}
              className={`rounded-lg px-3 py-1.5 text-xs transition-colors ${
                tab === t.key
                  ? 'bg-raised font-medium text-accent'
                  : 'text-ink-dim hover:text-ink'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {/* Tab 1: Video & QA & 5 MXH */}
        {tab === 'preview' && (
          <div className="grid gap-6 lg:grid-cols-5">
            <div className="space-y-3 lg:col-span-2">
              {selected.media_url ? (
                <div className="overflow-hidden rounded-xl border border-edge bg-deep">
                  <video
                    controls
                    playsInline
                    src={selected.media_url}
                    poster={
                      selected.thumbnail_url
                        ? `${selected.thumbnail_url}${thumbBust ? `?t=${thumbBust}` : ''}`
                        : undefined
                    }
                    className={`${
                      selected.aspect_ratio === '16:9' ? 'aspect-video' : 'aspect-[9/16]'
                    } max-h-[500px] w-full bg-black`}
                  />
                  <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs text-ink-dim">
                    <a
                      href={selected.media_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-accent hover:underline"
                    >
                      <IconExternal size={13} />
                      <span>Mở / Tải MP4</span>
                    </a>
                    <Button
                      variant="subtle"
                      size="sm"
                      disabled={exportBusy || !selected.output_id}
                      onClick={() => void handleExportBundle()}
                    >
                      <IconFolder size={13} />
                      <span>{exportBusy ? 'Đang nén…' : 'Tải Gói Xuất bản (.ZIP)'}</span>
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex h-72 items-center justify-center rounded-xl border border-dashed border-edge bg-deep p-6 text-center text-sm text-ink-mute">
                  Chưa có video render.
                </div>
              )}

              {/* High-CTR Thumbnail Studio */}
              <div className="space-y-2.5 rounded-xl border border-edge bg-deep p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-ink">High-CTR Thumbnail Studio</span>
                  {selected.thumbnail_url ? (
                    <a
                      href={`${selected.thumbnail_url}${thumbBust ? `?t=${thumbBust}` : ''}`}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-[11px] text-accent hover:underline"
                    >
                      Xem ảnh .JPG
                    </a>
                  ) : null}
                </div>
                {selected.thumbnail_url ? (
                  <img
                    src={`${selected.thumbnail_url}${thumbBust ? `?t=${thumbBust}` : ''}`}
                    alt={`Thumbnail ${selected.title}`}
                    className="max-h-36 w-full rounded-lg border border-edge object-cover"
                  />
                ) : null}
                <Field label="Chữ nổi bật trên Thumbnail">
                  <TextInput
                    value={thumbHeadline}
                    onChange={(e) => setThumbHeadline(e.target.value)}
                    placeholder="Headline CTR ngắn gọn, ấn tượng..."
                  />
                </Field>
                <div className="flex items-end gap-2">
                  <div className="flex-1">
                    <Field label="Nhãn góc (tuỳ chọn)">
                      <TextInput
                        value={thumbBadge}
                        onChange={(e) => setThumbBadge(e.target.value)}
                        placeholder="VD: US TECH / JP HACK"
                      />
                    </Field>
                  </div>
                  <Button
                    variant="primary"
                    size="sm"
                    disabled={thumbBusy || !selected.output_id}
                    onClick={() => void handleRegenerateThumbnail()}
                  >
                    <IconSparkles size={13} />
                    <span>{thumbBusy ? 'Đang tạo…' : 'Tạo lại Thumbnail CTR'}</span>
                  </Button>
                </div>
              </div>
            </div>

            <div className="space-y-4 lg:col-span-3">
              <div className="rounded-xl border border-edge bg-deep p-4">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-ink-dim">Báo cáo QA tự động</span>
                  {selected.qa_report && typeof selected.qa_report.passed === 'boolean' ? (
                    <Badge tone={selected.qa_report.passed ? 'emerald' : 'red'}>
                      {selected.qa_report.passed ? 'ĐẠT CHUẨN' : 'CẦN KIỂM TRA'} ·{' '}
                      {selected.qa_report.score ?? 0}/100
                    </Badge>
                  ) : (
                    <Badge tone="neutral">Chưa chạy QA</Badge>
                  )}
                </div>
                {Array.isArray(selected.qa_report?.checks) &&
                selected.qa_report.checks.length > 0 ? (
                  <ul className="mt-3 space-y-1.5 text-xs">
                    {selected.qa_report.checks.map((chk, idx) => {
                      const ok = chk.passed ?? chk.status === 'ok'
                      return (
                        <li key={idx} className="flex items-center justify-between gap-2">
                          <span className="flex items-center gap-2 text-ink-dim">
                            <StatusDot status={ok ? 'ok' : 'fail'} label={false} />
                            {chk.name || chk.key || `Kiểm tra ${idx + 1}`}
                          </span>
                          <span className="truncate text-ink-mute">{chk.detail}</span>
                        </li>
                      )
                    })}
                  </ul>
                ) : null}
              </div>

              <SocialPackageCard socialPackage={selected.social_package} />
            </div>
          </div>
        )}

        {/* Tab 2: Storyboard & Slot Clip AI */}
        {tab === 'storyboard' && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-end gap-3">
              <div className="min-w-[220px] flex-1">
                <Field label="Tiêu đề dự án">
                  <TextInput
                    value={draftTitle}
                    onChange={(e) => setDraftTitle(e.target.value)}
                  />
                </Field>
              </div>
              <Button
                variant="primary"
                onClick={() => void handleSaveScript()}
                disabled={savingScript}
              >
                {savingScript ? 'Đang lưu…' : 'Lưu kịch bản'}
              </Button>
            </div>

            {draftScenes.length === 0 ? (
              <p className="py-10 text-center text-sm text-ink-mute">
                Chưa có phân cảnh. AI đang sinh kịch bản hoặc bạn có thể bấm Render lại.
              </p>
            ) : (
              <div className="space-y-3">
                {draftScenes.map((scene) => (
                  <div
                    key={scene.id}
                    className="space-y-3 rounded-xl border border-edge bg-deep p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2 text-xs">
                        <Badge tone="amber">Cảnh #{scene.scene_index + 1}</Badge>
                        <span className="font-medium text-ink">{scene.role}</span>
                        <span className="text-ink-mute">({scene.visual_type})</span>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {scene.asset_license ? (
                          <Badge tone="emerald">
                            {scene.asset_source} · {scene.asset_license}
                          </Badge>
                        ) : null}
                        <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-edge bg-panel px-2.5 py-1 text-xs text-ink-dim hover:border-ink-mute hover:text-ink">
                          <IconUpload size={13} />
                          <input
                            type="file"
                            accept="image/*,video/mp4,video/quicktime,video/webm"
                            className="hidden"
                            disabled={uploadingSceneId === scene.id}
                            onChange={(e) => {
                              const file = e.target.files?.[0]
                              if (file) void handleUploadSceneAsset(scene.id, file)
                            }}
                          />
                          <span>
                            {uploadingSceneId === scene.id ? 'Đang tải…' : 'Tải ảnh / Clip AI'}
                          </span>
                        </label>
                      </div>
                    </div>

                    <div className="grid gap-3 sm:grid-cols-2">
                      <Field label="Lời đọc (Narration)">
                        <textarea
                          rows={2}
                          value={scene.narration_text}
                          onChange={(e) =>
                            handleSceneChange(scene.id, { narration_text: e.target.value })
                          }
                          className="w-full rounded-lg border border-edge bg-raised px-3 py-1.5 text-sm text-ink outline-none focus:border-accent"
                        />
                      </Field>
                      <Field label="Chữ trên màn hình (On-screen)">
                        <textarea
                          rows={2}
                          value={scene.on_screen_text}
                          onChange={(e) =>
                            handleSceneChange(scene.id, { on_screen_text: e.target.value })
                          }
                          className="w-full rounded-lg border border-edge bg-raised px-3 py-1.5 text-sm text-ink outline-none focus:border-accent"
                        />
                      </Field>
                    </div>

                    <div className="grid gap-3 sm:grid-cols-4">
                      <Field label="Từ khoá tìm tư liệu">
                        <TextInput
                          value={scene.visual_query}
                          onChange={(e) =>
                            handleSceneChange(scene.id, { visual_query: e.target.value })
                          }
                        />
                      </Field>
                      <Field label="Chuyển động">
                        <Select
                          value={scene.motion_effect}
                          onChange={(e) =>
                            handleSceneChange(scene.id, { motion_effect: e.target.value })
                          }
                        >
                          {SCENE_MOTION_OPTIONS.map((opt) => (
                            <option key={opt} value={opt}>
                              {opt}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      <Field label="Chuyển cảnh / SFX">
                        <Select
                          value={scene.sfx_cue}
                          onChange={(e) =>
                            handleSceneChange(scene.id, { sfx_cue: e.target.value })
                          }
                        >
                          {SCENE_SFX_OPTIONS.map((opt) => (
                            <option key={opt} value={opt}>
                              {opt}
                            </option>
                          ))}
                        </Select>
                      </Field>
                      <Field label="Thời lượng (s)">
                        <TextInput
                          type="number"
                          step="0.5"
                          min={1}
                          max={30}
                          value={scene.duration_s}
                          onChange={(e) =>
                            handleSceneChange(scene.id, {
                              duration_s: Number(e.target.value),
                            })
                          }
                        />
                      </Field>
                    </div>

                    {scene.asset_url ? (
                      <div className="flex items-center gap-3 text-xs text-ink-mute">
                        {scene.asset_url.endsWith('.mp4') ||
                        scene.asset_url.endsWith('.mov') ||
                        scene.asset_url.endsWith('.webm') ? (
                          <video
                            src={scene.asset_url}
                            className="h-14 w-10 rounded border border-edge object-cover"
                            muted
                          />
                        ) : (
                          <img
                            src={scene.asset_url}
                            alt={scene.role}
                            className="h-14 w-10 rounded border border-edge object-cover"
                          />
                        )}
                        <span className="truncate">
                          {scene.asset_attribution || scene.asset_path}
                        </span>
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Tab 3: Phân tích đối tượng */}
        {tab === 'analysis' && (
          <div className="space-y-4">
            {selected.input_asset_urls.length > 0 ? (
              <div>
                <div className="mb-2 text-xs text-ink-mute">Ảnh đầu vào</div>
                <div className="flex flex-wrap gap-2">
                  {selected.input_asset_urls.map((url) => (
                    <img
                      key={url}
                      src={url}
                      alt="Sản phẩm"
                      className="h-20 w-20 rounded-lg border border-edge object-cover"
                    />
                  ))}
                </div>
              </div>
            ) : null}

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="rounded-xl border border-edge bg-deep p-4">
                <div className="text-xs text-ink-mute">Tóm tắt & Khán giả mục tiêu</div>
                <p className="mt-1.5 text-sm text-ink">
                  {selected.audience_analysis?.product_summary ||
                    (selected.content_type === 'healing_random'
                      ? 'Chủ đề thiên nhiên Healing tự động.'
                      : 'Đang chờ phân tích...')}
                </p>
                {selected.audience_analysis?.target_audience ? (
                  <p className="mt-2 text-xs text-ink-dim">
                    Đối tượng: {selected.audience_analysis.target_audience}
                  </p>
                ) : null}
                {selected.audience_analysis?.tone ? (
                  <p className="mt-1 text-xs text-accent">
                    Giọng điệu: {selected.audience_analysis.tone}
                  </p>
                ) : null}
              </div>

              <div className="space-y-2.5 rounded-xl border border-edge bg-deep p-4 text-xs">
                <div>
                  <span className="text-ink-mute">Pain points: </span>
                  <span className="text-ink-dim">
                    {(selected.audience_analysis?.pain_points ?? []).join(' · ') || '—'}
                  </span>
                </div>
                <div>
                  <span className="text-ink-mute">Điểm bán hàng: </span>
                  <span className="text-ink-dim">
                    {(selected.audience_analysis?.selling_points ?? []).join(' · ') || '—'}
                  </span>
                </div>
                <div>
                  <span className="text-ink-mute">Góc Hook: </span>
                  <span className="text-ink-dim">
                    {(selected.audience_analysis?.hook_angles ?? []).join(' · ') || '—'}
                  </span>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  )
}
