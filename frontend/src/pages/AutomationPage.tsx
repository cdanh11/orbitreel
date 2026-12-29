import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  IconBolt,
  IconExternal,
  IconPlay,
  IconQueue,
  IconRefresh,
  IconTrash,
  IconUpload,
} from '../components/Icons'
import { PageShell } from '../components/PageShell'
import { useToast } from '../components/ToastProvider'
import {
  Badge,
  Button,
  Card,
  Field,
  Select,
  SkeletonCard,
  TextInput,
  Toggle,
  type BadgeTone,
} from '../components/ui'
import {
  addProductQueueItem,
  createAutomationRule,
  deleteAutomationRule,
  deleteProductQueueItem,
  getAutopilot12hStatus,
  getYoutubeLiveTracker,
  listAutomationRules,
  listChannels,
  listProductQueue,
  runAutomationRuleNow,
  toggleAutopilot12h,
  updateAutomationRule,
  type AutomationKind,
  type AutomationRule,
  type Autopilot12hStatus,
  type Channel,
  type ProductQueueItem,
  type ProductionJobSummary,
} from '../lib/api'
import { formatDateTime } from '../lib/format'

const KIND_META: Record<string, { label: string; tone: BadgeTone }> = {
  storybook_factory: { label: 'Xưởng Hoạt Hình · Sổ Chuyện ($0)', tone: 'amber' },
  physics_asmr: { label: '2D Physics ASMR', tone: 'emerald' },
  ai_visual_story: { label: 'AI Story · Khoa học · Roblox', tone: 'violet' },
  explainer_3d: { label: 'Explainer 3D ($0)', tone: 'violet' },
  healing_random: { label: 'Healing ngẫu nhiên', tone: 'emerald' },
  inbox_watch: { label: 'Quét Inbox', tone: 'neutral' },
  product_queue: { label: 'Hàng đợi Sản phẩm', tone: 'amber' },
  trend_video: { label: 'Trend Video', tone: 'violet' },
}

const AI_ARCHETYPE_LABELS: Record<string, string> = {
  auto: 'Tự động RPM cao (Auto)',
  science_what_if: 'Khoa học What-If',
  quick_quiz: 'Đố nhanh 3-2-1 (Quiz)',
  how_it_works: 'Cơ chế Hoạt động',
  roblox_lego_story: 'Truyện Roblox / Lego',
  glass_fruit_asmr: 'Cắt Trái Cây Pha Lê',
  cozy_cooking_asmr: 'Nấu Ăn Cozy ASMR',
  open_topic: 'Chủ đề Tự do',
}

const ASMR_MODE_LABELS: Record<string, string> = {
  auto: 'Mix 18 chế độ (Auto)',
  hydraulic_press_2d: 'Máy Ép Thủy Lực 50 Tấn',
  five_elements_reactor: 'Lò Phản Ứng Ngũ Hành',
  viscosity_race: 'Đua 6 Ống Độ Nhớt',
  xylophone_bounce: 'Đàn Xylophone Nảy Nhịp',
  gravity_sand: 'Cát Trọng Lực 8 Tầng',
  domino_spiral: 'Xoắn Ốc 180 Domino',
  galton_board: 'Bảng Galton 1.024 Hạt',
  ball_multiply: 'Nhân đôi bóng v3 (2 Map)',
  softness_ladder_0_100: 'Độ mềm 0%→100%',
  elements_honey_drop: '6 Nguyên tố Bể Mật Ong',
  territory_war: 'Chiến tranh Lãnh thổ',
  marble_race: 'Đua 6 Viên Bi',
  plinko_maze: 'Plinko 10x Jackpot',
  ring_escape: 'Thoát 10 vòng xoay',
  growing_ball: 'Bóng phình to 100%',
  ball_duel: 'Đấu bóng Cyan vs Gold',
  pendulum_wave: '16 Con lắc Sóng pha',
  block_breaker: 'Phá gạch Pixel-Art',
}

const PRESETS: Array<{
  label: string
  name: string
  kind: AutomationKind
  cron: string
  voice_enabled: boolean
  config_json: Record<string, unknown>
}> = [
  {
    label: '07:00 Sáng · 2D Physics ASMR (Slot 1 · Mix 18 chế độ)',
    name: '2+1 Slot A · 2D Physics ASMR (07:00)',
    kind: 'physics_asmr',
    cron: '0 7 * * *',
    voice_enabled: false,
    config_json: { mode: 'auto', melody: 'auto', map_variant: 'auto' },
  },
  {
    label: '13:00 Trưa · 2D Physics ASMR (Slot 2 · Máy Ép / Cát / Xylophone)',
    name: '2+1 Slot B · 2D Physics ASMR (13:00)',
    kind: 'physics_asmr',
    cron: '0 13 * * *',
    voice_enabled: false,
    config_json: { mode: 'auto', melody: 'auto', map_variant: 'auto' },
  },
  {
    label: '19:00 Tối · AI Video / Khoa học / Roblox Story (Slot 3 · 2+1)',
    name: '2+1 Slot C · AI Story & Science (19:00)',
    kind: 'ai_visual_story',
    cron: '0 19 * * *',
    voice_enabled: true,
    config_json: { archetype: 'auto', use_flow: true, voice_enabled: true, duration_s: 35 },
  },
]

const QUEUE_STATUS_META: Record<string, { label: string; tone: BadgeTone }> = {
  queued: { label: 'Chờ chạy', tone: 'amber' },
  processing: { label: 'Đang dựng', tone: 'violet' },
  done: { label: 'Đã tạo dự án', tone: 'emerald' },
  failed: { label: 'Lỗi', tone: 'red' },
}

export function AutomationPage() {
  const toast = useToast()
  const [channels, setChannels] = useState<Channel[]>([])
  const [rules, setRules] = useState<AutomationRule[]>([])
  const [queueItems, setQueueItems] = useState<ProductQueueItem[]>([])
  const [autopilot, setAutopilot] = useState<Autopilot12hStatus | null>(null)
  const [jobSummary, setJobSummary] = useState<ProductionJobSummary | null>(null)
  const [togglingAutopilot, setTogglingAutopilot] = useState(false)
  const [loading, setLoading] = useState(true)

  // Custom rule modal / inline toggle
  const [showCustomForm, setShowCustomForm] = useState(false)
  const [showLegacyQueue, setShowLegacyQueue] = useState(false)
  const [ruleName, setRuleName] = useState('')
  const [ruleChannelId, setRuleChannelId] = useState<number>(0)
  const [ruleKind, setRuleKind] = useState<AutomationKind>('storybook_factory')
  const [ruleAsmrMode, setRuleAsmrMode] = useState<string>('auto')
  const [ruleAiArchetype, setRuleAiArchetype] = useState<string>('auto')
  const [ruleCron, setRuleCron] = useState('0 7 * * *')
  const [ruleCount, setRuleCount] = useState(1)
  const [creatingRule, setCreatingRule] = useState(false)
  const [runningRuleId, setRunningRuleId] = useState<number | null>(null)

  // Product Queue form
  const [pqChannelId, setPqChannelId] = useState<number>(0)
  const [pqName, setPqName] = useState('')
  const [pqPrice, setPqPrice] = useState('')
  const [pqHighlights, setPqHighlights] = useState('')
  const [pqUrl, setPqUrl] = useState('')
  const [pqPriority, setPqPriority] = useState(0)
  const [pqFiles, setPqFiles] = useState<File[]>([])
  const [addingQueue, setAddingQueue] = useState(false)

  const loadAll = useCallback(async () => {
    try {
      const [ch, r, q, apRes, trackerRes] = await Promise.allSettled([
        listChannels(),
        listAutomationRules(),
        listProductQueue(),
        getAutopilot12hStatus(),
        getYoutubeLiveTracker(false),
      ])
      if (ch.status === 'fulfilled') {
        setChannels(ch.value)
        if (ch.value.length > 0) {
          const activeList = ch.value.filter((c) => c.active)
          const preferred = activeList[0] ?? ch.value[0]
          setRuleChannelId((prev) => prev || preferred.id)
          setPqChannelId((prev) => prev || preferred.id)
        }
      }
      if (r.status === 'fulfilled') setRules(r.value)
      if (q.status === 'fulfilled') setQueueItems(q.value)
      if (apRes.status === 'fulfilled') setAutopilot(apRes.value)
      if (trackerRes.status === 'fulfilled' && trackerRes.value.job_summary) {
        setJobSummary(trackerRes.value.job_summary)
      }
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }, [toast])

  const handleToggleAutopilot = async (nextEnabled: boolean) => {
    setTogglingAutopilot(true)
    try {
      const updated = await toggleAutopilot12h(nextEnabled)
      setAutopilot(updated)
      toast.success(updated.enabled ? 'Đã bật Autopilot 12h' : 'Đã tắt Autopilot 12h (chế độ an toàn mặc định)')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setTogglingAutopilot(false)
    }
  }

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const activeChannels = channels.filter((c) => c.active)
  const selectableChannels = activeChannels.length > 0 ? activeChannels : channels
  const defaultChannelId = ruleChannelId || selectableChannels[0]?.id || 0

  const handleQuickPreset = async (preset: (typeof PRESETS)[number]) => {
    if (!defaultChannelId) {
      toast.error('Hãy tạo ít nhất 1 kênh trước khi thêm quy tắc tự động.')
      return
    }
    setCreatingRule(true)
    try {
      const created = await createAutomationRule({
        name: preset.name,
        channel_id: defaultChannelId,
        kind: preset.kind,
        cron: preset.cron,
        enabled: true,
        videos_per_run: 1,
        aspect_ratio: '9:16',
        language: 'vi',
        voice_enabled: preset.voice_enabled,
        approval_mode: 'review_output',
        config_json: preset.config_json,
      })
      setRules((prev) => [created, ...prev])
      toast.success(`Đã bật quy tắc "${created.name}" (${created.cron})`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreatingRule(false)
    }
  }

  const handleCreateCustomRule = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!ruleChannelId) {
      toast.error('Vui lòng chọn kênh')
      return
    }
    setCreatingRule(true)
    try {
      const created = await createAutomationRule({
        name: ruleName.trim() || `Quy tắc ${KIND_META[ruleKind]?.label ?? ruleKind}`,
        channel_id: ruleChannelId,
        kind: ruleKind,
        cron: ruleCron.trim() || '0 6 * * *',
        enabled: true,
        videos_per_run: ruleCount,
        aspect_ratio: ruleKind === 'explainer_3d' ? '16:9' : '9:16',
        language: ruleKind === 'explainer_3d' ? 'en' : 'vi',
        voice_enabled: ruleKind === 'ai_visual_story' || ruleKind === 'explainer_3d' || ruleKind === 'storybook_factory',
        approval_mode: 'review_output',
        config_json:
          ruleKind === 'storybook_factory'
            ? { source: 'storybook', gatekeeper_min_score: 8 }
            : ruleKind === 'physics_asmr'
            ? { mode: ruleAsmrMode }
            : ruleKind === 'ai_visual_story'
              ? { archetype: ruleAiArchetype, use_flow: true, voice_enabled: true, duration_s: 35 }
              : ruleKind === 'explainer_3d'
                ? { style_slug: 'auto', duration_s: 90, voice_enabled: true }
                : undefined,
      })
      setRules((prev) => [created, ...prev])
      setRuleName('')
      setShowCustomForm(false)
      toast.success(`Đã tạo quy tắc "${created.name}"`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreatingRule(false)
    }
  }

  const handleToggleRule = async (rule: AutomationRule, enabled: boolean) => {
    try {
      const updated = await updateAutomationRule(rule.id, { enabled })
      setRules((prev) => prev.map((r) => (r.id === updated.id ? updated : r)))
      toast.info(enabled ? `Đã bật "${rule.name}"` : `Đã tạm tắt "${rule.name}"`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleRunRuleNow = async (rule: AutomationRule) => {
    setRunningRuleId(rule.id)
    try {
      const res = await runAutomationRuleNow(rule.id)
      const count = res.created_count ?? res.project_ids?.length ?? 0
      toast.success(
        count > 0
          ? `Đã chạy "${rule.name}": tạo ${count} dự án vào hàng đợi`
          : `Đã thực thi quy tắc "${rule.name}"`,
      )
      await loadAll()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setRunningRuleId(null)
    }
  }

  const handleDeleteRule = async (rule: AutomationRule) => {
    if (!window.confirm(`Xoá quy tắc "${rule.name}"?`)) return
    try {
      await deleteAutomationRule(rule.id)
      setRules((prev) => prev.filter((r) => r.id !== rule.id))
      toast.info(`Đã xoá quy tắc "${rule.name}"`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleAddQueueItem = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!pqChannelId) {
      toast.error('Vui lòng chọn kênh')
      return
    }
    if (!pqName.trim()) {
      toast.error('Vui lòng nhập tên sản phẩm')
      return
    }
    setAddingQueue(true)
    try {
      const form = new FormData()
      form.append('channel_id', String(pqChannelId))
      form.append('product_name', pqName.trim())
      form.append('price', pqPrice.trim())
      form.append('highlights', pqHighlights.trim())
      form.append('product_url', pqUrl.trim())
      form.append('priority', String(pqPriority))
      pqFiles.forEach((f) => form.append('files', f))

      const created = await addProductQueueItem(form)
      setQueueItems((prev) => [created, ...prev])
      setPqName('')
      setPqPrice('')
      setPqHighlights('')
      setPqUrl('')
      setPqPriority(0)
      setPqFiles([])
      toast.success(`Đã đưa "${created.product_name}" vào hàng đợi sản xuất`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setAddingQueue(false)
    }
  }

  const handleDeleteQueueItem = async (item: ProductQueueItem) => {
    try {
      await deleteProductQueueItem(item.id)
      setQueueItems((prev) => prev.filter((q) => q.id !== item.id))
      toast.info(`Đã xoá "${item.product_name}" khỏi hàng đợi`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const channelNameById = (id: number) =>
    channels.find((c) => c.id === id)?.name ?? `Kênh #${id}`

  return (
    <PageShell
      title="Lịch & Worker Lease"
      badge={
        <Badge tone={autopilot?.enabled ? 'emerald' : 'neutral'}>
          {autopilot?.enabled ? 'Autopilot: ĐANG BẬT' : 'Autopilot: TẮT (Mặc định)'}
        </Badge>
      }
      subtitle="Quản lý Autopilot (mặc định TẮT), trạng thái DB Worker Lease và quy tắc chạy định kỳ"
      actions={
        <Button variant="quiet" size="sm" onClick={() => void loadAll()}>
          <IconRefresh size={14} />
          <span>Làm mới</span>
        </Button>
      }
    >
      {/* Autopilot Default-OFF & DB Worker Lease Status */}
      <Card className="mb-6">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-edge pb-4">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-medium text-ink">Autopilot &amp; DB Worker Lease</h2>
              <Badge tone={autopilot?.enabled ? 'amber' : 'emerald'}>
                {autopilot?.enabled ? 'Đang chạy tự động' : 'TẮT mặc định · Chờ Admin duyệt'}
              </Badge>
            </div>
            <p className="mt-1 text-xs text-ink-dim">
              Autopilot luôn mặc định TẮT khi khởi động để bảo vệ quota &amp; giữ toàn quyền duyệt 10–15 phút/ngày tại Studio.
            </p>
          </div>
          <div className="flex items-center gap-3">
            <Toggle
              checked={Boolean(autopilot?.enabled)}
              onChange={(v) => {
                if (!togglingAutopilot) void handleToggleAutopilot(v)
              }}
              label={autopilot?.enabled ? 'Bật Autopilot 12h' : 'Tắt Autopilot 12h'}
            />
          </div>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-3 lg:grid-cols-6 text-xs">
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Worker Lease hoạt động</div>
            <div className="mt-0.5 font-mono text-base font-medium text-accent tabular-nums">
              {jobSummary?.active_leases ?? 0}
            </div>
          </div>
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Đang render</div>
            <div className="mt-0.5 font-mono text-base font-medium text-ink tabular-nums">
              {jobSummary?.running ?? 0}
            </div>
          </div>
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Đang xếp hàng</div>
            <div className="mt-0.5 font-mono text-base font-medium text-ink tabular-nums">
              {jobSummary?.queued ?? 0}
            </div>
          </div>
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Chờ Admin duyệt</div>
            <div className="mt-0.5 font-mono text-base font-medium text-warn tabular-nums">
              {jobSummary?.awaiting_review ?? 0}
            </div>
          </div>
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Cần đối soát (Lease)</div>
            <div className="mt-0.5 font-mono text-base font-medium text-ink tabular-nums">
              {jobSummary?.needs_reconcile ?? 0}
            </div>
          </div>
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Lỗi</div>
            <div className="mt-0.5 font-mono text-base font-medium text-neg tabular-nums">
              {jobSummary?.failed ?? 0}
            </div>
          </div>
        </div>
      </Card>

      {/* Section 1: Quy tắc chạy hằng ngày (AutomationRule) */}
      <section className="mb-8 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-medium text-ink">
              <IconBolt size={16} className="text-accent" />
              <span>Quy tắc chạy hằng ngày</span>
            </h2>
            <p className="mt-0.5 text-xs text-ink-dim">
              Tạo nhanh bằng 1 chạm hoặc bật/tắt lịch chạy tự động theo múi giờ Asia/Ho_Chi_Minh.
            </p>
          </div>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setShowCustomForm((v) => !v)}
          >
            {showCustomForm ? 'Đóng form tuỳ chỉnh' : '+ Thêm quy tắc tuỳ chỉnh'}
          </Button>
        </div>

        {/* 1-click quick preset buttons */}
        <div className="grid gap-2.5 sm:grid-cols-3">
          {PRESETS.map((preset) => (
            <button
              key={preset.name}
              type="button"
              disabled={creatingRule}
              onClick={() => void handleQuickPreset(preset)}
              className="flex flex-col items-start gap-1 rounded-xl border border-edge bg-panel px-4 py-3 text-left transition-colors hover:border-accent/60 hover:bg-raised disabled:opacity-50"
            >
              <span className="text-xs font-medium text-accent">{preset.label}</span>
              <span className="font-mono text-[11px] text-ink-mute">{preset.cron}</span>
            </button>
          ))}
        </div>

        {showCustomForm ? (
          <Card>
            <form onSubmit={(e) => void handleCreateCustomRule(e)} className="grid gap-3 sm:grid-cols-5 items-end">
              <Field label="Tên quy tắc">
                <TextInput
                  value={ruleName}
                  onChange={(e) => setRuleName(e.target.value)}
                  placeholder="VD: Healing sáng 6h"
                />
              </Field>
              <Field label="Loại pipeline">
                <Select
                  value={ruleKind}
                  onChange={(e) => setRuleKind(e.target.value as AutomationKind)}
                >
                  <option value="storybook_factory">⭐ Xưởng Hoạt Hình · Sổ Chuyện ($0) — Khuyến nghị</option>
                  <option value="physics_asmr">2D Physics ASMR (18 chế độ 5C-2)</option>
                  <option value="ai_visual_story">AI Story · Khoa học · Roblox (2+1)</option>
                  <option value="explainer_3d">Explainer 3D ($0)</option>
                  <option value="healing_random">Healing ngẫu nhiên</option>
                  <option value="inbox_watch">Quét Inbox</option>
                  <option value="product_queue">Hàng đợi Sản phẩm</option>
                  <option value="trend_video">Trend Video</option>
                </Select>
              </Field>
              {ruleKind === 'physics_asmr' ? (
                <Field label="Chế độ ASMR">
                  <Select
                    value={ruleAsmrMode}
                    onChange={(e) => setRuleAsmrMode(e.target.value)}
                  >
                    {Object.entries(ASMR_MODE_LABELS).map(([k, label]) => (
                      <option key={k} value={k}>
                        {label}
                      </option>
                    ))}
                  </Select>
                </Field>
              ) : ruleKind === 'ai_visual_story' ? (
                <Field label="Thể loại AI Story">
                  <Select
                    value={ruleAiArchetype}
                    onChange={(e) => setRuleAiArchetype(e.target.value)}
                  >
                    {Object.entries(AI_ARCHETYPE_LABELS).map(([k, label]) => (
                      <option key={k} value={k}>
                        {label}
                      </option>
                    ))}
                  </Select>
                </Field>
              ) : null}
              <Field label="Kênh đích">
                <Select
                  value={String(ruleChannelId)}
                  onChange={(e) => setRuleChannelId(Number(e.target.value))}
                >
                  {selectableChannels.map((c) => (
                    <option key={c.id} value={String(c.id)}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Cron (5 trường)">
                <TextInput
                  value={ruleCron}
                  onChange={(e) => setRuleCron(e.target.value)}
                  placeholder="0 6 * * *"
                  className="font-mono"
                />
              </Field>
              <div className="flex items-end gap-2">
                <Field label="Số video/lần">
                  <TextInput
                    type="number"
                    min={1}
                    max={5}
                    value={ruleCount}
                    onChange={(e) => setRuleCount(Number(e.target.value) || 1)}
                  />
                </Field>
                <Button type="submit" variant="primary" disabled={creatingRule}>
                  Tạo
                </Button>
              </div>
            </form>
          </Card>
        ) : null}

        {loading ? (
          <div className="grid gap-3 md:grid-cols-2">
            <SkeletonCard />
            <SkeletonCard />
          </div>
        ) : rules.length === 0 ? (
          <Card className="py-10 text-center text-sm text-ink-mute">
            Chưa có quy tắc tự động nào. Bấm một trong các preset phía trên để khởi tạo nhanh.
          </Card>
        ) : (
          <div className="space-y-2.5">
            {rules.map((rule) => {
              const kindMeta = KIND_META[rule.kind] ?? { label: rule.kind, tone: 'neutral' as BadgeTone }
              const asmrRuleMode =
                rule.kind === 'physics_asmr' && typeof rule.config_json?.mode === 'string'
                  ? rule.config_json.mode
                  : null
              const aiRuleArchetype =
                rule.kind === 'ai_visual_story' && typeof rule.config_json?.archetype === 'string'
                  ? rule.config_json.archetype
                  : null
              return (
                <div
                  key={rule.id}
                  className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-edge bg-panel px-5 py-4"
                >
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-ink">{rule.name}</span>
                      <Badge tone={kindMeta.tone}>{kindMeta.label}</Badge>
                      {asmrRuleMode ? (
                        <Badge tone="violet">
                          {ASMR_MODE_LABELS[asmrRuleMode] ?? asmrRuleMode}
                        </Badge>
                      ) : null}
                      {aiRuleArchetype ? (
                        <Badge tone="emerald">
                          {AI_ARCHETYPE_LABELS[aiRuleArchetype] ?? aiRuleArchetype}
                        </Badge>
                      ) : null}
                      <Badge tone="neutral" className="font-mono">
                        {rule.cron}
                      </Badge>
                      {rule.last_status ? (
                        <Badge
                          tone={
                            rule.last_status === 'success' || rule.last_status === 'ok'
                              ? 'emerald'
                              : rule.last_status === 'failed' || rule.last_status === 'error'
                                ? 'red'
                                : 'neutral'
                          }
                        >
                          {rule.last_status}
                        </Badge>
                      ) : null}
                    </div>
                    <div className="flex flex-wrap items-center gap-3 text-xs text-ink-mute">
                      <span>Kênh: {rule.channel_name || channelNameById(rule.channel_id)}</span>
                      <span>·</span>
                      <span>{rule.videos_per_run} video/lần</span>
                      {rule.last_run_at ? (
                        <>
                          <span>·</span>
                          <span>Chạy gần nhất: {formatDateTime(rule.last_run_at)}</span>
                        </>
                      ) : null}
                      {rule.next_run_at ? (
                        <>
                          <span>·</span>
                          <span>Kế tiếp: {formatDateTime(rule.next_run_at)}</span>
                        </>
                      ) : null}
                    </div>
                    {rule.last_error ? (
                      <p className="text-xs text-neg">{rule.last_error}</p>
                    ) : null}
                  </div>

                  <div className="flex flex-wrap items-center gap-3">
                    <Toggle
                      checked={rule.enabled}
                      onChange={(checked) => void handleToggleRule(rule, checked)}
                      label={rule.enabled ? 'Đang bật' : 'Tắt'}
                    />
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={runningRuleId === rule.id}
                      onClick={() => void handleRunRuleNow(rule)}
                    >
                      <IconPlay size={13} />
                      <span>{runningRuleId === rule.id ? 'Đang chạy…' : 'Chạy ngay'}</span>
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => void handleDeleteRule(rule)}
                      title="Xoá quy tắc"
                    >
                      <IconTrash size={13} />
                    </Button>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </section>

      {/* Section 2: Hàng đợi Sản phẩm (Phase 6 — thu gọn mặc định trong v5.0) */}
      <section className="space-y-4">
        <div className="flex items-center justify-between border-t border-edge pt-5">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-medium text-ink-dim">
              <IconQueue size={15} className="text-ink-mute" />
              <span>Hàng đợi Sản phẩm &amp; Affiliate (Lưu trữ Phase 6 · {queueItems.length})</span>
            </h2>
          </div>
          <Button variant="ghost" size="sm" onClick={() => setShowLegacyQueue((v) => !v)}>
            {showLegacyQueue ? 'Thu gọn' : 'Mở hàng đợi cũ'}
          </Button>
        </div>

        {showLegacyQueue ? (
          <div className="grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <div className="mb-4 flex items-center gap-2">
            <IconQueue size={16} className="text-accent" />
            <h2 className="text-base font-medium text-ink">Thêm vào Hàng đợi Sản phẩm</h2>
          </div>

          <form onSubmit={(e) => void handleAddQueueItem(e)} className="space-y-3.5">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Kênh đích">
                <Select
                  value={String(pqChannelId)}
                  onChange={(e) => setPqChannelId(Number(e.target.value))}
                >
                  {selectableChannels.map((c) => (
                    <option key={c.id} value={String(c.id)}>
                      {c.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Độ ưu tiên" hint="Số lớn chạy trước">
                <TextInput
                  type="number"
                  value={pqPriority}
                  onChange={(e) => setPqPriority(Number(e.target.value) || 0)}
                />
              </Field>
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Tên sản phẩm *">
                <TextInput
                  value={pqName}
                  onChange={(e) => setPqName(e.target.value)}
                  placeholder="VD: Tai nghe chống ồn ANC"
                />
              </Field>
              <Field label="Giá / Khuyến mãi">
                <TextInput
                  value={pqPrice}
                  onChange={(e) => setPqPrice(e.target.value)}
                  placeholder="VD: 499k"
                />
              </Field>
            </div>

            <Field label="Điểm nổi bật">
              <textarea
                rows={2}
                value={pqHighlights}
                onChange={(e) => setPqHighlights(e.target.value)}
                placeholder="Pin 40 giờ, chống ồn -42dB, sạc nhanh Type-C..."
                className="w-full rounded-lg border border-edge bg-raised px-3 py-2 text-sm text-ink outline-none focus:border-accent"
              />
            </Field>

            <Field label="Link sản phẩm (tuỳ chọn)">
              <TextInput
                value={pqUrl}
                onChange={(e) => setPqUrl(e.target.value)}
                placeholder="https://shopee.vn/..."
              />
            </Field>

            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-dashed border-edge bg-deep px-3.5 py-2.5">
              <div>
                <input
                  id="queue-product-images"
                  type="file"
                  multiple
                  accept="image/png,image/jpeg,image/webp"
                  onChange={(e) => setPqFiles(Array.from(e.target.files ?? []).slice(0, 10))}
                  className="hidden"
                />
                <label
                  htmlFor="queue-product-images"
                  className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-accent hover:underline"
                >
                  <IconUpload size={14} />
                  <span>Chọn ảnh sản phẩm ({pqFiles.length})</span>
                </label>
              </div>
              <Button type="submit" variant="primary" size="sm" disabled={addingQueue}>
                {addingQueue ? 'Đang xếp hàng…' : 'Thêm vào hàng đợi'}
              </Button>
            </div>
          </form>
        </Card>

        <Card className="lg:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-medium text-ink">
              Hàng đợi Sản phẩm ({queueItems.length})
            </h2>
            <span className="text-xs text-ink-mute">
              Quy tắc <span className="font-mono text-ink-dim">product_queue</span> sẽ tự lấy theo ưu tiên
            </span>
          </div>

          {queueItems.length === 0 ? (
            <p className="py-12 text-center text-sm text-ink-mute">
              Hàng đợi đang trống. Thêm sản phẩm ở bên trái để hệ thống tự dựng video vào sáng hôm sau.
            </p>
          ) : (
            <div className="max-h-[520px] space-y-2.5 overflow-y-auto pr-1">
              {queueItems.map((item) => {
                const st = QUEUE_STATUS_META[item.status] ?? {
                  label: item.status,
                  tone: 'neutral' as BadgeTone,
                }
                return (
                  <div
                    key={item.id}
                    className="flex flex-wrap items-start justify-between gap-3 rounded-xl border border-edge bg-deep p-3.5"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-medium text-ink">{item.product_name}</span>
                        {item.price ? <Badge tone="amber">{item.price}</Badge> : null}
                        <Badge tone={st.tone}>{st.label}</Badge>
                        <Badge tone="neutral">Ưu tiên {item.priority}</Badge>
                      </div>
                      {item.highlights ? (
                        <p className="mt-1 line-clamp-2 text-xs text-ink-dim">
                          {item.highlights}
                        </p>
                      ) : null}
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-ink-mute">
                        <span>{item.channel_name || channelNameById(item.channel_id)}</span>
                        <span>·</span>
                        <span>{item.image_paths?.length ?? 0} ảnh</span>
                        {item.project_id ? (
                          <>
                            <span>·</span>
                            <Link
                              to={`/studio?id=${item.project_id}`}
                              className="inline-flex items-center gap-1 text-accent hover:underline"
                            >
                              <span>Dự án #{item.project_id}</span>
                              <IconExternal size={11} />
                            </Link>
                          </>
                        ) : null}
                      </div>
                      {item.error ? (
                        <p className="mt-1 text-xs text-neg">{item.error}</p>
                      ) : null}
                    </div>

                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => void handleDeleteQueueItem(item)}
                      title="Xoá khỏi hàng đợi"
                    >
                      <IconTrash size={13} />
                    </Button>
                  </div>
                )
              })}
            </div>
          )}
        </Card>
          </div>
        ) : null}
      </section>
    </PageShell>
  )
}
