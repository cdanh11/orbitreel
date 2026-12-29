import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { EmptyState, PageShell } from '../components/PageShell'
import { useToast } from '../components/ToastProvider'
import { Badge, Button, Card, Field, ProgressBar, Select, SkeletonCard, TextInput, type BadgeTone } from '../components/ui'
import {
  approveProject,
  createStorybookEntry,
  deleteStorybookEntry,
  discoverStorybook,
  evolveStorybook,
  getEvolutionSummary,
  getProject,
  listStorybook,
  rejectProject,
  runDailyMission,
  startStorybookEntry,
  type EvolutionSummary,
  type ProductionProject,
  type SketchPreset,
  type StoryEngineStyle,
  type StoryLanguage,
  type StorybookEntry,
} from '../lib/api'

const LANG_FILTERS: Array<{ key: '' | StoryLanguage; label: string }> = [
  { key: '', label: 'Tất cả' },
  { key: 'vi', label: 'Tiếng Việt' },
  { key: 'en', label: 'US English' },
  { key: 'ja', label: 'JP 日本語' },
]

const LANG_LABEL: Record<string, string> = { vi: 'Tiếng Việt', en: 'US English', ja: 'JP 日本語' }

const ENGINE_LABEL: Record<StoryEngineStyle, string> = {
  sketchbook_2d: 'Sổ Tay Bút Chì 2D ($0)',
  neo_brutalist_chibi: 'Neo-Brutalist Chibi',
  explainer_3d: 'Explainer 3D',
}

const SKETCH_PRESET_LABEL: Record<SketchPreset, string> = {
  colored_pencil: 'Chì màu & Mực nước',
  graphite_pencil: 'Chì than đen trắng',
  inked_cartoon: 'Truyện tranh 2D',
}

const STORY_STATUS: Record<string, { label: string; tone: BadgeTone }> = {
  queued: { label: 'Chờ làm', tone: 'neutral' },
  in_progress: { label: 'Đang chạy', tone: 'violet' },
  done: { label: 'Xong', tone: 'emerald' },
  failed: { label: 'Lỗi', tone: 'red' },
  archived: { label: 'Lưu trữ', tone: 'neutral' },
}

const STAGES = [
  { n: 1, name: 'Sổ Chuyện', key: 'so_chuyen' },
  { n: 2, name: 'Nghiên Cứu', key: 'nghien_cuu' },
  { n: 3, name: 'Biên Kịch', key: 'bien_kich' },
  { n: 4, name: 'Lão Canh Mũi ≥ 8/10', key: 'lao_canh_mui' },
  { n: 5, name: 'Đạo Diễn Hoạt Họa', key: 'dao_dien' },
  { n: 6, name: 'Giọng & Phụ Đề', key: 'giong' },
  { n: 7, name: 'Readcheck & Xuất', key: 'readcheck' },
]

const RUNNING_STATUSES = new Set(['draft', 'analyzing', 'scripting', 'sourcing', 'rendering', 'qa_checking'])

const STATUS_LABEL: Record<string, string> = {
  draft: 'Nháp',
  analyzing: 'Đang nghiên cứu',
  scripting: 'Đang viết kịch bản',
  awaiting_script_approval: 'Chờ duyệt kịch bản',
  sourcing: 'Đang dựng cảnh',
  rendering: 'Đang render',
  qa_checking: 'Đang kiểm tra QA',
  awaiting_review: 'Chờ duyệt',
  approved: 'Đã duyệt',
  rejected: 'Đã từ chối',
  failed: 'Lỗi',
}

interface CrewTraceEntry {
  stage?: string | number
  name?: string
  status?: string
  ts?: string
  note?: string
}

interface GatekeeperRound {
  round?: number
  score?: number
  stamp?: string
  reasons?: string[] | string
}

function asArray<T>(v: unknown): T[] {
  return Array.isArray(v) ? (v as T[]) : []
}

interface ResearchSource {
  title?: string
  url?: string
  snippet?: string
}

function getResearchSources(p: ProductionProject | null): ResearchSource[] {
  if (!p) return []
  const fromScript = asArray<ResearchSource>(p.script_json?.research_sources)
  return fromScript.length ? fromScript : asArray<ResearchSource>(p.audience_analysis?.research_sources)
}

function getVoiceMeanDb(p: ProductionProject | null): number | null {
  if (!p) return null
  const v = p.script_json?.voice_mean_db ?? p.audience_analysis?.voice_mean_db
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

interface PacingPlanInfo {
  target_duration_s?: number
  min_beats?: number
  max_beats?: number
  depth_tier?: string
  rationale?: string
}

function getPacingInfo(p: ProductionProject | null): { plan: PacingPlanInfo | null; arc: string } {
  if (!p) return { plan: null, arc: '' }
  const rawPlan = p.script_json?.pacing_plan ?? p.audience_analysis?.pacing_plan
  const plan = rawPlan && typeof rawPlan === 'object' ? (rawPlan as PacingPlanInfo) : null
  const rawArc = p.script_json?.story_arc_summary ?? p.audience_analysis?.story_arc_summary
  const arc = typeof rawArc === 'string' ? rawArc : ''
  return { plan, arc }
}

function getCrewTrace(p: ProductionProject | null): CrewTraceEntry[] {
  if (!p) return []
  const fromScript = asArray<CrewTraceEntry>(p.script_json?.crew_trace)
  return fromScript.length ? fromScript : asArray<CrewTraceEntry>(p.audience_analysis?.crew_trace)
}

function getGatekeeper(p: ProductionProject | null): { rounds: GatekeeperRound[]; final: number | null } {
  if (!p) return { rounds: [], final: null }
  const src = (k: string) => p.script_json?.[k] ?? p.audience_analysis?.[k]
  const rounds = asArray<GatekeeperRound>(src('gatekeeper_history'))
  const f = src('final_gatekeeper_score')
  return { rounds, final: typeof f === 'number' ? f : null }
}

type StageState = 'done' | 'running' | 'pending' | 'failed'

function deriveStages(p: ProductionProject | null): Array<{ state: StageState; note: string }> {
  const out: Array<{ state: StageState; note: string }> = STAGES.map(() => ({ state: 'pending', note: '' }))
  if (!p) return out
  // Baseline from project status
  const statusIdx: Record<string, number> = {
    draft: 1,
    analyzing: 2,
    scripting: 3,
    awaiting_script_approval: 4,
    sourcing: 5,
    rendering: 6,
    qa_checking: 7,
    awaiting_review: 8,
    approved: 8,
    rejected: 8,
  }
  const cur = statusIdx[p.status]
  if (cur !== undefined) {
    out.forEach((s, i) => {
      s.state = i + 1 < cur ? 'done' : i + 1 === cur && cur <= 7 ? 'running' : 'pending'
    })
  }
  if (p.status === 'failed') {
    out[0].state = 'done'
  }
  // Overlay crew_trace
  for (const t of getCrewTrace(p)) {
    let idx = -1
    const num = Number(t.stage)
    if (Number.isFinite(num) && num >= 1 && num <= 7) idx = num - 1
    else {
      const hay = `${t.stage ?? ''} ${t.name ?? ''}`.toLowerCase()
      idx = STAGES.findIndex((s) => hay.includes(s.key) || hay.includes(s.name.toLowerCase().split(' ≥')[0]))
    }
    if (idx < 0) continue
    const st = (t.status ?? '').toLowerCase()
    if (['done', 'ok', 'passed', 'success', 'completed', 'đạt'].includes(st)) out[idx].state = 'done'
    else if (['running', 'in_progress', 'started'].includes(st)) out[idx].state = 'running'
    else if (['failed', 'error'].includes(st)) out[idx].state = 'failed'
    if (t.note) out[idx].note = t.note
  }
  if (p.status === 'failed' && !out.some((s) => s.state === 'failed')) {
    const run = out.findIndex((s) => s.state !== 'done')
    if (run >= 0) out[run].state = 'failed'
  }
  if (p.status === 'awaiting_review' || p.status === 'approved') out.forEach((s) => (s.state = 'done'))
  return out
}

function StepPill({ n, text }: { n: string; text: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-edge bg-panel px-3 py-1 text-xs text-ink-dim">
      <span className="font-mono text-accent">{n}</span>
      {text}
    </span>
  )
}

export function AnimationFactoryPage() {
  const toast = useToast()
  const [stories, setStories] = useState<StorybookEntry[]>([])
  const [loading, setLoading] = useState(true)
  const [langFilter, setLangFilter] = useState<'' | StoryLanguage>('')
  const [showForm, setShowForm] = useState(false)
  const [saving, setSaving] = useState(false)
  const [discovering, setDiscovering] = useState(false)
  const [startingId, setStartingId] = useState<number | null>(null)
  const [runningMission, setRunningMission] = useState(false)
  const [evolving, setEvolving] = useState(false)
  const [evoSummary, setEvoSummary] = useState<EvolutionSummary | null>(null)
  const [project, setProject] = useState<ProductionProject | null>(null)
  const [busyAction, setBusyAction] = useState(false)

  const [fTitle, setFTitle] = useState('')
  const [fPremise, setFPremise] = useState('')
  const [fEngine, setFEngine] = useState<StoryEngineStyle>('sketchbook_2d')
  const [fPreset, setFPreset] = useState<SketchPreset>('colored_pencil')
  const [fVeoHook, setFVeoHook] = useState(false)
  const [fAspect, setFAspect] = useState<'9:16' | '16:9'>('9:16')
  const [fLang, setFLang] = useState<StoryLanguage>('vi')
  const [fDurationChoice, setFDurationChoice] = useState<string>('auto')
  const [fCategory, setFCategory] = useState<string>('science')
  const [fRef, setFRef] = useState('')

  const loadStories = useCallback(async () => {
    try {
      const [data, summary] = await Promise.all([
        listStorybook({ language: langFilter || undefined }),
        getEvolutionSummary().catch(() => null),
      ])
      setStories(data.filter((s) => s.status !== 'archived'))
      if (summary) setEvoSummary(summary)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }, [langFilter, toast])

  useEffect(() => {
    void loadStories()
  }, [loadStories])

  // Poll running project
  const projectId = project?.id
  const projectStatus = project?.status
  useEffect(() => {
    if (!projectId || !projectStatus || !RUNNING_STATUSES.has(projectStatus)) return
    const timer = window.setInterval(async () => {
      try {
        const fresh = await getProject(projectId)
        setProject(fresh)
        if (!RUNNING_STATUSES.has(fresh.status)) void loadStories()
      } catch {
        // keep polling silently
      }
    }, 3000)
    return () => window.clearInterval(timer)
  }, [projectId, projectStatus, loadStories])

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!fTitle.trim()) {
      toast.error('Vui lòng nhập tiêu đề chuyện')
      return
    }
    setSaving(true)
    try {
      const isAuto = fDurationChoice === 'auto'
      await createStorybookEntry({
        title: fTitle.trim(),
        premise: fPremise.trim(),
        category: fCategory,
        engine_style: fEngine,
        aspect_ratio: fAspect,
        duration_s: isAuto ? 90 : Number(fDurationChoice),
        duration_mode: isAuto ? 'auto' : 'custom',
        language: fLang,
        reference_url: fRef.trim(),
        sketch_preset: fEngine === 'sketchbook_2d' ? fPreset : undefined,
        use_veo_hook: fEngine === 'sketchbook_2d' ? fVeoHook : false,
      })
      setFTitle('')
      setFPremise('')
      setFRef('')
      setFVeoHook(false)
      setShowForm(false)
      toast.success('Đã thêm chuyện vào Sổ')
      await loadStories()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setSaving(false)
    }
  }

  const handleDiscover = async () => {
    setDiscovering(true)
    try {
      const res = await discoverStorybook()
      toast.success(res.created > 0 ? `Đã tạo ${res.created} ý tưởng mới vào Sổ Chuyện` : 'Chưa có ý tưởng mới phù hợp')
      await loadStories()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setDiscovering(false)
    }
  }

  const handleDailyMission = async () => {
    setRunningMission(true)
    try {
      const res = await runDailyMission({ max_per_channel: 1 })
      if (res.items.length > 0) {
        setProject(res.items[0].project)
        toast.success(`Đã khởi động ${res.launched} video nhiệm vụ hôm nay (B1/B3)`)
      } else {
        toast.info('Chưa có kênh đang bật hoặc chưa có chuyện khả dụng')
      }
      await loadStories()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setRunningMission(false)
    }
  }

  const handleEvolve = async () => {
    setEvolving(true)
    try {
      const res = await evolveStorybook({ max_new: 3 })
      toast.success(
        res.created > 0
          ? `Đã tiến hóa thêm ${res.created} chuyện mới cho chu kỳ tiếp theo`
          : 'Chưa có chuyện mới cần tiến hóa',
      )
      await loadStories()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setEvolving(false)
    }
  }

  const handleStart = async (story: StorybookEntry) => {
    setStartingId(story.id)
    try {
      const res = await startStorybookEntry(story.id)
      setProject(res.project)
      toast.success(`Đã bắt đầu "${res.story.title}" — Đội 7 Chặng đang chạy`)
      await loadStories()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setStartingId(null)
    }
  }

  const handleOpen = async (story: StorybookEntry) => {
    if (!story.project_id) return
    try {
      setProject(await getProject(story.project_id))
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleDelete = async (story: StorybookEntry) => {
    if (!window.confirm(`Xóa "${story.title}" khỏi Sổ?`)) return
    try {
      await deleteStorybookEntry(story.id)
      await loadStories()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleApprove = async () => {
    if (!project) return
    setBusyAction(true)
    try {
      setProject(await approveProject(project.id))
      toast.success('Đã duyệt video')
      void loadStories()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBusyAction(false)
    }
  }

  const handleReject = async () => {
    if (!project) return
    const reason = window.prompt('Lý do từ chối (không bắt buộc):', '')
    if (reason === null) return
    setBusyAction(true)
    try {
      setProject(await rejectProject(project.id, reason))
      toast.info('Đã từ chối video')
      void loadStories()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBusyAction(false)
    }
  }

  const stages = useMemo(() => deriveStages(project), [project])
  const gate = useMemo(() => getGatekeeper(project), [project])
  const trace = useMemo(() => getCrewTrace(project), [project])
  const researchSources = useMemo(() => getResearchSources(project), [project])
  const voiceMeanDb = useMemo(() => getVoiceMeanDb(project), [project])
  const pacingInfo = useMemo(() => getPacingInfo(project), [project])
  const socialEntries = project ? Object.entries(project.social_package ?? {}) : []
  const canReview = project?.status === 'awaiting_review'

  return (
    <PageShell
      title="Xưởng Hoạt Hình Tự Động · Đội 7 Chặng"
      subtitle="Chọn chuyện trong Sổ, bấm Start, Đội 7 Chặng tự làm — bạn chỉ việc xem và duyệt."
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="ai" onClick={() => void handleDailyMission()} disabled={runningMission}>
            {runningMission ? 'Đang chạy nhiệm vụ...' : '⚡ Nhiệm vụ hôm nay'}
          </Button>
          <Button variant="subtle" onClick={() => void handleEvolve()} disabled={evolving}>
            {evolving ? 'Đang tiến hóa...' : '🧬 Tiến hóa chu kỳ'}
          </Button>
          <Link to="/automation">
            <Button variant="ghost">Auto-Pilot · Lịch tự động →</Button>
          </Link>
        </div>
      }
    >
      <div className="mb-6 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <StepPill n="①" text="Chọn chuyện trong Sổ" />
          <span className="text-ink-mute">→</span>
          <StepPill n="②" text="Bấm Start (7 chặng + Cổng Gác ≥ 8/10)" />
          <span className="text-ink-mute">→</span>
          <StepPill n="③" text="Xem & Duyệt" />
        </div>
        {evoSummary && (
          <div className="flex flex-wrap items-center gap-2 text-xs text-ink-dim">
            {evoSummary.avg_gatekeeper_score !== null && (
              <Badge tone="emerald">Điểm TB: {evoSummary.avg_gatekeeper_score.toFixed(1)}/10</Badge>
            )}
            <Badge tone="violet">Đã tiến hóa: {evoSummary.evolved_generated}</Badge>
            {evoSummary.shorts_quota_saved_units > 0 && (
              <Badge tone="neutral">Tiết kiệm quota: {evoSummary.shorts_quota_saved_units} units</Badge>
            )}
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(360px,5fr)_7fr]">
        {/* LEFT: Sổ Chuyện */}
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-medium text-ink">Sổ Chuyện</h2>
            <div className="flex gap-2">
              <Button size="sm" variant="ai" onClick={handleDiscover} disabled={discovering}>
                {discovering ? 'Đang tạo...' : '✨ Tạo ý tưởng mới'}
              </Button>
              <Button size="sm" variant="subtle" onClick={() => setShowForm((v) => !v)}>
                {showForm ? 'Đóng' : '+ Thêm chuyện'}
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {LANG_FILTERS.map((f) => (
              <button
                key={f.key || 'all'}
                type="button"
                onClick={() => setLangFilter(f.key)}
                className={`rounded-full border px-3 py-1 text-xs transition-colors ${
                  langFilter === f.key
                    ? 'border-accent/50 bg-accent/12 text-accent'
                    : 'border-edge bg-panel text-ink-dim hover:text-ink'
                }`}
              >
                {f.label}
              </button>
            ))}
          </div>

          {showForm ? (
            <Card>
              <form onSubmit={handleAdd} className="space-y-3">
                <Field label="Tiêu đề">
                  <TextInput value={fTitle} onChange={(e) => setFTitle(e.target.value)} placeholder="VD: Chú mèo và cái hộp bí ẩn" />
                </Field>
                <Field label="Ý tưởng / Premise" hint="Không bắt buộc">
                  <TextInput value={fPremise} onChange={(e) => setFPremise(e.target.value)} placeholder="Tóm tắt 1–2 câu" />
                </Field>
                <div className="grid grid-cols-2 gap-3">
                  <Field label="Engine">
                    <Select value={fEngine} onChange={(e) => setFEngine(e.target.value as StoryEngineStyle)}>
                      <option value="sketchbook_2d">Sổ Tay Bút Chì 2D ($0)</option>
                      <option value="neo_brutalist_chibi">Neo-Brutalist Chibi</option>
                      <option value="explainer_3d">Explainer 3D (132 style)</option>
                    </Select>
                  </Field>
                  <Field label="Ngôn ngữ">
                    <Select value={fLang} onChange={(e) => setFLang(e.target.value as StoryLanguage)}>
                      <option value="vi">Tiếng Việt</option>
                      <option value="en">US English</option>
                      <option value="ja">JP 日本語</option>
                    </Select>
                  </Field>
                  <Field label="Tỉ lệ khung">
                    <Select value={fAspect} onChange={(e) => setFAspect(e.target.value as '9:16' | '16:9')}>
                      <option value="9:16">9:16 (Shorts)</option>
                      <option value="16:9">16:9 (Ngang)</option>
                    </Select>
                  </Field>
                  <Field label="Chủ đề">
                    <Select value={fCategory} onChange={(e) => setFCategory(e.target.value)}>
                      <option value="science">Khoa học / Giải thích</option>
                      <option value="history">Lịch sử / Khám phá</option>
                      <option value="technology">Công nghệ</option>
                      <option value="mystery">Bí ẩn / Địa lý</option>
                      <option value="culture">Văn hóa / Đời sống</option>
                    </Select>
                  </Field>
                  <Field label="Thời lượng & Cốt truyện">
                    <Select value={fDurationChoice} onChange={(e) => setFDurationChoice(e.target.value)}>
                      <option value="auto">Tự động theo nội dung (Auto)</option>
                      <option value="60">60s · Nhanh (Shorts)</option>
                      <option value="120">120s · Kể chuyện sâu (2 phút)</option>
                      <option value="180">180s · Khoa học / Lịch sử (3 phút)</option>
                      <option value="300">300s · Tài liệu dài (5 phút)</option>
                    </Select>
                  </Field>
                  <Field label="URL tham khảo" hint="Không bắt buộc">
                    <TextInput value={fRef} onChange={(e) => setFRef(e.target.value)} placeholder="https://..." />
                  </Field>
                </div>
                {fEngine === 'sketchbook_2d' ? (
                  <div className="grid grid-cols-2 items-end gap-3 rounded-lg border border-edge bg-raised/50 p-2.5">
                    <Field label="Chất liệu vẽ">
                      <Select value={fPreset} onChange={(e) => setFPreset(e.target.value as SketchPreset)}>
                        <option value="colored_pencil">Chì màu & Mực nước</option>
                        <option value="graphite_pencil">Chì than đen trắng</option>
                        <option value="inked_cartoon">Truyện tranh 2D</option>
                      </Select>
                    </Field>
                    <label className="flex cursor-pointer items-center gap-2 pb-1.5 text-xs text-ink">
                      <input
                        type="checkbox"
                        checked={fVeoHook}
                        onChange={(e) => setFVeoHook(e.target.checked)}
                        className="size-4 accent-accent"
                      />
                      <span>+Veo Hook (10cr)</span>
                    </label>
                  </div>
                ) : null}
                <Button type="submit" variant="primary" disabled={saving}>
                  {saving ? 'Đang lưu...' : 'Lưu vào Sổ'}
                </Button>
              </form>
            </Card>
          ) : null}

          {loading ? (
            <SkeletonCard />
          ) : stories.length === 0 ? (
            <EmptyState
              lead="Sổ Chuyện đang trống"
              detail="Thêm chuyện thủ công hoặc bấm “Nạp gợi ý từ Radar AI” để có sẵn ý tưởng."
              frameLabel="SỔ"
            />
          ) : (
            <div className="space-y-3">
              {stories.map((s) => {
                const st = STORY_STATUS[s.status] ?? STORY_STATUS.queued
                const active = project?.id === s.project_id && s.project_id != null
                return (
                  <div
                    key={s.id}
                    className={`rounded-xl border bg-panel p-4 ${active ? 'border-accent/60' : 'border-edge'}`}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <div className="truncate text-sm font-medium text-ink" title={s.title}>
                          {s.title}
                        </div>
                        {s.premise ? <p className="mt-1 line-clamp-2 text-xs text-ink-dim">{s.premise}</p> : null}
                      </div>
                      <Badge tone={st.tone}>{st.label}</Badge>
                    </div>
                    <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                      <Badge tone={s.engine_style === 'sketchbook_2d' ? 'emerald' : s.engine_style === 'explainer_3d' ? 'violet' : 'amber'}>
                        {ENGINE_LABEL[s.engine_style] ?? s.engine_style}
                      </Badge>
                      {s.engine_style === 'sketchbook_2d' && typeof s.notes_json?.sketch_preset === 'string' ? (
                        <Badge tone="neutral">
                          {SKETCH_PRESET_LABEL[s.notes_json.sketch_preset as SketchPreset] ?? s.notes_json.sketch_preset}
                        </Badge>
                      ) : null}
                      {s.notes_json?.use_veo_hook ? <Badge tone="amber">+Veo Hook (10cr)</Badge> : null}
                      <Badge tone="neutral">{LANG_LABEL[s.language] ?? s.language}</Badge>
                      <Badge tone="neutral">{s.aspect_ratio}</Badge>
                      {s.last_score != null ? (
                        <Badge tone={s.last_score >= 8 ? 'emerald' : 'red'}>Điểm {s.last_score}/10</Badge>
                      ) : null}
                    </div>
                    <div className="mt-3 flex items-center gap-2">
                      <Button
                        variant="primary"
                        size="lg"
                        className="flex-1"
                        disabled={startingId !== null || s.status === 'in_progress'}
                        onClick={() => void handleStart(s)}
                      >
                        {startingId === s.id ? 'Đang khởi động...' : '▶ Start'}
                      </Button>
                      {s.project_id ? (
                        <Button variant="ghost" size="lg" onClick={() => void handleOpen(s)}>
                          Xem
                        </Button>
                      ) : null}
                      <Button variant="quiet" size="lg" onClick={() => void handleDelete(s)} title="Xóa khỏi Sổ">
                        ✕
                      </Button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </section>

        {/* RIGHT: Stepper + Gatekeeper + Review */}
        <section className="space-y-4">
          {!project ? (
            <EmptyState
              lead="Chưa có chuyện nào đang chạy"
              detail="Chọn một chuyện trong Sổ và bấm ▶ Start. Tiến độ 7 chặng sẽ hiện ở đây."
              frameLabel="7 CHẶNG"
            />
          ) : (
            <>
              <Card>
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-ink">{project.title}</div>
                    <div className="mt-0.5 text-xs text-ink-mute">
                      Dự án #{project.id} · {STATUS_LABEL[project.status] ?? project.status}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {voiceMeanDb != null ? (
                      <Badge tone="emerald">Giọng đọc {voiceMeanDb.toFixed(1)} dB</Badge>
                    ) : null}
                    <Badge tone={project.status === 'failed' || project.status === 'rejected' ? 'red' : project.status === 'approved' ? 'emerald' : 'violet'}>
                      {STATUS_LABEL[project.status] ?? project.status}
                    </Badge>
                  </div>
                </div>
                <ProgressBar
                  value={Math.round(project.progress ?? 0)}
                  tone={project.status === 'failed' ? 'neg' : project.status === 'approved' ? 'ok' : 'accent'}
                />
                <ol className="mt-4 space-y-2">
                  {STAGES.map((s, i) => {
                    const info = stages[i]
                    const dot =
                      info.state === 'done'
                        ? 'bg-pos text-deep'
                        : info.state === 'running'
                          ? 'animate-pulse bg-accent text-deep'
                          : info.state === 'failed'
                            ? 'bg-neg text-deep'
                            : 'bg-raised text-ink-mute'
                    return (
                      <li key={s.n} className="flex items-start gap-3">
                        <span className={`mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full font-mono text-xs ${dot}`}>
                          {info.state === 'done' ? '✓' : s.n}
                        </span>
                        <div className="min-w-0">
                          <div className={`text-sm ${info.state === 'pending' ? 'text-ink-mute' : 'text-ink'}`}>{s.name}</div>
                          {info.note ? <div className="text-xs text-ink-mute">{info.note}</div> : null}
                        </div>
                      </li>
                    )
                  })}
                </ol>
                {project.error ? (
                  <p className="mt-3 rounded-lg border border-neg/30 bg-neg/10 p-2.5 text-xs text-neg">{project.error}</p>
                ) : null}
                {pacingInfo.plan || pacingInfo.arc ? (
                  <div className="mt-4 rounded-lg border border-edge bg-raised/50 p-3 text-xs">
                    <div className="mb-1 flex flex-wrap items-center gap-2 font-medium text-ink">
                      <span>Cấu trúc cốt truyện 5 hồi</span>
                      {pacingInfo.plan?.depth_tier ? (
                        <Badge tone="violet">
                          {pacingInfo.plan.depth_tier} · {pacingInfo.plan.target_duration_s ?? '—'}s
                        </Badge>
                      ) : null}
                    </div>
                    {pacingInfo.arc ? <p className="text-ink-dim">{pacingInfo.arc}</p> : null}
                    {pacingInfo.plan?.rationale ? (
                      <p className="mt-1 text-[11px] text-ink-mute">{pacingInfo.plan.rationale}</p>
                    ) : null}
                  </div>
                ) : null}
                {researchSources.length > 0 ? (
                  <div className="mt-4 rounded-lg border border-edge bg-raised/50 p-3">
                    <div className="mb-1.5 text-xs font-medium text-ink">Nguồn kiểm chứng ({researchSources.length})</div>
                    <ul className="space-y-1 text-xs text-ink-dim">
                      {researchSources.map((src, idx) => (
                        <li key={idx} className="truncate">
                          {src.url ? (
                            <a href={src.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                              {src.title || src.url}
                            </a>
                          ) : (
                            <span>{src.title || src.snippet}</span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </Card>

              <Card>
                <h3 className="mb-3 text-sm font-medium text-ink">Cổng Gác · Lão Canh Mũi</h3>
                {gate.rounds.length === 0 ? (
                  <p className="text-xs text-ink-mute">Chưa có vòng chấm điểm nào.</p>
                ) : (
                  <ul className="space-y-2.5">
                    {gate.rounds.map((r, i) => {
                      const pass = r.stamp ? r.stamp.toUpperCase().includes('ĐẠT') : (r.score ?? 0) >= 8
                      const reasons = Array.isArray(r.reasons) ? r.reasons : r.reasons ? [r.reasons] : []
                      return (
                        <li key={i} className="rounded-lg border border-edge bg-raised/60 p-3">
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-sm text-ink">
                              Vòng {r.round ?? i + 1} ·{' '}
                              <span className="font-mono tabular-nums">{r.score ?? '—'}/10</span>
                            </span>
                            <span
                              className={`rounded-md border-2 px-2.5 py-0.5 text-xs font-bold tracking-wide -rotate-3 ${
                                pass ? 'border-pos text-pos' : 'border-neg text-neg'
                              }`}
                            >
                              {pass ? 'ĐẠT ≥ 8/10' : 'TRẢ VỀ'}
                            </span>
                          </div>
                          {reasons.length ? (
                            <ul className="mt-2 list-disc space-y-0.5 pl-4 text-xs text-ink-dim">
                              {reasons.map((reason, j) => (
                                <li key={j}>{reason}</li>
                              ))}
                            </ul>
                          ) : null}
                        </li>
                      )
                    })}
                  </ul>
                )}
                {gate.final != null ? (
                  <p className="mt-3 text-xs text-ink-dim">
                    Điểm cuối: <span className="font-mono font-medium text-ink">{gate.final}/10</span>
                  </p>
                ) : null}
              </Card>

              {trace.length > 0 ? (
                <Card>
                  <h3 className="mb-2 text-sm font-medium text-ink">Nhật ký Đội</h3>
                  <ul className="max-h-48 space-y-1 overflow-y-auto font-mono text-[11px] text-ink-dim">
                    {trace.map((t, i) => (
                      <li key={i}>
                        <span className="text-ink-mute">{t.ts ?? ''}</span> [{t.stage}] {t.name} · {t.status}
                        {t.note ? ` — ${t.note}` : ''}
                      </li>
                    ))}
                  </ul>
                </Card>
              ) : null}

              <Card>
                <h3 className="mb-3 text-sm font-medium text-ink">③ Xem & Duyệt</h3>
                {project.media_url ? (
                  <video
                    key={project.media_url}
                    src={project.media_url}
                    controls
                    className="mx-auto max-h-[480px] w-full rounded-lg bg-deep"
                    poster={project.thumbnail_url ?? undefined}
                  />
                ) : (
                  <p className="rounded-lg border border-dashed border-edge p-6 text-center text-xs text-ink-mute">
                    Video sẽ hiện ở đây khi Đội hoàn tất.
                  </p>
                )}
                {socialEntries.length > 0 ? (
                  <div className="mt-4 space-y-2">
                    <div className="text-xs font-medium text-ink-dim">Gói đăng mạng xã hội</div>
                    {socialEntries.map(([platform, meta]) => (
                      <div key={platform} className="rounded-lg border border-edge bg-raised/60 p-3 text-xs">
                        <div className="mb-1 font-medium text-ink uppercase">{platform}</div>
                        <div className="text-ink">{meta?.title}</div>
                        <p className="mt-1 whitespace-pre-wrap text-ink-dim">{meta?.caption}</p>
                        {meta?.hashtags?.length ? (
                          <p className="mt-1 text-accent">{meta.hashtags.map((h) => (h.startsWith('#') ? h : `#${h}`)).join(' ')}</p>
                        ) : null}
                      </div>
                    ))}
                  </div>
                ) : null}
                <div className="mt-4 flex flex-wrap gap-2">
                  <Button variant="success" disabled={!canReview || busyAction} onClick={() => void handleApprove()}>
                    Duyệt
                  </Button>
                  <Button variant="danger" disabled={!canReview || busyAction} onClick={() => void handleReject()}>
                    Từ chối
                  </Button>
                  {project.media_url ? (
                    <a href={project.media_url} download>
                      <Button variant="ghost" type="button">
                        Tải MP4
                      </Button>
                    </a>
                  ) : null}
                </div>
              </Card>
            </>
          )}
        </section>
      </div>
    </PageShell>
  )
}
