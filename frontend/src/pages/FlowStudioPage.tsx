import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  IconBolt,
  IconCalendar,
  IconCheck,
  IconCopy,
  IconExternal,
  IconLayers,
  IconSearch,
  IconShield,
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
  discoverFlowTopics,
  evaluateCustomFlowTopic,
  generateFlowSeries,
  getFlowSeriesList,
  runDailyFlowPrepNow,
  toggleFlowSceneDone,
  updateFlowAutoprepConfig,
  type FlowActionType,
  type FlowArchetypeInfo,
  type FlowChannelRotation,
  type FlowCreditBudget,
  type FlowDailyAutoprepConfig,
  type FlowFormatMode,
  type FlowScenePrompt,
  type FlowScheduleSlot,
  type FlowSeriesPack,
  type FlowTopicCandidate,
  type FlowTopicResearchReport,
  type FlowUsageStep,
  type FlowVerdict,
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

function slotBadgeMeta(slot: FlowScheduleSlot): { label: string; tone: BadgeTone } | null {
  if (slot === 'daily_50cr') return { label: 'Hằng ngày 50 cr', tone: 'amber' }
  if (slot === 'weekend_longform') return { label: 'Video Dài cuối tuần', tone: 'violet' }
  return null
}

function verdictBadgeMeta(verdict: FlowVerdict): { label: string; tone: BadgeTone } {
  if (verdict === 'STRONG_GO') return { label: 'STRONG GO · Đáng làm', tone: 'emerald' }
  if (verdict === 'REVISE') return { label: 'REVISE · Cần chỉnh nhẹ', tone: 'amber' }
  return { label: 'REJECT · Đã loại', tone: 'red' }
}

function formatPackAsMarkdown(pack: FlowSeriesPack): string {
  const lines: string[] = [
    `# ${pack.title} (${pack.market_region} · ${pack.week_label} · EP${String(pack.episode_number).padStart(2, '0')})`,
    '',
    `- Slot: ${pack.schedule_slot} | Archetype: ${pack.archetype} | Score: ${pack.topic_score}/100 (${pack.verdict || 'N/A'})`,
    `- Evaluator: ${pack.evaluator_unit || 'OrbitReel'}`,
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
  const [autoprep, setAutoprep] = useState<FlowDailyAutoprepConfig | null>(null)
  const [archetypes, setArchetypes] = useState<FlowArchetypeInfo[]>([])
  const [guideFallback, setGuideFallback] = useState<FlowUsageStep[]>([])
  const [selectedId, setSelectedId] = useState<string>('')
  const [filterRegion, setFilterRegion] = useState<'ALL' | 'US' | 'JP'>('ALL')
  const [loading, setLoading] = useState(true)
  const [showGuide, setShowGuide] = useState(false)
  const [togglingScene, setTogglingScene] = useState<number | null>(null)

  // Daily 50-cr auto-prep controls
  const [savingAutoprep, setSavingAutoprep] = useState(false)
  const [runningDaily, setRunningDaily] = useState(false)
  const [creatingWeekend, setCreatingWeekend] = useState(false)

  // Live Research + Independent Critic controls
  const [topicRegion, setTopicRegion] = useState<'US' | 'JP'>('US')
  const [topicArchetype, setTopicArchetype] = useState<string>('')
  const [topicFormat, setTopicFormat] = useState<FlowFormatMode>('short_3d')
  const [topicKeyword, setTopicKeyword] = useState('')
  const [discovering, setDiscovering] = useState(false)
  const [researchReport, setResearchReport] = useState<FlowTopicResearchReport | null>(null)
  const [showRawSignals, setShowRawSignals] = useState(false)
  const [showRejected, setShowRejected] = useState(false)
  const [generatingTopicId, setGeneratingTopicId] = useState<string | null>(null)

  // Custom idea Critic check
  const [customTitle, setCustomTitle] = useState('')
  const [customNotes, setCustomNotes] = useState('')
  const [evaluatingCustom, setEvaluatingCustom] = useState(false)
  const [customResult, setCustomResult] = useState<FlowTopicCandidate | null>(null)

  const loadData = useCallback(
    async (preferId?: string) => {
      try {
        const res = await getFlowSeriesList()
        setPacks(res.items)
        setBudget(res.budget)
        setAutoprep(res.autoprep)
        setArchetypes(res.archetypes)
        setGuideFallback(res.default_usage_guide)
        setSelectedId((prev) => {
          if (preferId && res.items.some((p) => p.id === preferId)) return preferId
          if (prev && res.items.some((p) => p.id === prev)) return prev
          return res.items[0]?.id ?? ''
        })
      } catch (err) {
        toast.error(err instanceof Error ? err.message : 'Không tải được kịch bản Flow')
      } finally {
        setLoading(false)
      }
    },
    [toast],
  )

  useEffect(() => {
    void loadData()
  }, [loadData])

  const runLiveResearch = useCallback(async () => {
    setDiscovering(true)
    try {
      const report = await discoverFlowTopics({
        market_region: topicRegion,
        archetype: topicArchetype || undefined,
        format_mode: topicFormat,
        keyword: topicKeyword.trim(),
        limit: 6,
      })
      setResearchReport(report)
      if (report.status === 'ok') {
        toast.success(
          `Đã research ${report.raw_signals.length} tín hiệu & thẩm định ${report.approved_candidates.length} chủ đề đạt chuẩn`,
        )
      } else {
        toast.info(report.status_message)
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không chạy được Research & Thẩm định')
    } finally {
      setDiscovering(false)
    }
  }, [topicRegion, topicArchetype, topicFormat, topicKeyword, toast])

  async function handleEvaluateCustom() {
    if (!customTitle.trim()) return
    setEvaluatingCustom(true)
    try {
      const evaluated = await evaluateCustomFlowTopic({
        title: customTitle.trim(),
        market_region: topicRegion,
        format_mode: topicFormat,
        notes: customNotes.trim(),
      })
      setCustomResult(evaluated)
      toast.info(`Đơn vị Thẩm định chấm: ${evaluated.verdict} (${evaluated.overall_score}/100)`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không thẩm định được ý tưởng này')
    } finally {
      setEvaluatingCustom(false)
    }
  }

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

  async function handleSaveAutoprep() {
    if (!autoprep) return
    setSavingAutoprep(true)
    try {
      const updated = await updateFlowAutoprepConfig({
        daily_autoprep_enabled: autoprep.daily_autoprep_enabled,
        daily_prep_hour: autoprep.daily_prep_hour,
        daily_prep_minute: autoprep.daily_prep_minute,
        channel_rotation: autoprep.channel_rotation,
        preferred_archetype: autoprep.preferred_archetype,
        use_ai_discovery: autoprep.use_ai_discovery,
      })
      setAutoprep(updated)
      toast.success('Đã lưu lịch tự động chuẩn bị gói 50 credit mỗi ngày!')
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không lưu được cấu hình tự động')
    } finally {
      setSavingAutoprep(false)
    }
  }

  async function handleRunDailyNow(force = false) {
    setRunningDaily(true)
    try {
      const res = await runDailyFlowPrepNow(force)
      if (res.pack) {
        setFilterRegion('ALL')
        await loadData(res.pack.id)
      }
      if (res.created && res.pack) {
        toast.success(
          `Đã chuẩn bị gói 50 cr hôm nay (${res.pack.market_region}): ${res.pack.title}`,
        )
      } else if (res.reason === 'research_unavailable') {
        toast.error(res.detail || 'Chưa chạy được Research & Thẩm định AI độc lập')
      } else {
        toast.info('Hôm nay đã có gói 50 credit sẵn sàng — bấm Đổi chủ đề nếu muốn tạo thêm.')
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không tạo được gói 50 cr hôm nay')
    } finally {
      setRunningDaily(false)
    }
  }

  async function handleCreateWeekendLongform() {
    setCreatingWeekend(true)
    try {
      const created = await generateFlowSeries({
        market_region: topicRegion,
        format_mode: 'hybrid_longform',
        schedule_slot: 'weekend_longform',
        archetype: topicArchetype || undefined,
        theme_hint: topicKeyword.trim(),
      })
      setFilterRegion('ALL')
      await loadData(created.id)
      toast.success(
        `Đã lên tập Video Dài cuối tuần (${created.market_region} · ${created.credit_estimate} cr + Local Sim 0 cr)`,
      )
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không tạo được tập Video Dài')
    } finally {
      setCreatingWeekend(false)
    }
  }

  async function handleBuildFromTopic(candidate: FlowTopicCandidate) {
    setGeneratingTopicId(candidate.topic_id)
    try {
      const slot: FlowScheduleSlot =
        topicFormat === 'hybrid_longform' ? 'weekend_longform' : 'adhoc'
      const created = await generateFlowSeries({
        market_region: candidate.market_region,
        format_mode: topicFormat,
        schedule_slot: slot,
        topic_candidate: candidate,
      })
      setFilterRegion('ALL')
      await loadData(created.id)
      toast.success(`Đã dựng kịch bản Flow đầy đủ cho "${candidate.title}"`)
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Không dựng được kịch bản từ chủ đề này')
    } finally {
      setGeneratingTopicId(null)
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
  const monthlyPct = budget
    ? Math.min(100, Math.round((budget.month_longform_planned_credits / budget.monthly_reserve_limit) * 100))
    : 0

  return (
    <PageShell
      title="Kịch bản Flow · Hằng ngày & Cuối tuần"
      badge={<Badge tone="violet">Live Research · Đơn vị Thẩm định AI Độc lập</Badge>}
      subtitle="Quản lý tách bạch gói 50 credit/ngày và kho 1,000 credit/tháng. Chủ đề được quét từ YouTube Outlier, Google Trends, Reddit và qua Đơn vị AI Critic thẩm định khách quan."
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
        {/* Dual Credit Bucket Cockpit */}
        <div className="grid gap-5 lg:grid-cols-12">
          <Card className="space-y-4 lg:col-span-7">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <IconBolt size={16} className="text-accent" />
                <h2 className="text-sm font-medium text-ink">
                  1. Gói 50 Credit Mỗi Ngày (Reset 24h · Tự động Research & Chuẩn bị sáng)
                </h2>
              </div>
              {budget?.today_daily_pack_id ? (
                <Badge tone={budget.today_daily_done ? 'emerald' : 'amber'}>
                  {budget.today_daily_done
                    ? `Hôm nay đã xong (${budget.today_daily_region} · 50/50 cr)`
                    : `Sẵn sàng dán hôm nay (${budget.today_daily_region} · ${budget.today_daily_completed_credits}/${budget.today_daily_planned_credits} cr)`}
                </Badge>
              ) : (
                <Badge tone="neutral">Hôm nay chưa tạo gói 50 cr</Badge>
              )}
            </div>

            {autoprep ? (
              <div className="grid gap-3 sm:grid-cols-12 sm:items-end">
                <div className="sm:col-span-4">
                  <Field label="Xoay vòng kênh mỗi ngày">
                    <Select
                      value={autoprep.channel_rotation}
                      onChange={(e) =>
                        setAutoprep({
                          ...autoprep,
                          channel_rotation: e.target.value as FlowChannelRotation,
                        })
                      }
                    >
                      <option value="alternate">Luân phiên US ↔ JP</option>
                      <option value="US">Chỉ kênh US</option>
                      <option value="JP">Chỉ kênh JP</option>
                    </Select>
                  </Field>
                </div>
                <div className="sm:col-span-3">
                  <Field label="Giờ tự chuẩn bị (VN)">
                    <Select
                      value={String(autoprep.daily_prep_hour)}
                      onChange={(e) =>
                        setAutoprep({ ...autoprep, daily_prep_hour: Number(e.target.value) })
                      }
                    >
                      {[6, 7, 8, 9, 10, 12, 18, 20].map((h) => (
                        <option key={h} value={h}>
                          {String(h).padStart(2, '0')}:{String(autoprep.daily_prep_minute).padStart(2, '0')}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
                <div className="sm:col-span-5">
                  <Field label="Thể loại ưu tiên">
                    <Select
                      value={autoprep.preferred_archetype}
                      onChange={(e) =>
                        setAutoprep({ ...autoprep, preferred_archetype: e.target.value })
                      }
                    >
                      <option value="">Tự xoay tất cả 6 thể loại</option>
                      {archetypes.map((a) => (
                        <option key={a.id} value={a.id}>
                          {a.label}
                        </option>
                      ))}
                    </Select>
                  </Field>
                </div>
              </div>
            ) : null}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-edge/70 pt-3">
              {autoprep ? (
                <Toggle
                  checked={autoprep.daily_autoprep_enabled}
                  onChange={(v) => setAutoprep({ ...autoprep, daily_autoprep_enabled: v })}
                  label="Tự động research & chuẩn bị sẵn 1 gói 50 cr mỗi sáng"
                />
              ) : (
                <span />
              )}
              <div className="flex flex-wrap items-center gap-2">
                {budget?.today_daily_pack_id ? (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => setSelectedId(budget.today_daily_pack_id!)}
                  >
                    Mở gói hôm nay
                  </Button>
                ) : null}
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => void handleSaveAutoprep()}
                  disabled={savingAutoprep || !autoprep}
                >
                  {savingAutoprep ? 'Đang lưu...' : 'Lưu lịch'}
                </Button>
                <Button
                  size="sm"
                  variant="primary"
                  onClick={() => void handleRunDailyNow(Boolean(budget?.today_daily_pack_id))}
                  disabled={runningDaily}
                >
                  <IconSparkles size={14} />
                  <span>
                    {runningDaily
                      ? 'Đang research...'
                      : budget?.today_daily_pack_id
                        ? 'Đổi chủ đề 50 cr mới'
                        : 'Chuẩn bị gói 50 cr hôm nay'}
                  </span>
                </Button>
              </div>
            </div>
          </Card>

          <Card className="flex flex-col justify-between space-y-4 lg:col-span-5">
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <IconCalendar size={16} className="text-ai" />
                  <h2 className="text-sm font-medium text-ink">
                    2. Kho 1,000 Credit Tháng (Video Dài Cuối Tuần)
                  </h2>
                </div>
                <Badge tone="violet">{budget?.month_label ?? 'Tháng này'}</Badge>
              </div>
              <ProgressBar
                value={monthlyPct}
                label={`Đã lên kế hoạch ${budget?.month_longform_planned_credits ?? 0} / ${budget?.monthly_reserve_limit ?? 1000} cr (${budget?.month_longform_packs_count ?? 0} tập Long-Form)`}
                tone="accent"
              />
              <div className="flex flex-wrap gap-2 font-mono text-[11px] text-ink-dim">
                <Badge tone="emerald">
                  Đã dán xong: {budget?.month_longform_completed_credits ?? 0} cr
                </Badge>
                <Badge tone="neutral">16:9 · 8 cảnh Flow (80 cr) + Local Sim 0 cr</Badge>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-edge/70 pt-3">
              <span className="text-xs text-ink-dim">Dành cho cuối tuần kéo 8,000 giờ xem</span>
              <Button
                size="sm"
                variant="ai"
                onClick={() => void handleCreateWeekendLongform()}
                disabled={creatingWeekend}
              >
                <IconLayers size={14} />
                <span>
                  {creatingWeekend
                    ? 'Đang tạo...'
                    : `Lên tập Video Dài (${topicRegion} · ~80 cr)`}
                </span>
              </Button>
            </div>
          </Card>
        </div>

        {/* Live Multi-Source Research & Independent AI Critic Unit */}
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <IconShield size={16} className="text-accent" />
              <h2 className="text-sm font-medium text-ink">
                Bộ não Live Research & Đơn vị Thẩm định Tiềm năng Độc lập (AI Critic Judge)
              </h2>
            </div>
            <Badge tone="violet">
              {researchReport?.evaluator_unit ?? 'Creator Research ≠ Critic Judge (Tách 2 AI)'}
            </Badge>
          </div>

          <div className="grid gap-3 md:grid-cols-12 md:items-end">
            <div className="md:col-span-2">
              <Field label="Thị trường">
                <Select
                  value={topicRegion}
                  onChange={(e) => setTopicRegion(e.target.value as 'US' | 'JP')}
                >
                  <option value="US">US (EN-US)</option>
                  <option value="JP">JP (JA)</option>
                </Select>
              </Field>
            </div>
            <div className="md:col-span-3">
              <Field label="Lăng kính thể loại">
                <Select
                  value={topicArchetype}
                  onChange={(e) => setTopicArchetype(e.target.value)}
                >
                  <option value="">Mở rộng theo tín hiệu mạnh nhất</option>
                  {archetypes.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.label}
                    </option>
                  ))}
                </Select>
              </Field>
            </div>
            <div className="md:col-span-2">
              <Field label="Định dạng">
                <Select
                  value={topicFormat}
                  onChange={(e) => setTopicFormat(e.target.value as FlowFormatMode)}
                >
                  <option value="short_3d">Short 50 cr (9:16)</option>
                  <option value="hybrid_longform">Video Dài 80 cr (16:9)</option>
                </Select>
              </Field>
            </div>
            <div className="md:col-span-3">
              <Field label="Từ khóa research (tuỳ chọn)">
                <TextInput
                  value={topicKeyword}
                  onChange={(e) => setTopicKeyword(e.target.value)}
                  placeholder="VD: ferrofluid, optical, 宇宙, clock..."
                />
              </Field>
            </div>
            <div className="md:col-span-2">
              <Button
                variant="primary"
                className="w-full"
                onClick={() => void runLiveResearch()}
                disabled={discovering}
              >
                <IconSearch size={14} />
                <span>{discovering ? 'Đang quét & chấm...' : 'Chạy Research AI'}</span>
              </Button>
            </div>
          </div>

          {/* Custom idea evaluator bar */}
          <div className="grid gap-2 rounded-xl border border-edge/80 bg-surface p-3 md:grid-cols-12 md:items-end">
            <div className="md:col-span-5">
              <Field label="Hoặc tự nhập ý tưởng của bạn để Đơn vị Critic thẩm định">
                <TextInput
                  value={customTitle}
                  onChange={(e) => setCustomTitle(e.target.value)}
                  placeholder="VD: What happens if a magnet falls through a copper pipe in 0G?"
                />
              </Field>
            </div>
            <div className="md:col-span-5">
              <Field label="Ghi chú hook / bối cảnh (tuỳ chọn)">
                <TextInput
                  value={customNotes}
                  onChange={(e) => setCustomNotes(e.target.value)}
                  placeholder="Mô tả ngắn điều gì xảy ra trong 2 giây đầu..."
                />
              </Field>
            </div>
            <div className="md:col-span-2">
              <Button
                variant="ghost"
                className="w-full"
                onClick={() => void handleEvaluateCustom()}
                disabled={evaluatingCustom || !customTitle.trim()}
              >
                <IconShield size={14} />
                <span>{evaluatingCustom ? 'Đang chấm...' : 'Thẩm định ý tưởng'}</span>
              </Button>
            </div>
          </div>

          {customResult ? (
            <div className="rounded-xl border border-accent/40 bg-surface p-4 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={verdictBadgeMeta(customResult.verdict).tone}>
                    {verdictBadgeMeta(customResult.verdict).label}
                  </Badge>
                  <Badge tone="neutral">Tổng điểm: {customResult.overall_score}/100</Badge>
                  <span className="text-sm font-medium text-ink">{customResult.title}</span>
                </div>
                {customResult.verdict !== 'REJECT' ? (
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() => void handleBuildFromTopic(customResult)}
                  >
                    <IconSparkles size={13} />
                    <span>Lên kịch bản Flow</span>
                  </Button>
                ) : null}
              </div>
              <p className="text-xs text-ink-dim">{customResult.verdict_rationale}</p>
              {customResult.improvement_tip ? (
                <p className="text-xs text-accent">Gợi ý cải thiện: {customResult.improvement_tip}</p>
              ) : null}
            </div>
          ) : null}

          {researchReport ? (
            <div className="space-y-4 border-t border-edge/70 pt-3">
              {/* Source health strip */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span className="font-medium text-ink-dim">Nguồn dữ liệu thật:</span>
                  {Object.entries(researchReport.source_status).map(([src, st]) => (
                    <Badge key={src} tone={st.startsWith('OK') ? 'emerald' : 'neutral'}>
                      {src}: {st}
                    </Badge>
                  ))}
                </div>
                {researchReport.raw_signals.length > 0 ? (
                  <Button
                    size="sm"
                    variant="quiet"
                    onClick={() => setShowRawSignals((v) => !v)}
                  >
                    {showRawSignals
                      ? 'Ẩn tín hiệu thô'
                      : `Xem ${researchReport.raw_signals.length} tín hiệu Research thô`}
                  </Button>
                ) : null}
              </div>

              {showRawSignals && researchReport.raw_signals.length > 0 ? (
                <div className="grid gap-2 rounded-xl border border-edge bg-surface p-3 md:grid-cols-2">
                  {researchReport.raw_signals.map((sig) => (
                    <div
                      key={sig.signal_id}
                      className="flex items-start justify-between gap-2 rounded-lg border border-edge/70 bg-panel p-2.5 text-xs"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-1.5">
                          <Badge tone="neutral">{sig.source}</Badge>
                          {sig.outlier_ratio > 0 ? (
                            <Badge tone="amber">{sig.outlier_ratio}x outlier</Badge>
                          ) : null}
                          {sig.views > 0 ? (
                            <span className="font-mono text-[10px] text-ink-mute">
                              {sig.views.toLocaleString()} views/ups
                            </span>
                          ) : null}
                        </div>
                        <div className="mt-1 line-clamp-2 font-medium text-ink">{sig.title}</div>
                      </div>
                      {sig.url ? (
                        <a
                          href={sig.url}
                          target="_blank"
                          rel="noreferrer"
                          className="shrink-0 text-accent hover:underline"
                        >
                          <IconExternal size={13} />
                        </a>
                      ) : null}
                    </div>
                  ))}
                </div>
              ) : null}

              {researchReport.status === 'unavailable' ? (
                <div className="rounded-xl border border-neg/40 bg-neg/10 p-4 text-xs text-ink">
                  <div className="font-medium text-neg">
                    Đơn vị Thẩm định AI độc lập chưa khả dụng
                  </div>
                  <p className="mt-1 text-ink-dim">{researchReport.status_message}</p>
                </div>
              ) : null}

              {researchReport.approved_candidates.length > 0 ? (
                <div className="grid gap-3 md:grid-cols-2">
                  {researchReport.approved_candidates.map((cand) => {
                    const vMeta = verdictBadgeMeta(cand.verdict)
                    return (
                      <div
                        key={cand.topic_id}
                        className="flex flex-col justify-between rounded-xl border border-edge bg-surface p-4"
                      >
                        <div className="space-y-2">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <Badge tone={vMeta.tone}>{vMeta.label}</Badge>
                              <Badge tone="neutral">{cand.archetype_label}</Badge>
                            </div>
                            <Badge tone="emerald">Critic {cand.overall_score}/100</Badge>
                          </div>

                          <div className="text-sm font-medium text-ink">{cand.title}</div>
                          <p className="text-xs text-ink-dim">
                            <span className="font-medium text-ink">Hook: </span>
                            {cand.hook_question}
                          </p>

                          <div className="flex flex-wrap gap-1.5 font-mono text-[10px] text-ink-mute">
                            <span>Hook2s {cand.hook_2s_score}</span>
                            <span>· Retention {cand.retention_replay_score}</span>
                            <span>· Veo3D {cand.veo_feasibility_score}</span>
                            <span>· Series {cand.series_potential_score}</span>
                            <span>· Fit {cand.audience_fit_score}</span>
                          </div>

                          {cand.strengths.length > 0 ? (
                            <p className="text-xs text-pos">
                              Điểm mạnh: {cand.strengths.join('; ')}
                            </p>
                          ) : null}
                          {cand.weaknesses.length > 0 || cand.veo_risks.length > 0 ? (
                            <p className="text-xs text-amber-300">
                              Rủi ro / Điểm trừ:{' '}
                              {[...cand.weaknesses, ...cand.veo_risks].join('; ')}
                            </p>
                          ) : null}
                          {cand.improvement_tip ? (
                            <p className="text-[11px] text-accent">
                              Gợi ý Critic: {cand.improvement_tip}
                            </p>
                          ) : null}
                          {cand.evidence_alignment ? (
                            <p className="text-[11px] text-ink-mute">
                              Bằng chứng Research: {cand.evidence_alignment}
                            </p>
                          ) : null}
                        </div>

                        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-edge/70 pt-2.5">
                          <span className="text-[11px] text-ink-mute">
                            Tập sau: {cand.sequel_hook}
                          </span>
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={generatingTopicId === cand.topic_id}
                            onClick={() => void handleBuildFromTopic(cand)}
                          >
                            <IconSparkles size={13} />
                            <span>
                              {generatingTopicId === cand.topic_id
                                ? 'Đang dựng...'
                                : 'Chọn → Lên kịch bản Flow'}
                            </span>
                          </Button>
                        </div>
                      </div>
                    )
                  })}
                </div>
              ) : null}

              {researchReport.rejected_candidates.length > 0 ? (
                <div className="space-y-2">
                  <Button
                    size="sm"
                    variant="quiet"
                    onClick={() => setShowRejected((v) => !v)}
                  >
                    {showRejected
                      ? 'Ẩn danh sách bị loại'
                      : `Xem ${researchReport.rejected_candidates.length} chủ đề bị Đơn vị Critic loại (REJECT)`}
                  </Button>
                  {showRejected ? (
                    <div className="grid gap-2 md:grid-cols-2">
                      {researchReport.rejected_candidates.map((rej) => (
                        <div
                          key={rej.topic_id}
                          className="rounded-xl border border-neg/30 bg-neg/5 p-3 text-xs space-y-1"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <Badge tone="red">REJECT · {rej.overall_score}/100</Badge>
                            <span className="text-ink-mute">{rej.archetype_label}</span>
                          </div>
                          <div className="font-medium text-ink">{rej.title}</div>
                          <p className="text-ink-dim">{rej.verdict_rationale}</p>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-edge bg-surface px-4 py-3 text-xs text-ink-dim">
              Bấm <span className="font-medium text-ink">Chạy Research AI</span> để quét dữ liệu thật
              từ YouTube Outlier, Google Trends, Reddit và để Đơn vị AI Critic độc lập thẩm định
              từng ý tưởng trước khi tốn credit Flow.
            </div>
          )}
        </Card>

        {/* Collapsible 6-step Guide */}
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

        {/* Saved Series List + Active Prompt Workbench */}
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
            lead="Chưa có kịch bản Flow nào trong bộ lọc này"
            detail="Chạy Research AI hoặc bấm 'Chuẩn bị gói 50 cr hôm nay' ở trên để tạo kịch bản đầu tiên."
            frameLabel="FLOW STUDIO"
          />
        ) : (
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="space-y-3 lg:col-span-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium tracking-wider text-ink-mute uppercase">
                  Kịch bản đã tạo ({visiblePacks.length})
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
                  const slotMeta = slotBadgeMeta(pack.schedule_slot)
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
                          {slotMeta ? <Badge tone={slotMeta.tone}>{slotMeta.label}</Badge> : null}
                        </div>
                        <button
                          type="button"
                          title="Xóa kịch bản này"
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
                        <span>{pack.target_date || pack.week_label}</span>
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
                      <Badge tone="neutral">Điểm {activePack.topic_score}/100</Badge>
                      {activePack.verdict ? (
                        <Badge tone={activePack.verdict === 'STRONG_GO' ? 'emerald' : 'amber'}>
                          {activePack.verdict}
                        </Badge>
                      ) : null}
                      <Badge tone="amber">containsSyntheticMedia = True</Badge>
                    </div>
                    <h2 className="text-lg font-medium text-ink">{activePack.title}</h2>
                    <p className="text-xs leading-relaxed text-ink-dim">{activePack.logline}</p>
                    {activePack.evaluator_unit ? (
                      <p className="text-[11px] text-ink-mute">
                        Thẩm định bởi: {activePack.evaluator_unit}
                      </p>
                    ) : null}
                    {activePack.sequel_hook ? (
                      <p className="text-xs text-accent">
                        Tiềm năng tập tiếp theo: {activePack.sequel_hook}
                      </p>
                    ) : null}
                  </div>
                </div>
                <ProgressBar
                  value={activeProgress.pct}
                  label={`Tiến độ dán Flow (${activeProgress.done}/${activeProgress.total} cảnh)`}
                  tone={activeProgress.pct === 100 ? 'ok' : 'accent'}
                />
              </Card>

              <Card className="space-y-4">
                <div>
                  <h3 className="text-sm font-medium text-ink">
                    1. Series Bible — Khóa Nhân vật & Bối cảnh (Dán tạo ảnh gốc 0 cr trước)
                  </h3>
                  <p className="text-xs text-ink-mute">
                    Tạo xong ảnh Nhân vật và Bối cảnh trên Flow rồi ghim lại làm ảnh tham chiếu
                    cho mọi cảnh bên dưới.
                  </p>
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
