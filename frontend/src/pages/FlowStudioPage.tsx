import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  IconCheck,
  IconCopy,
  IconExternal,
  IconLayers,
  IconSparkles,
  IconTrash,
} from '../components/Icons'
import { EmptyState, PageShell } from '../components/PageShell'
import { useToast } from '../components/ToastProvider'
import {
  Badge,
  Button,
  Card,
  Field,
  ProgressBar,
  Select,
  SkeletonCard,
  TextInput,
  Toggle,
  type BadgeTone,
} from '../components/ui'
import {
  deleteFlowSeries,
  generateFlowSeries,
  getFlowSeriesList,
  toggleFlowSceneDone,
  type FlowActionType,
  type FlowCreditBudget,
  type FlowFormatMode,
  type FlowScenePrompt,
  type FlowSeriesPack,
  type FlowUsageStep,
} from '../lib/api'

const FLOW_WEB_URL = 'https://labs.google/fx/tools/flow'

async function copyToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // Fallback to textarea copy below
  }
  try {
    const el = document.createElement('textarea')
    el.value = text
    el.style.position = 'fixed'
    el.style.opacity = '0'
    document.body.appendChild(el)
    el.select()
    const ok = document.execCommand('copy')
    document.body.removeChild(el)
    return ok
  } catch {
    return false
  }
}

function actionBadgeMeta(action: FlowActionType): { label: string; tone: BadgeTone } {
  if (action === 'veo_extend_chain') {
    return { label: 'Nối tiếp Extend / Last Frame', tone: 'amber' }
  }
  if (action === 'local_sim_cutaway') {
    return { label: 'Local Sim 0 cr (Cutaway)', tone: 'emerald' }
  }
  return { label: 'Anchor Ref (Image-to-Video)', tone: 'violet' }
}

function formatPackAsMarkdown(pack: FlowSeriesPack): string {
  const lines: string[] = [
    `# ${pack.title} (${pack.market_region} · ${pack.week_label} · EP${String(pack.episode_number).padStart(2, '0')})`,
    '',
    `- Format: ${pack.format_mode} (${pack.aspect_ratio})`,
    `- Credit estimate: ${pack.credit_estimate} cr (${pack.flow_clip_count} Flow clips)`,
    `- Synthetic Media Disclosure: containsSyntheticMedia = ${pack.contains_synthetic_media}`,
    `- Logline: ${pack.logline}`,
    '',
    '## 1. Character Anchor (Dán tạo ảnh gốc trước)',
    `- Name: ${pack.character_anchor.name} (${pack.character_anchor.ref_tag})`,
    `- Immutable Descriptor: ${pack.character_anchor.immutable_descriptor}`,
    `- Image Prompt:\n\`\`\`\n${pack.character_anchor.image_prompt}\n\`\`\``,
    `- Negative Prompt: ${pack.character_anchor.negative_prompt}`,
    '',
    '## 2. Location Anchors (Khóa 2–3 bối cảnh)',
  ]
  for (const loc of pack.location_anchors) {
    lines.push(`### ${loc.name} (${loc.ref_tag})`)
    lines.push(`- Lighting: ${loc.lighting_palette}`)
    lines.push(`- Image Prompt:\n\`\`\`\n${loc.image_prompt}\n\`\`\``)
  }
  lines.push('', '## 3. Scene-by-Scene Prompts')
  for (const sc of pack.scenes) {
    lines.push(`### Cảnh ${String(sc.scene_number).padStart(2, '0')} · ${sc.chapter} — ${sc.title}`)
    lines.push(`- Action: ${sc.flow_action_type} · ${sc.duration_s}s · ${sc.credit_cost} cr`)
    lines.push(`- Required Refs: ${sc.required_refs.join(' + ')}`)
    lines.push(`- Continuity: ${sc.continuity_note}`)
    if (sc.keyframe_prompt) {
      lines.push(`- Keyframe Prompt (0 cr):\n\`\`\`\n${sc.keyframe_prompt}\n\`\`\``)
    }
    lines.push(`- Flow Video Prompt:\n\`\`\`\n${sc.flow_video_prompt}\n\`\`\``)
    lines.push(`- Narration (${pack.language}): ${sc.narration_script}`, '')
  }
  return lines.join('\n')
}

export function FlowStudioPage() {
  const toast = useToast()
  const [packs, setPacks] = useState<FlowSeriesPack[]>([])
  const [budget, setBudget] = useState<FlowCreditBudget | null>(null)
  const [guideFallback, setGuideFallback] = useState<FlowUsageStep[]>([])
  const [selectedId, setSelectedId] = useState<string>('')
  const [filterRegion, setFilterRegion] = useState<'ALL' | 'US' | 'JP'>('ALL')
  const [loading, setLoading] = useState(true)
  const [generating, setGenerating] = useState(false)
  const [showGuide, setShowGuide] = useState(true)
  const [togglingScene, setTogglingScene] = useState<number | null>(null)

  const [genRegion, setGenRegion] = useState<'US' | 'JP'>('US')
  const [genFormat, setGenFormat] = useState<FlowFormatMode>('short_3d')
  const [themeHint, setThemeHint] = useState('')
  const [useAi, setUseAi] = useState(false)

  const loadData = useCallback(
    async (preferId?: string) => {
      try {
        const res = await getFlowSeriesList()
        setPacks(res.items)
        setBudget(res.budget)
        setGuideFallback(res.default_usage_guide)
        setSelectedId((prev) => {
          if (preferId && res.items.some((p) => p.id === preferId)) return preferId
          if (prev && res.items.some((p) => p.id === prev)) return prev
          return res.items[0]?.id ?? ''
        })
      } catch (err) {
        toast.error(err instanceof Error ? err.message : 'Không tải được kịch bản Flow tuần')
      } finally {
        setLoading(false)
      }
    },
    [toast],
  )

  useEffect(() => {
    void loadData()
  }, [loadData])

  const visiblePacks = useMemo(() => {
    if (filterRegion === 'ALL') return packs
    return packs.filter((p) => p.market_region === filterRegion)
  }, [packs, filterRegion])

  const activePack = useMemo(
    () => visiblePacks.find((p) => p.id === selectedId) ?? visiblePacks[0] ?? null,
    [visiblePacks, selectedId],
  )

  const activeProgress = useMemo(() => {
    if (!activePack || activePack.scenes.length === 0) return { done: 0, total: 0, pct: 0 }
    const done = activePack.scenes.filter((s) => s.completed).length
    const total = activePack.scenes.length
    return { done, total, pct: Math.round((done / total) * 100) }
  }, [activePack])

  async function handleCopy(text: string, label: string) {
    const ok = await copyToClipboard(text)
    if (ok) {
      toast.success(`Đã copy ${label} — dán vào Google Flow!`)
    } else {
      toast.error('Trình duyệt chặn clipboard, hãy bôi đen và copy thủ công.')
    }
  }

  async function handleGenerate() {
    setGenerating(true)
    try {
      const created = await generateFlowSeries({
        market_region: genRegion,
        format_mode: genFormat,
        theme_hint: themeHint.trim(),
        use_ai: useAi,
      })
      setThemeHint('')
      setFilterRegion('ALL')
      await loadData(created.id)
      toast.success(
        `Đã tạo Series ${created.market_region} EP${String(created.episode_number).padStart(2, '0')} (${created.credit_estimate} cr)`,
      )
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không thể tạo series mới')
    } finally {
      setGenerating(false)
    }
  }

  async function handleToggleScene(scene: FlowScenePrompt) {
    if (!activePack) return
    setTogglingScene(scene.scene_number)
    try {
      const updated = await toggleFlowSceneDone(activePack.id, scene.scene_number, !scene.completed)
      setPacks((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      const refreshed = await getFlowSeriesList().catch(() => null)
      if (refreshed) setBudget(refreshed.budget)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không cập nhật được tiến độ cảnh')
    } finally {
      setTogglingScene(null)
    }
  }

  async function handleDeletePack(pack: FlowSeriesPack) {
    try {
      await deleteFlowSeries(pack.id)
      toast.info(`Đã xóa series "${pack.title}"`)
      await loadData()
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không xóa được series')
    }
  }

  const guideSteps = activePack?.usage_guide?.length ? activePack.usage_guide : guideFallback

  return (
    <PageShell
      title="Kịch bản Flow Tuần"
      badge={<Badge tone="violet">Thủ công 1 lần/tuần · An toàn tài khoản</Badge>}
      subtitle="Mỗi tuần mở 1 lần → chọn hoặc tạo Series → Copy & Paste Character/Location Anchor rồi dán lần lượt từng cảnh nối tiếp trên Google Flow Web."
      actions={
        <>
          <a
            href={FLOW_WEB_URL}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-edge bg-panel px-3.5 text-sm text-ink transition-colors hover:border-ink-mute hover:bg-raised"
          >
            <IconExternal size={15} />
            <span>Mở Google Flow</span>
          </a>
          {activePack ? (
            <Button
              variant="ghost"
              onClick={() => void handleCopy(formatPackAsMarkdown(activePack), 'toàn bộ Series (.md)')}
            >
              <IconCopy size={15} />
              <span>Copy toàn bộ (.md)</span>
            </Button>
          ) : null}
        </>
      }
    >
      <div className="space-y-6">
        <Card className="space-y-4">
          <div className="grid gap-4 md:grid-cols-12 md:items-end">
            <div className="md:col-span-3">
              <Field label="Kênh mục tiêu">
                <Select
                  value={genRegion}
                  onChange={(e) => setGenRegion(e.target.value as 'US' | 'JP')}
                >
                  <option value="US">US · What-If 3D (EN-US)</option>
                  <option value="JP">JP · Precision Calm 3D (JA)</option>
                </Select>
              </Field>
            </div>
            <div className="md:col-span-3">
              <Field label="Định dạng Series">
                <Select
                  value={genFormat}
                  onChange={(e) => setGenFormat(e.target.value as FlowFormatMode)}
                >
                  <option value="short_3d">Short 3D (9:16 · ~50–60 cr)</option>
                  <option value="hybrid_longform">Hybrid Long-Form 5–8p (16:9 · ~80 cr + Sim 0 cr)</option>
                </Select>
              </Field>
            </div>
            <div className="md:col-span-4">
              <Field label="Gợi ý chủ đề (tuỳ chọn)" hint="Để trống = tự xoay vòng chống lặp">
                <TextInput
                  value={themeHint}
                  onChange={(e) => setThemeHint(e.target.value)}
                  placeholder="VD: Con lắc đồng bộ hoặc giọt nước 0G..."
                />
              </Field>
            </div>
            <div className="md:col-span-2">
              <Button
                variant="primary"
                className="w-full"
                onClick={() => void handleGenerate()}
                disabled={generating}
              >
                <IconSparkles size={15} />
                <span>{generating ? 'Đang tạo...' : 'Tạo Series Tuần'}</span>
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-edge/70 pt-3 text-xs">
            <Toggle
              checked={useAi}
              onChange={setUseAi}
              label="Dùng Gemini AI viết kịch bản mới (tắt = dùng bộ mẫu chuẩn hóa tức thì)"
            />
            {budget ? (
              <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] text-ink-dim">
                <Badge tone="neutral">Dự kiến tuần: {budget.planned_credits_this_week} cr</Badge>
                <Badge tone="emerald">Đã dán xong: {budget.completed_credits_this_week} cr</Badge>
                <Badge tone="amber">Mỗi ngày: {budget.daily_limit} cr</Badge>
                <Badge tone="violet">Kho tháng: {budget.monthly_reserve_limit} cr</Badge>
              </div>
            ) : null}
          </div>
        </Card>

        <Card className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <IconLayers size={16} className="text-accent" />
              <h2 className="text-sm font-medium text-ink">
                Quy trình Copy-Paste Google Flow (6 bước chống lệch mặt & bối cảnh)
              </h2>
            </div>
            <Button variant="quiet" size="sm" onClick={() => setShowGuide((v) => !v)}>
              {showGuide ? 'Thu gọn hướng dẫn' : 'Xem hướng dẫn 6 bước'}
            </Button>
          </div>
          {showGuide ? (
            <div className="grid gap-3 pt-1 md:grid-cols-2 xl:grid-cols-3">
              {guideSteps.map((step) => (
                <div
                  key={step.step_number}
                  className="rounded-lg border border-edge/80 bg-surface p-3.5"
                >
                  <div className="flex items-center gap-2">
                    <Badge tone="amber">Bước {step.step_number}</Badge>
                    <span className="text-xs font-medium text-ink">{step.title}</span>
                  </div>
                  <p className="mt-2 text-xs leading-relaxed text-ink-dim">{step.detail}</p>
                  <p className="mt-1.5 text-[11px] text-accent">Mẹo: {step.tip}</p>
                </div>
              ))}
            </div>
          ) : null}
        </Card>

        {loading ? (
          <div className="grid gap-5 lg:grid-cols-12">
            <div className="lg:col-span-4">
              <SkeletonCard />
            </div>
            <div className="lg:col-span-8">
              <SkeletonCard />
            </div>
          </div>
        ) : visiblePacks.length === 0 || !activePack ? (
          <EmptyState
            lead="Chưa có Series Flow nào trong bộ lọc này"
            detail="Bấm 'Tạo Series Tuần' ở trên để sinh ngay bộ prompt Nhân vật, Bối cảnh và từng Cảnh nối tiếp."
            frameLabel="FLOW STUDIO"
          />
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="space-y-3 lg:col-span-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium tracking-wider text-ink-mute uppercase">
                  Series đã lưu ({visiblePacks.length})
                </span>
                <div className="flex items-center gap-1">
                  {(['ALL', 'US', 'JP'] as const).map((region) => (
                    <Button
                      key={region}
                      size="sm"
                      variant={filterRegion === region ? 'primary' : 'ghost'}
                      onClick={() => setFilterRegion(region)}
                    >
                      {region === 'ALL' ? 'Tất cả' : region}
                    </Button>
                  ))}
                </div>
              </div>

              <div className="space-y-2.5">
                {visiblePacks.map((pack) => {
                  const isSelected = pack.id === activePack.id
                  const doneCount = pack.scenes.filter((s) => s.completed).length
                  return (
                    <div
                      key={pack.id}
                      onClick={() => setSelectedId(pack.id)}
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault()
                          setSelectedId(pack.id)
                        }
                      }}
                      className={`cursor-pointer rounded-xl border p-3.5 transition-colors ${
                        isSelected
                          ? 'border-accent bg-raised'
                          : 'border-edge bg-panel hover:border-ink-mute hover:bg-raised/60'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone={pack.market_region === 'US' ? 'violet' : 'amber'}>
                            {pack.market_region}
                          </Badge>
                          <Badge tone="neutral">{pack.aspect_ratio}</Badge>
                          <Badge tone="neutral">
                            EP{String(pack.episode_number).padStart(2, '0')}
                          </Badge>
                        </div>
                        <button
                          type="button"
                          title="Xóa series này"
                          onClick={(e) => {
                            e.stopPropagation()
                            void handleDeletePack(pack)
                          }}
                          className="rounded p-1 text-ink-mute transition-colors hover:bg-surface hover:text-neg"
                        >
                          <IconTrash size={14} />
                        </button>
                      </div>
                      <div className="mt-2 line-clamp-2 text-sm font-medium text-ink">
                        {pack.title}
                      </div>
                      <div className="mt-2 flex items-center justify-between font-mono text-[11px] text-ink-mute">
                        <span>
                          {doneCount}/{pack.scenes.length} cảnh · {pack.credit_estimate} cr
                        </span>
                        <span>{pack.week_label}</span>
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>

            <div className="space-y-5 lg:col-span-8">
              <Card className="space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={activePack.market_region === 'US' ? 'violet' : 'amber'}>
                        Kênh {activePack.market_region} ({activePack.language})
                      </Badge>
                      <Badge tone="neutral">{activePack.aspect_ratio}</Badge>
                      <Badge tone="emerald">{activePack.credit_estimate} credits</Badge>
                      <Badge tone="amber">containsSyntheticMedia = True</Badge>
                    </div>
                    <h2 className="text-lg font-medium text-ink">{activePack.title}</h2>
                    <p className="text-xs leading-relaxed text-ink-dim">{activePack.logline}</p>
                  </div>
                </div>
                <ProgressBar
                  value={activeProgress.pct}
                  label={`Tiến độ dán Flow (${activeProgress.done}/${activeProgress.total} cảnh)`}
                  tone={activeProgress.pct === 100 ? 'ok' : 'accent'}
                />
              </Card>

              <Card className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-medium text-ink">
                      1. Series Bible — Khóa Nhân vật & Bối cảnh (Dán tạo ảnh gốc 0 cr trước)
                    </h3>
                    <p className="text-xs text-ink-mute">
                      Tạo xong ảnh Nhân vật và Bối cảnh trên Flow rồi ghim lại làm ảnh tham chiếu
                      cho mọi cảnh bên dưới.
                    </p>
                  </div>
                </div>

                <div className="rounded-xl border border-edge bg-surface p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge tone="violet">Character Anchor</Badge>
                      <span className="text-sm font-medium text-ink">
                        {activePack.character_anchor.name}
                      </span>
                      <span className="font-mono text-xs text-ink-mute">
                        {activePack.character_anchor.ref_tag}
                      </span>
                    </div>
                    <Button
                      size="sm"
                      variant="primary"
                      onClick={() =>
                        void handleCopy(
                          activePack.character_anchor.image_prompt,
                          'Prompt tạo ảnh Nhân vật',
                        )
                      }
                    >
                      <IconCopy size={13} />
                      <span>Copy Prompt Nhân vật</span>
                    </Button>
                  </div>
                  <div className="mt-2.5 rounded-lg border border-edge/80 bg-panel p-2.5 font-mono text-xs leading-relaxed text-ink">
                    {activePack.character_anchor.image_prompt}
                  </div>
                  <div className="mt-2 text-[11px] text-ink-dim">
                    <span className="font-medium text-ink">Khóa ngoại hình bất biến: </span>
                    {activePack.character_anchor.immutable_descriptor}
                  </div>
                  <div className="mt-1 text-[11px] text-ink-mute">
                    <span className="font-medium text-ink-dim">Negative: </span>
                    {activePack.character_anchor.negative_prompt}
                  </div>
                </div>

                <div className="grid gap-3 md:grid-cols-2">
                  {activePack.location_anchors.map((loc, idx) => (
                    <div key={loc.id} className="rounded-xl border border-edge bg-surface p-3.5">
                      <div className="flex items-center justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <Badge tone="amber">Bối cảnh #{idx + 1}</Badge>
                            <span className="font-mono text-[11px] text-ink-mute">
                              {loc.ref_tag}
                            </span>
                          </div>
                          <div className="mt-1 truncate text-xs font-medium text-ink">
                            {loc.name}
                          </div>
                        </div>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() =>
                            void handleCopy(loc.image_prompt, `Prompt Bối cảnh #${idx + 1}`)
                          }
                        >
                          <IconCopy size={13} />
                          <span>Copy</span>
                        </Button>
                      </div>
                      <div className="mt-2 rounded-lg border border-edge/80 bg-panel p-2 font-mono text-[11px] leading-relaxed text-ink-dim">
                        {loc.image_prompt}
                      </div>
                      <div className="mt-1.5 text-[11px] text-ink-mute">
                        Ánh sáng: {loc.lighting_palette}
                      </div>
                    </div>
                  ))}
                </div>
              </Card>

              <div className="space-y-3">
                <h3 className="text-sm font-medium text-ink">
                  2. Chuỗi Cảnh & Frame Nối tiếp (Dán lần lượt từ Cảnh 01 → hết)
                </h3>

                {activePack.scenes.map((scene) => {
                  const actionMeta = actionBadgeMeta(scene.flow_action_type)
                  const sceneCode = String(scene.scene_number).padStart(2, '0')
                  const isSim = scene.flow_action_type === 'local_sim_cutaway'
                  return (
                    <Card
                      key={scene.scene_number}
                      className={`space-y-3.5 transition-opacity ${
                        scene.completed ? 'border-pos/40 bg-panel/75' : ''
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge tone={scene.completed ? 'emerald' : 'neutral'}>
                              Cảnh {sceneCode}
                            </Badge>
                            <Badge tone={actionMeta.tone}>{actionMeta.label}</Badge>
                            <Badge tone="neutral">{scene.duration_s}s</Badge>
                            <Badge tone={scene.credit_cost > 0 ? 'amber' : 'emerald'}>
                              {scene.credit_cost} cr
                            </Badge>
                          </div>
                          <div className="text-sm font-medium text-ink">
                            {scene.chapter} — {scene.title}
                          </div>
                        </div>

                        <Button
                          size="sm"
                          variant={scene.completed ? 'success' : 'ghost'}
                          disabled={togglingScene === scene.scene_number}
                          onClick={() => void handleToggleScene(scene)}
                        >
                          <IconCheck size={14} />
                          <span>{scene.completed ? 'Đã dán xong' : 'Đánh dấu xong'}</span>
                        </Button>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                        <span className="font-medium text-ink-dim">Đính kèm trên Flow:</span>
                        {scene.required_refs.map((ref) => (
                          <Badge key={ref} tone="neutral">
                            {ref}
                          </Badge>
                        ))}
                      </div>

                      <div className="rounded-lg border border-accent/25 bg-accent/8 px-3 py-2 text-xs text-ink-dim">
                        <span className="font-medium text-accent">Nối tiếp: </span>
                        {scene.continuity_note}
                      </div>

                      {!isSim && scene.keyframe_prompt ? (
                        <div className="space-y-1.5 rounded-lg border border-edge bg-surface p-3">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-medium text-ink">
                              A. Prompt tạo ảnh tĩnh Keyframe (0 cr · kiểm tra khớp mặt trước)
                            </span>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() =>
                                void handleCopy(
                                  scene.keyframe_prompt,
                                  `Keyframe Cảnh ${sceneCode}`,
                                )
                              }
                            >
                              <IconCopy size={13} />
                              <span>Copy Frame</span>
                            </Button>
                          </div>
                          <pre className="whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-ink-dim">
                            {scene.keyframe_prompt}
                          </pre>
                        </div>
                      ) : null}

                      <div className="space-y-1.5 rounded-lg border border-edge bg-surface p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-xs font-medium text-ink">
                            {isSim
                              ? 'Hướng dẫn dựng cảnh Local Sim ($0)'
                              : 'B. Prompt Video dán vào Google Flow (Veo)'}
                          </span>
                          {!isSim ? (
                            <Button
                              size="sm"
                              variant="ai"
                              onClick={() =>
                                void handleCopy(
                                  scene.flow_video_prompt,
                                  `Prompt Video Cảnh ${sceneCode}`,
                                )
                              }
                            >
                              <IconCopy size={13} />
                              <span>Copy Prompt dán Flow</span>
                            </Button>
                          ) : null}
                        </div>
                        <pre className="whitespace-pre-wrap font-mono text-xs leading-relaxed text-ink">
                          {scene.flow_video_prompt}
                        </pre>
                        <div className="text-[11px] text-ink-mute">
                          Camera: {scene.camera_motion}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge/70 bg-panel px-3 py-2 text-xs">
                        <div className="min-w-0 flex-1">
                          <span className="font-medium text-ink-dim">
                            Lời thoại ({activePack.language}):{' '}
                          </span>
                          <span className="text-ink">{scene.narration_script}</span>
                        </div>
                        <Button
                          size="sm"
                          variant="quiet"
                          onClick={() =>
                            void handleCopy(scene.narration_script, `Lời thoại Cảnh ${sceneCode}`)
                          }
                        >
                          <IconCopy size={13} />
                          <span>Copy thoại</span>
                        </Button>
                      </div>
                    </Card>
                  )
                })}
              </div>
            </div>
          </div>
        )}
      </div>
    </PageShell>
  )
}
