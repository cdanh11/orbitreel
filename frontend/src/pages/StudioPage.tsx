import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  IconCheck,
  IconExternal,
  IconFilm,
  IconFolder,
  IconGlobe,
  IconInbox,
  IconLayers,
  IconRadar,
  IconRefresh,
  IconSearch,
  IconShield,
  IconSparkles,
  IconTrash,
  IconUpload,
  IconX,
} from '../components/Icons'
import { PageShell } from '../components/PageShell'
import { StatusDot } from '../components/StatusDot'
import { useStealth } from '../components/StealthContext'
import { useToast } from '../components/ToastProvider'
import { SocialPackageCard } from '../components/studio/SocialPackageCard'
import { ReviewQueuePanel } from '../components/studio/ReviewQueuePanel'
import { ExperimentBuilderPanel } from '../components/studio/ExperimentBuilderPanel'
import {
  Badge,
  Button,
  Field,
  ProgressBar,
  Select,
  SkeletonCard,
  TextInput,
  Toggle,
  type BadgeTone,
} from '../components/ui'
import {
  approveProject,
  createAIStoryProject,
  createExplainer3DProject,
  createLocalizedBatch,
  createPhysicsASMRProject,
  createProject,
  createRandomHealingProject,
  deleteProject,
  downloadProjectExportBundle,
  getExplainerRadar,
  getExplainerStatus,
  getFlowStatus,
  getProject,
  listChannels,
  listEditorialAudits,
  listExplainerStyles,
  listProjects,
  patchProjectScript,
  regenerateProjectThumbnail,
  rejectProject,
  runProject,
  scanInboxProjects,
  uploadSceneAsset,
  type AIArchetype,
  type ApprovalMode,
  type BenchmarkVideoIdea,
  type Channel,
  type CheckStatus,
  type EditorialAuditItem,
  type ExplainerEngineStatus,
  type ExplainerStyleInfo,
  type FlowStatus,
  type PhysicsASMRMode,
  type ProductionProject,
  type ProjectScene,
} from '../lib/api'
import { formatDateTime } from '../lib/format'

export { SocialPackageTabs } from '../components/studio/SocialPackageCard'

const STATUS_DOT: Record<string, CheckStatus> = {
  draft: 'warn',
  analyzing: 'warn',
  scripting: 'warn',
  awaiting_script_approval: 'warn',
  sourcing: 'warn',
  rendering: 'warn',
  qa_checking: 'warn',
  awaiting_review: 'warn',
  approved: 'ok',
  rejected: 'fail',
  failed: 'fail',
}

const STATUS_LABELS: Record<string, string> = {
  draft: 'Nháp',
  analyzing: 'Đang phân tích',
  scripting: 'Đang viết kịch bản',
  awaiting_script_approval: 'Chờ duyệt kịch bản',
  sourcing: 'Đang tìm tư liệu',
  rendering: 'Đang render video',
  qa_checking: 'Đang kiểm tra QA',
  awaiting_review: 'Chờ duyệt video',
  approved: 'Đã duyệt',
  rejected: 'Đã từ chối',
  failed: 'Thất bại',
}

const ACTIVE_STATUSES = new Set([
  'analyzing',
  'scripting',
  'sourcing',
  'rendering',
  'qa_checking',
])

type CreationTab =
  | 'product'
  | 'physics_asmr'
  | 'ai_story'
  | 'explainer_3d'
  | 'healing'
  | 'inbox'
  | 'multimarket'
  | 'longform'
type InspectorTab = 'preview' | 'storyboard' | 'analysis'

function typeBadge(contentType: string): { label: string; tone: BadgeTone } {
  if (contentType === 'physics_asmr') return { label: '2D ASMR', tone: 'emerald' }
  if (contentType === 'ai_visual_story') return { label: 'AI Story', tone: 'violet' }
  if (contentType === 'explainer_3d') return { label: 'Explainer 3D', tone: 'violet' }
  if (contentType === 'healing_random') return { label: 'Healing', tone: 'emerald' }
  if (contentType === 'trend_video') return { label: 'Trend', tone: 'violet' }
  if (contentType === 'longform_video') return { label: 'Long 16:9', tone: 'violet' }
  return { label: 'Sản phẩm', tone: 'amber' }
}

export function StudioPage() {
  const toast = useToast()
  const { maskChannel } = useStealth()
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedId = Number(searchParams.get('id') || 0)

  const [channels, setChannels] = useState<Channel[]>([])
  const [projects, setProjects] = useState<ProductionProject[]>([])
  const [audits, setAudits] = useState<EditorialAuditItem[]>([])
  const [selected, setSelected] = useState<ProductionProject | null>(null)
  const [loading, setLoading] = useState(true)

  // Creation drawer/bar state
  const [creationTab, setCreationTab] = useState<CreationTab>('physics_asmr')
  const [drawerOpen, setDrawerOpen] = useState(true)
  const [showLegacyTabs, setShowLegacyTabs] = useState(false)

  // Multi-market & Long-form state
  const [batchTopic, setBatchTopic] = useState('')
  const [batchSummary, setBatchSummary] = useState('')
  const [batchFormat, setBatchFormat] = useState<'shorts' | 'longform' | 'hybrid'>('shorts')
  const [batchChannelIds, setBatchChannelIds] = useState<number[]>([])
  const [creatingBatch, setCreatingBatch] = useState(false)

  // Product-to-Video state
  const [files, setFiles] = useState<File[]>([])
  const [channelId, setChannelId] = useState<number>(0)
  const [productName, setProductName] = useState('')
  const [price, setPrice] = useState('')
  const [highlights, setHighlights] = useState('')
  const [productUrl, setProductUrl] = useState('')
  const [aspectRatio, setAspectRatio] = useState<'9:16' | '16:9' | '1:1'>('9:16')
  const [language, setLanguage] = useState<'vi' | 'en'>('vi')
  const [approvalMode, setApprovalMode] = useState<ApprovalMode>('review_output')
  const [creatingProduct, setCreatingProduct] = useState(false)

  // Healing state
  const [healingChannelId, setHealingChannelId] = useState<number>(0)
  const [healingRatio, setHealingRatio] = useState<'9:16' | '16:9' | '1:1'>('9:16')
  const [healingLanguage, setHealingLanguage] = useState<'vi' | 'en'>('vi')
  const [healingDuration, setHealingDuration] = useState<number>(28)
  const [healingVoice, setHealingVoice] = useState<boolean>(false)
  const [creatingHealing, setCreatingHealing] = useState(false)

  // 2D Physics ASMR state
  const [asmrChannelId, setAsmrChannelId] = useState<number>(0)
  const [asmrMode, setAsmrMode] = useState<PhysicsASMRMode>('ball_multiply')
  const [asmrMapVariant, setAsmrMapVariant] = useState<string>('auto')
  const [asmrMelody, setAsmrMelody] = useState<string>('auto')
  const [asmrDuration, setAsmrDuration] = useState<number>(30)
  const [asmrTargetCount, setAsmrTargetCount] = useState<number>(1024)
  const [creatingAsmr, setCreatingAsmr] = useState(false)

  // Phase 5D AI Visual Story state
  const [aiChannelId, setAiChannelId] = useState<number>(0)
  const [aiTopic, setAiTopic] = useState('')
  const [aiArchetype, setAiArchetype] = useState<AIArchetype>('auto')
  const [aiDuration, setAiDuration] = useState<number>(35)
  const [aiUseFlow, setAiUseFlow] = useState<boolean>(true)
  const [aiVoiceEnabled, setAiVoiceEnabled] = useState<boolean>(true)
  const [creatingAiStory, setCreatingAiStory] = useState(false)
  const [flowStatus, setFlowStatus] = useState<FlowStatus | null>(null)

  // Explainer 3D ($0) state
  const [explainerChannelId, setExplainerChannelId] = useState<number>(0)
  const [explainerAspectRatio, setExplainerAspectRatio] = useState<'16:9' | '9:16'>('16:9')
  const [explainerDuration, setExplainerDuration] = useState<number>(90)
  const [explainerLanguage, setExplainerLanguage] = useState<'en' | 'ja' | 'vi'>('en')
  const [explainerVoiceEnabled, setExplainerVoiceEnabled] = useState<boolean>(true)
  const [explainerStyleSlug, setExplainerStyleSlug] = useState<string>('auto')
  const [explainerStyleQuery, setExplainerStyleQuery] = useState<string>('')
  const [explainerPriorityOnly, setExplainerPriorityOnly] = useState<boolean>(false)
  const [explainerTopic, setExplainerTopic] = useState<string>('')
  const [explainerReferenceUrl, setExplainerReferenceUrl] = useState<string>('')
  const [explainerStatus, setExplainerStatus] = useState<ExplainerEngineStatus | null>(null)
  const [explainerStyles, setExplainerStyles] = useState<ExplainerStyleInfo[]>([])
  const [explainerMetaLoading, setExplainerMetaLoading] = useState(false)
  const [explainerMetaLoaded, setExplainerMetaLoaded] = useState(false)
  const [explainerRadar, setExplainerRadar] = useState<BenchmarkVideoIdea[]>([])
  const [explainerRadarOpen, setExplainerRadarOpen] = useState(false)
  const [explainerRadarLoading, setExplainerRadarLoading] = useState(false)
  const [explainerRadarLoaded, setExplainerRadarLoaded] = useState(false)
  const [creatingExplainer, setCreatingExplainer] = useState(false)

  // Inbox scan state
  const [inboxChannelId, setInboxChannelId] = useState<number>(0)
  const [inboxAutoRun, setInboxAutoRun] = useState(true)
  const [scanningInbox, setScanningInbox] = useState(false)

  // Inspector state
  const [tab, setTab] = useState<InspectorTab>('preview')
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

  const syncSelected = useCallback((project: ProductionProject) => {
    setSelected(project)
    setDraftTitle(project.title)
    setDraftScenes(project.scenes ?? [])
    setThumbHeadline(project.social_package?.youtube?.thumbnail_text || project.title || '')
    setThumbBadge('')
  }, [])

  const loadData = useCallback(async () => {
    try {
      const [ch, pr, auRes, flowRes] = await Promise.all([
        listChannels(),
        listProjects(),
        listEditorialAudits({ limit: 50 }).catch(() => [] as EditorialAuditItem[]),
        getFlowStatus().catch(() => null),
      ])
      setChannels(ch)
      setProjects(pr)
      setAudits(auRes)
      setFlowStatus(flowRes)
      if (ch.length > 0) {
        const activeCh = ch.filter((c) => c.active)
        const preferred = activeCh[0] ?? ch[0]
        const b1Channel =
          ch.find((c) => c.fleet_code?.toUpperCase() === 'B1') ??
          ch.find((c) => c.market_region?.toUpperCase() === 'US') ??
          preferred
        setChannelId((prev) => prev || preferred.id)
        setAsmrChannelId((prev) => prev || preferred.id)
        setAiChannelId((prev) => prev || preferred.id)
        setExplainerChannelId((prev) => prev || b1Channel.id)
        setBatchChannelIds((prev) =>
          prev.length > 0 ? prev : activeCh.map((c) => c.id),
        )
      }
      const targetId =
        requestedId && pr.some((p) => p.id === requestedId)
          ? requestedId
          : selected?.id && pr.some((p) => p.id === selected.id)
            ? selected.id
            : pr[0]?.id
      if (targetId) {
        const detail = await getProject(targetId)
        syncSelected(detail)
        setTab(requestedId ? 'storyboard' : detail.media_url ? 'preview' : 'storyboard')
      }
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }, [requestedId, selected?.id, syncSelected, toast])

  useEffect(() => {
    void loadData()
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const loadExplainerMeta = useCallback(async () => {
    if (explainerMetaLoaded || explainerMetaLoading) return
    setExplainerMetaLoading(true)
    try {
      const [statusRes, stylesRes] = await Promise.all([
        getExplainerStatus().catch(() => null),
        listExplainerStyles().catch(() => [] as ExplainerStyleInfo[]),
      ])
      setExplainerStatus(statusRes)
      setExplainerStyles(Array.isArray(stylesRes) ? stylesRes : [])
      setExplainerMetaLoaded(true)
    } finally {
      setExplainerMetaLoading(false)
    }
  }, [explainerMetaLoaded, explainerMetaLoading])

  // Handle ?id= query changes while mounted
  useEffect(() => {
    if (!requestedId || selected?.id === requestedId) return
    getProject(requestedId)
      .then((detail) => {
        syncSelected(detail)
        setTab('storyboard')
      })
      .catch(() => {
        // ignore invalid id
      })
  }, [requestedId, selected?.id, syncSelected])

  const hasRunning =
    projects.some((p) => ACTIVE_STATUSES.has(p.status)) ||
    (selected !== null && ACTIVE_STATUSES.has(selected.status))

  useEffect(() => {
    if (!hasRunning) return
    const timer = window.setInterval(async () => {
      try {
        const latest = await listProjects()
        setProjects(latest)
        if (selected) {
          const updated = await getProject(selected.id)
          setSelected(updated)
          if (!ACTIVE_STATUSES.has(updated.status)) {
            setDraftTitle(updated.title)
            setDraftScenes(updated.scenes ?? [])
            if (updated.media_url) setTab('preview')
          }
        }
      } catch {
        // Retry next tick
      }
    }, 2200)
    return () => window.clearInterval(timer)
  }, [hasRunning, selected])

  const handleSelectProject = async (projectId: number) => {
    try {
      const detail = await getProject(projectId)
      syncSelected(detail)
      setSearchParams({ id: String(projectId) }, { replace: true })
      setTab(detail.media_url ? 'preview' : 'storyboard')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleCreateProduct = async (e: React.FormEvent) => {
    e.preventDefault()
    if (files.length === 0 && !productUrl.trim()) {
      toast.error('Vui lòng chọn 1–10 ảnh sản phẩm hoặc nhập link sản phẩm.')
      return
    }
    if (files.length > 10) {
      toast.error('Tối đa 10 ảnh sản phẩm cho mỗi dự án.')
      return
    }
    setCreatingProduct(true)
    try {
      const formData = new FormData()
      if (channelId) formData.append('channel_id', String(channelId))
      formData.append('title', productName.trim() || 'Video sản phẩm')
      formData.append('product_name', productName.trim())
      formData.append('price', price.trim())
      formData.append('highlights', highlights.trim())
      formData.append('product_url', productUrl.trim())
      formData.append('aspect_ratio', aspectRatio)
      formData.append('language', language)
      formData.append('approval_mode', approvalMode)
      formData.append('auto_run', 'true')
      files.forEach((f) => formData.append('files', f))

      const created = await createProject(formData)
      setProjects((prev) => [created, ...prev])
      syncSelected(created)
      setTab('analysis')
      setFiles([])
      setProductName('')
      setPrice('')
      setHighlights('')
      setProductUrl('')
      toast.success(`Đã tạo dự án #${created.id} và đưa vào hàng đợi AI Studio`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreatingProduct(false)
    }
  }

  const handleCreateHealing = async () => {
    setCreatingHealing(true)
    try {
      const created = await createRandomHealingProject({
        channel_id: healingChannelId || null,
        aspect_ratio: healingRatio,
        language: healingLanguage,
        voice_enabled: healingVoice,
        duration_s: healingDuration,
        auto_run: true,
      })
      setProjects((prev) => [created, ...prev])
      syncSelected(created)
      setTab('storyboard')
      toast.success(`Đã khởi tạo video Healing #${created.id}`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreatingHealing(false)
    }
  }

  const activeChannels = channels.filter((c) => c.active)
  const selectableChannels = activeChannels.length > 0 ? activeChannels : channels

  const handleCreateAsmr = async () => {
    setCreatingAsmr(true)
    try {
      const resolvedCid = asmrChannelId || selectableChannels[0]?.id || channelId
      const targetCh = channels.find((c) => c.id === resolvedCid)
      const created = await createPhysicsASMRProject({
        channel_id: resolvedCid || null,
        mode: asmrMode,
        aspect_ratio: '9:16',
        language: (targetCh?.language as 'vi' | 'en' | 'ja') || 'en',
        duration_s: asmrDuration,
        fps: 60,
        target_count: asmrTargetCount,
        map_variant: asmrMode === 'ball_multiply' ? asmrMapVariant : 'auto',
        melody: asmrMelody,
        auto_run: true,
      })
      setProjects((prev) => [created, ...prev])
      syncSelected(created)
      setTab('preview')
      toast.success(`Đã khởi tạo 2D Physics ASMR #${created.id} (60 FPS)`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreatingAsmr(false)
    }
  }

  const handleCreateAiStory = async () => {
    setCreatingAiStory(true)
    try {
      const resolvedCid = aiChannelId || selectableChannels[0]?.id || channelId
      const targetCh = channels.find((c) => c.id === resolvedCid)
      const created = await createAIStoryProject({
        channel_id: resolvedCid || null,
        topic: aiTopic.trim(),
        archetype: aiArchetype,
        language: (targetCh?.language as 'vi' | 'en' | 'ja') || 'en',
        duration_s: aiDuration,
        voice_enabled: aiVoiceEnabled,
        use_flow: aiUseFlow,
        auto_run: true,
      })
      setProjects((prev) => [created, ...prev])
      syncSelected(created)
      setAiTopic('')
      setTab('preview')
      toast.success(`Đã khởi tạo AI Story #${created.id}`)
      getFlowStatus().then(setFlowStatus).catch(() => {})
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreatingAiStory(false)
    }
  }

  const handleFetchExplainerRadar = async () => {
    setExplainerRadarLoading(true)
    try {
      const ideas = await getExplainerRadar(12)
      setExplainerRadar(Array.isArray(ideas) ? ideas : [])
      setExplainerRadarLoaded(true)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setExplainerRadarLoading(false)
    }
  }

  const handleToggleExplainerRadar = () => {
    const next = !explainerRadarOpen
    setExplainerRadarOpen(next)
    if (next && !explainerRadarLoaded && !explainerRadarLoading) {
      void handleFetchExplainerRadar()
    }
  }

  const handleApplyRadarIdea = (idea: BenchmarkVideoIdea) => {
    setExplainerTopic(idea.title)
    setExplainerReferenceUrl(idea.url)
    if (idea.style_slug) {
      setExplainerStyleSlug(idea.style_slug)
    }
    toast.info(`Đã điền chủ đề & style "${idea.style_slug || 'auto'}" từ ${idea.channel_name}`)
  }

  const handleCreateExplainer3D = async () => {
    setCreatingExplainer(true)
    try {
      const resolvedCid = explainerChannelId || selectableChannels[0]?.id || channelId
      const clampedDuration = Math.max(20, Math.min(240, Number(explainerDuration) || 90))
      const created = await createExplainer3DProject({
        channel_id: resolvedCid || null,
        topic: explainerTopic.trim(),
        style_slug: explainerStyleSlug || 'auto',
        reference_url: explainerReferenceUrl.trim(),
        aspect_ratio: explainerAspectRatio,
        duration_s: clampedDuration,
        language: explainerLanguage,
        voice_enabled: explainerVoiceEnabled,
        fps: 30,
        approval_mode: 'review_output',
        auto_run: true,
      })
      setProjects((prev) => [created, ...prev])
      syncSelected(created)
      setExplainerTopic('')
      setExplainerReferenceUrl('')
      setTab('preview')
      toast.success(`Đã khởi tạo Explainer 3D #${created.id} ($0 credit)`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreatingExplainer(false)
    }
  }

  const handleScanInbox = async () => {
    setScanningInbox(true)
    try {
      const res = await scanInboxProjects({
        channel_id: inboxChannelId || channelId || undefined,
        auto_run: inboxAutoRun,
      })
      if (res.projects.length > 0) {
        setProjects((prev) => [...res.projects, ...prev])
        syncSelected(res.projects[0])
      }
      toast.success(`Đã quét inbox/: nhập ${res.imported} dự án, bỏ qua ${res.skipped}.`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setScanningInbox(false)
    }
  }

  const toggleBatchChannel = (id: number) => {
    setBatchChannelIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    )
  }

  const handleCreateBatch = async (e: React.FormEvent, forcedFormat?: 'shorts' | 'longform') => {
    e.preventDefault()
    if (!batchTopic.trim()) {
      toast.error('Vui lòng nhập chủ đề gốc để AI bản địa hoá.')
      return
    }
    const targetChannels =
      batchChannelIds.length > 0
        ? batchChannelIds
        : channels.slice(0, 1).map((c) => c.id)
    if (targetChannels.length === 0) {
      toast.error('Chưa có kênh nào khả dụng.')
      return
    }
    setCreatingBatch(true)
    try {
      const formatToSend = forcedFormat ?? batchFormat
      const raw = await createLocalizedBatch({
        master_topic: batchTopic.trim(),
        topic_summary: batchSummary.trim(),
        channel_ids: targetChannels,
        target_format: formatToSend,
        auto_run: true,
      })
      const createdList = Array.isArray(raw) ? raw : raw.projects ?? []
      if (createdList.length > 0) {
        setProjects((prev) => [...createdList, ...prev])
        syncSelected(createdList[0])
        setTab('storyboard')
      }
      setBatchTopic('')
      setBatchSummary('')
      toast.success(
        `Đã khởi tạo ${createdList.length} dự án ${
          formatToSend === 'longform' ? 'Video dài 16:9' : 'Đa thị trường (US/JP/VN)'
        }`,
      )
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreatingBatch(false)
    }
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
      syncSelected(updated)
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      toast.success('Đã lưu kịch bản & storyboard')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setSavingScript(false)
    }
  }

  const handleRun = async (resumeAfterScript = false) => {
    if (!selected) return
    setActionBusy(true)
    try {
      const updated = await runProject(selected.id, resumeAfterScript)
      syncSelected(updated)
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      toast.info(`Đã đưa dự án #${updated.id} vào hàng đợi xử lý`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setActionBusy(false)
    }
  }

  const handleUploadSceneAsset = async (sceneId: number, file: File) => {
    if (!selected) return
    setUploadingSceneId(sceneId)
    try {
      const updated = await uploadSceneAsset(selected.id, sceneId, file)
      syncSelected(updated)
      toast.success('Đã tải tư liệu / clip AI cho cảnh')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setUploadingSceneId(null)
    }
  }

  const handleApprove = async () => {
    if (!selected) return
    setActionBusy(true)
    try {
      const updated = await approveProject(selected.id)
      syncSelected(updated)
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      toast.success(`Đã duyệt video #${updated.id}`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setActionBusy(false)
    }
  }

  const handleReject = async () => {
    if (!selected) return
    setActionBusy(true)
    try {
      const updated = await rejectProject(selected.id, 'Từ chối từ giao diện Studio')
      syncSelected(updated)
      setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
      toast.info(`Đã từ chối dự án #${updated.id}`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setActionBusy(false)
    }
  }

  const handleDelete = async (project: ProductionProject) => {
    if (!window.confirm(`Xoá dự án #${project.id} "${project.title}"?`)) return
    try {
      await deleteProject(project.id)
      const remaining = projects.filter((p) => p.id !== project.id)
      setProjects(remaining)
      toast.info(`Đã xoá dự án #${project.id}`)
      if (selected?.id === project.id) {
        if (remaining.length > 0) {
          const detail = await getProject(remaining[0].id)
          syncSelected(detail)
        } else {
          setSelected(null)
        }
      }
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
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
      const bust = Date.now()
      setThumbBust(bust)
      setSelected((prev) =>
        prev ? { ...prev, thumbnail_url: res.thumbnail_url || prev.thumbnail_url } : prev,
      )
      setProjects((prev) =>
        prev.map((p) =>
          p.id === selected.id
            ? { ...p, thumbnail_url: res.thumbnail_url || p.thumbnail_url }
            : p,
        ),
      )
      toast.success('Đã tạo lại Thumbnail CTR chất lượng cao')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setThumbBusy(false)
    }
  }

  const handleExportBundle = async () => {
    if (!selected) return
    setExportBusy(true)
    try {
      const filename = await downloadProjectExportBundle(selected.id)
      toast.success(`Đã tải gói xuất bản ${filename}`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setExportBusy(false)
    }
  }

  return (
    <PageShell
      title="Xưởng sản xuất & Hàng chờ duyệt"
      badge={<Badge tone="emerald">Cockpit Studio · 10–15p/ngày</Badge>}
      subtitle="Hàng chờ duyệt Admin (Approve/Reject), Research Brain 3-Pillar & Xưởng 2D Physics ASMR / Explainer 3D"
      actions={
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setDrawerOpen((v) => !v)}
          >
            {drawerOpen ? 'Thu gọn thanh tạo mới' : 'Mở thanh tạo mới'}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setShowLegacyTabs((v) => !v)}
          >
            {showLegacyTabs ? 'Ẩn chế độ cũ' : 'Chế độ lưu trữ (Phase 6)'}
          </Button>
          {showLegacyTabs ? (
            <Button
              variant="subtle"
              size="sm"
              onClick={() => void handleScanInbox()}
              disabled={scanningInbox}
            >
              <IconInbox size={14} />
              <span>{scanningInbox ? 'Đang quét…' : 'Quét inbox/'}</span>
            </Button>
          ) : null}
        </div>
      }
    >
      {/* 10-15 min/day Admin Review Queue */}
      <ReviewQueuePanel
        projects={projects}
        onSelectProject={(p) => setSelected(p)}
        onUpdated={(updated) => {
          setProjects((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
          setSelected((prev) => (prev?.id === updated.id ? updated : prev))
        }}
        onNotify={(msg, tone) => {
          if (tone === 'error') toast.error(msg)
          else if (tone === 'info') toast.info(msg)
          else toast.success(msg)
        }}
      />

      {/* 3-Pillar Simulation Experiment Builder */}
      <ExperimentBuilderPanel
        channels={channels}
        onPromoted={(proj) => {
          setProjects((prev) => [proj, ...prev])
          setSelected(proj)
        }}
        onNotify={(msg, tone) => {
          if (tone === 'error') toast.error(msg)
          else if (tone === 'info') toast.info(msg)
          else toast.success(msg)
        }}
      />

      {/* Focused Creation Bar */}
      {drawerOpen ? (
        <section className="mb-6 rounded-xl border border-edge bg-panel overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge bg-surface/60 px-4 py-2.5">
            <div className="flex flex-wrap gap-1.5">
              {(
                [
                  { key: 'physics_asmr', label: '2D Physics ASMR (60 FPS)', icon: <IconSparkles size={14} /> },
                  { key: 'ai_story', label: 'AI Story · Hỏi-Đáp · Roblox', icon: <IconFilm size={14} /> },
                  { key: 'explainer_3d', label: 'Explainer 3D ($0)', icon: <IconLayers size={14} /> },
                  ...(showLegacyTabs
                    ? ([
                        { key: 'product', label: 'Sản phẩm → Video', icon: <IconFilm size={14} /> },
                        { key: 'healing', label: 'Healing ngẫu nhiên', icon: <IconSparkles size={14} /> },
                        { key: 'multimarket', label: 'Đa thị trường (US/JP/VN)', icon: <IconGlobe size={14} /> },
                        { key: 'longform', label: 'Video dài 16:9 (3–5p)', icon: <IconFilm size={14} /> },
                        { key: 'inbox', label: 'Quét thư mục Inbox', icon: <IconInbox size={14} /> },
                      ] as const)
                    : []),
                ] as const
              ).map((t) => {
                const active = creationTab === t.key
                return (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => {
                      setCreationTab(t.key)
                      if (t.key === 'longform') setBatchFormat('longform')
                      else if (t.key === 'multimarket') setBatchFormat('shorts')
                      else if (t.key === 'explainer_3d') void loadExplainerMeta()
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs transition-colors ${
                      active
                        ? 'bg-accent font-medium text-deep'
                        : 'bg-raised text-ink-dim hover:text-ink'
                    }`}
                  >
                    {t.icon}
                    <span>{t.label}</span>
                  </button>
                )
              })}
            </div>
            <span className="text-xs text-ink-mute">
              {creationTab === 'product'
                ? '1–10 ảnh hoặc link sản phẩm · Gemini Vision + TTS + 5 MXH'
                : creationTab === 'physics_asmr'
                  ? 'Mô phỏng vật lý 2D 60 FPS + Nhạc cụ ASMR đồng bộ va chạm (Không bản quyền)'
                  : creationTab === 'ai_story'
                    ? 'Kịch bản 3 hồi mở · Google Flow Veo/Imagen + Vision Critic ≥80 + Edge-TTS + Foley'
                    : creationTab === 'explainer_3d'
                      ? '132+ style Three.js / WebGL / Canvas · Edge-TTS + BGM · $0 credit'
                      : creationTab === 'healing'
                    ? 'Zero-Input · Cảnh thiên nhiên + Nhạc an yên + Phụ đề thơ'
                    : creationTab === 'multimarket'
                      ? '1 chủ đề gốc → kịch bản bản địa hoá EN / JA / VI không trùng clip'
                      : creationTab === 'longform'
                        ? '12–16 phân cảnh 16:9 · 4 chương · Timestamp YouTube tự động'
                        : 'Tự động nhập thư mục con từ inbox/'}
            </span>
          </div>

          <div className="p-5">
            {creationTab === 'product' ? (
              <form onSubmit={(e) => void handleCreateProduct(e)} className="space-y-4">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <Field label="Tên sản phẩm / Tiêu đề">
                    <TextInput
                      value={productName}
                      onChange={(e) => setProductName(e.target.value)}
                      placeholder="VD: Máy pha cà phê mini cầm tay"
                    />
                  </Field>
                  <Field label="Giá / Khuyến mãi">
                    <TextInput
                      value={price}
                      onChange={(e) => setPrice(e.target.value)}
                      placeholder="VD: 399k giảm còn 249k"
                    />
                  </Field>
                  <Field label="Điểm nổi bật (brief)">
                    <TextInput
                      value={highlights}
                      onChange={(e) => setHighlights(e.target.value)}
                      placeholder="Nhỏ gọn, 20 bar, sạc USB-C..."
                    />
                  </Field>
                  <Field label="Link sản phẩm (tuỳ chọn)">
                    <TextInput
                      value={productUrl}
                      onChange={(e) => setProductUrl(e.target.value)}
                      placeholder="https://shopee.vn/..."
                    />
                  </Field>
                </div>

                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  <Field label="Kênh">
                    <Select
                      value={String(channelId)}
                      onChange={(e) => setChannelId(Number(e.target.value))}
                    >
                      {channels.map((c) => (
                        <option key={c.id} value={String(c.id)}>
                          {c.name}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="Khung hình">
                    <Select
                      value={aspectRatio}
                      onChange={(e) => setAspectRatio(e.target.value as '9:16' | '16:9' | '1:1')}
                    >
                      <option value="9:16">9:16 (Dọc)</option>
                      <option value="16:9">16:9 (Ngang)</option>
                      <option value="1:1">1:1 (Vuông)</option>
                    </Select>
                  </Field>
                  <Field label="Ngôn ngữ">
                    <Select
                      value={language}
                      onChange={(e) => setLanguage(e.target.value as 'vi' | 'en')}
                    >
                      <option value="vi">Tiếng Việt</option>
                      <option value="en">English</option>
                    </Select>
                  </Field>
                  <Field label="Chế độ duyệt">
                    <Select
                      value={approvalMode}
                      onChange={(e) => setApprovalMode(e.target.value as ApprovalMode)}
                    >
                      <option value="review_output">Duyệt video cuối</option>
                      <option value="review_script">Duyệt kịch bản trước</option>
                      <option value="full_auto">Tự động hoàn toàn</option>
                    </Select>
                  </Field>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-dashed border-edge bg-deep px-4 py-3">
                  <div className="flex items-center gap-3">
                    <input
                      id="studio-product-images"
                      type="file"
                      multiple
                      accept="image/png,image/jpeg,image/webp"
                      onChange={(e) => setFiles(Array.from(e.target.files ?? []).slice(0, 10))}
                      className="hidden"
                    />
                    <label
                      htmlFor="studio-product-images"
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-edge bg-panel px-3 py-1.5 text-xs font-medium text-accent hover:border-accent/60"
                    >
                      <IconUpload size={14} />
                      <span>Chọn 1–10 ảnh sản phẩm</span>
                    </label>
                    <span className="text-xs text-ink-mute">
                      {files.length > 0
                        ? `Đã chọn ${files.length} ảnh: ${files.map((f) => f.name).join(', ')}`
                        : 'Hỗ trợ PNG, JPG, WebP'}
                    </span>
                  </div>
                  <Button type="submit" variant="primary" disabled={creatingProduct}>
                    {creatingProduct ? 'Đang tải & khởi chạy…' : 'Tạo dự án & Render'}
                  </Button>
                </div>
              </form>
            ) : creationTab === 'physics_asmr' ? (
              <div className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Field label="Kênh đích (US / JP)">
                  <Select
                    value={String(asmrChannelId || selectableChannels[0]?.id || channelId)}
                    onChange={(e) => setAsmrChannelId(Number(e.target.value))}
                  >
                    {selectableChannels.map((c) => (
                      <option key={c.id} value={String(c.id)}>
                        {maskChannel(c.name, c.fleet_code)} ({(c.language || c.market_region || 'vi').toUpperCase()})
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Chế độ vật lý 2D (18 chế độ 5C-2)">
                  <Select
                    value={asmrMode}
                    onChange={(e) => setAsmrMode(e.target.value as PhysicsASMRMode)}
                  >
                    <option value="auto">Tự động luân phiên (18 chế độ)</option>
                    <optgroup label="Vật liệu, Phản ứng &amp; Máy Ép (5C-1 / 5C-2)">
                      <option value="hydraulic_press_2d">Máy Ép Thủy Lực 50 Tấn (5 Độ Mềm)</option>
                      <option value="five_elements_reactor">Lò Phản Ứng Ngũ Hành (Lửa/Nước/Băng/Sét/Đất)</option>
                      <option value="viscosity_race">Đua 6 Ống Độ Nhớt (Nước → Nhựa Đường)</option>
                      <option value="softness_ladder_0_100">Thang Độ Mềm 0%→100% (Kính vỡ vs Jelly)</option>
                      <option value="elements_honey_drop">6 Nguyên Tố Thả Bể Mật Ong (Lửa/Băng/Vàng)</option>
                    </optgroup>
                    <optgroup label="Hạt rơi, Cát &amp; Giao hưởng (5C-2)">
                      <option value="xylophone_bounce">Đàn Xylophone Nảy Nhịp Chuẩn MIDI</option>
                      <option value="gravity_sand">Cát Trọng Lực Neon 8 Tầng Sắc Màu</option>
                      <option value="domino_spiral">Xoắn Ốc 180 Domino Kích Nổ Lõi</option>
                      <option value="galton_board">Bảng Galton 1.024 Hạt (Đường Cong Chuẩn)</option>
                    </optgroup>
                    <optgroup label="Đấu trường &amp; Cuộc đua (5C-1)">
                      <option value="territory_war">Chiến Tranh Lãnh Thổ 4 Tháp Pháo Neon</option>
                      <option value="marble_race">Đua 6 Viên Bi Sắc Màu (5 Chặng Vượt Chướng Ngại)</option>
                    </optgroup>
                    <optgroup label="Core Kinh điển &amp; Nhân đôi v3">
                      <option value="ball_multiply">Nhân đôi bóng v3 (1 → 1.024 / 2.048 · 2 Map)</option>
                      <option value="plinko_maze">Bản đồ Plinko 2D (+ Golden 10x Jackpot)</option>
                      <option value="ring_escape">Bóng thoát 10 vòng xoay Neon</option>
                      <option value="growing_ball">Bóng phình to 0%→100% vỡ đấu trường</option>
                      <option value="ball_duel">Đấu bóng 2 màu (Cyan vs Gold)</option>
                      <option value="pendulum_wave">16 Con lắc Sóng pha đồng bộ</option>
                      <option value="block_breaker">Phá gạch Pixel-Art bí mật</option>
                    </optgroup>
                  </Select>
                </Field>
                <Field label="Giai điệu MIDI + Foley">
                  <Select
                    value={asmrMelody}
                    onChange={(e) => setAsmrMelody(e.target.value)}
                  >
                    <option value="auto">Tự động theo kênh (US/JP/VN)</option>
                    <option value="canon_in_d">Canon in D (Kalimba)</option>
                    <option value="fur_elise">Für Elise (Harp)</option>
                    <option value="moonlight_sonata">Moonlight Sonata (Marimba)</option>
                    <option value="sakura_jp">Sakura JP (Ngũ cung Nhật)</option>
                    <option value="interstellar_pulse">Interstellar Pulse (Dorian Space)</option>
                  </Select>
                </Field>
                <Field label="Thời lượng (60 FPS)">
                  <Select
                    value={String(asmrDuration)}
                    onChange={(e) => setAsmrDuration(Number(e.target.value))}
                  >
                    <option value="25">25 giây</option>
                    <option value="30">30 giây (Khuyên dùng)</option>
                    <option value="35">35 giây</option>
                    <option value="45">45 giây</option>
                  </Select>
                </Field>
                {asmrMode === 'ball_multiply' ? (
                  <>
                    <Field label="Map kích hoạt">
                      <Select
                        value={asmrMapVariant}
                        onChange={(e) => setAsmrMapVariant(e.target.value)}
                      >
                        <option value="auto">Tự động luân phiên (Map A / Map B)</option>
                        <option value="escape_gate">Map A · Vòng Xoay Cổng Thoát (Escape Gate)</option>
                        <option value="multiplier_gates">Map B · Phễu Cổng ×2 &amp; Vỡ Kính</option>
                      </Select>
                    </Field>
                    <Field label="Quy mô bóng tối đa">
                      <Select
                        value={String(asmrTargetCount)}
                        onChange={(e) => setAsmrTargetCount(Number(e.target.value))}
                      >
                        <option value="512">512 bóng</option>
                        <option value="1024">1.024 bóng (Khuyên dùng)</option>
                        <option value="2048">2.048 bóng (Quá tải cực đại)</option>
                      </Select>
                    </Field>
                  </>
                ) : null}
                <div className={asmrMode === 'ball_multiply' ? 'sm:col-span-2 flex justify-end' : 'sm:col-span-2 lg:col-span-4 flex justify-end'}>
                  <Button
                    variant="primary"
                    onClick={() => void handleCreateAsmr()}
                    disabled={creatingAsmr}
                  >
                    <IconSparkles size={14} />
                    <span>{creatingAsmr ? 'Đang render 60fps…' : 'Tạo 2D ASMR ngay'}</span>
                  </Button>
                </div>
              </div>
            ) : creationTab === 'ai_story' ? (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge bg-surface/60 px-3.5 py-2 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={flowStatus?.ready ? 'emerald' : 'amber'}>
                      {flowStatus?.ready
                        ? `Flow Ready · Credits: ${flowStatus.remaining_today}/${flowStatus.daily_limit}`
                        : `Chưa đăng nhập Flow · Credits: ${flowStatus?.remaining_today ?? 45}/${flowStatus?.daily_limit ?? 45}`}
                    </Badge>
                    <span className="text-ink-mute">
                      {flowStatus?.ready
                        ? 'Google Flow (Veo / Nano Banana) sẵn sàng sinh clip AI thật'
                        : 'Chạy C:\\Users\\danhc\\.local\\bin\\gflow.exe auth login (tắt fallback vẽ Python)'}
                    </span>
                  </div>
                </div>
                <div className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-4">
                  <Field label="Kênh đích">
                    <Select
                      value={String(aiChannelId || selectableChannels[0]?.id || channelId)}
                      onChange={(e) => setAiChannelId(Number(e.target.value))}
                    >
                      {selectableChannels.map((c) => (
                        <option key={c.id} value={String(c.id)}>
                          {maskChannel(c.name, c.fleet_code)} ({(c.language || c.market_region || 'en').toUpperCase()})
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="Thể loại AI Story (7 Archetypes)">
                    <Select
                      value={aiArchetype}
                      onChange={(e) => setAiArchetype(e.target.value as AIArchetype)}
                    >
                      <option value="auto">Tự động chọn chủ đề RPM cao</option>
                      <option value="fantasy_story">Phim Giả Tưởng Liền Mạch (Veo I2V Chain)</option>
                      <option value="science_what_if">Khoa học What-If (Thí nghiệm / Không gian)</option>
                      <option value="quick_quiz">Đố nhanh 3-2-1 (Quick Physics/Logic Quiz)</option>
                      <option value="how_it_works">Cơ chế Hoạt động (How It Works)</option>
                      <option value="roblox_lego_story">Truyện Roblox / Lego Blocky 3 Hồi</option>
                      <option value="glass_fruit_asmr">Cắt Trái Cây Pha Lê ASMR (Glass Fruit)</option>
                      <option value="cozy_cooking_asmr">Nấu Ăn Cozy Bếp Ấm ASMR</option>
                      <option value="open_topic">Chủ đề Tự do (Open Topic)</option>
                    </Select>
                  </Field>
                  <Field label="Thời lượng">
                    <Select
                      value={String(aiDuration)}
                      onChange={(e) => setAiDuration(Number(e.target.value))}
                    >
                      <option value="24">24 giây (3 cảnh Veo = 30 credits)</option>
                      <option value="32">32 giây (4 cảnh Veo = 40 credits)</option>
                      <option value="40">40 giây (5 cảnh Veo = 50 credits/ngày)</option>
                      <option value="96">96 giây (1.5 phút · Tập ngắn giả tưởng)</option>
                      <option value="160">160 giây (2.5 phút · Tập dài liền mạch)</option>
                    </Select>
                  </Field>
                  <div className="flex flex-wrap items-center gap-4 pb-1.5">
                    <Toggle
                      checked={aiUseFlow}
                      onChange={setAiUseFlow}
                      label="Google Flow"
                    />
                    <Toggle
                      checked={aiVoiceEnabled}
                      onChange={setAiVoiceEnabled}
                      label="Edge-TTS Voice"
                    />
                  </div>
                  <div className="sm:col-span-2 lg:col-span-3">
                    <Field label="Chủ đề / Prompt mở (để trống để AI tự chọn)">
                      <TextInput
                        value={aiTopic}
                        onChange={(e) => setAiTopic(e.target.value)}
                        placeholder="VD: Quick Physics Quiz: Bowling Ball vs Feather dropped in Vacuum Chamber..."
                      />
                    </Field>
                  </div>
                  <div className="flex justify-end">
                    <Button
                      variant="primary"
                      onClick={() => void handleCreateAiStory()}
                      disabled={creatingAiStory}
                    >
                      <IconSparkles size={14} />
                      <span>{creatingAiStory ? 'Đang tạo & kiểm duyệt…' : 'Tạo AI Story ngay'}</span>
                    </Button>
                  </div>
                </div>
              </div>
            ) : creationTab === 'explainer_3d' ? (
              (() => {
                const query = explainerStyleQuery.trim().toLowerCase()
                const filteredStyles = explainerStyles
                  .filter((s) => {
                    if (explainerPriorityOnly && !s.is_priority_science) return false
                    if (!query) return true
                    return (
                      s.name.toLowerCase().includes(query) ||
                      s.slug.toLowerCase().includes(query) ||
                      s.category.toLowerCase().includes(query) ||
                      s.benchmark_channel.toLowerCase().includes(query) ||
                      s.description.toLowerCase().includes(query)
                    )
                  })
                  .sort((a, b) => {
                    if (a.is_priority_science !== b.is_priority_science) {
                      return a.is_priority_science ? -1 : 1
                    }
                    return a.name.localeCompare(b.name)
                  })
                const priorityFiltered = filteredStyles.filter((s) => s.is_priority_science)
                const otherFiltered = filteredStyles.filter((s) => !s.is_priority_science)
                const selectedStyleInfo = explainerStyles.find((s) => s.slug === explainerStyleSlug)
                const totalStylesLabel = explainerStatus?.total_styles || explainerStyles.length || 132

                return (
                  <div className="space-y-4">
                    {/* Engine Readiness Banner */}
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge bg-surface/60 px-3.5 py-2 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={explainerStatus?.ready ? 'emerald' : 'amber'}>
                          {explainerStatus?.ready
                            ? `Engine Ready · ${totalStylesLabel}+ style · $0 credit`
                            : `${totalStylesLabel}+ style · $0 credit · ${
                                explainerMetaLoading
                                  ? 'Đang kiểm tra…'
                                  : explainerStatus
                                    ? 'Chưa sẵn sàng'
                                    : 'Chưa kết nối'
                              }`}
                        </Badge>
                        <span className="text-ink-mute">
                          {explainerStatus?.ready
                            ? `Three.js + Playwright + Chromium sẵn sàng (${explainerStatus.priority_science_count} style Khoa học / 3D ưu tiên)`
                            : explainerStatus
                              ? `Node: ${explainerStatus.node_available ? 'OK' : 'Thiếu'} · Modules: ${explainerStatus.node_modules_ok ? 'OK' : 'Thiếu'} · Chrome: ${explainerStatus.chrome_path ? 'OK' : 'Thiếu'}`
                              : 'Tạo video 3D/WebGL/Canvas không tốn credit AI'}
                        </span>
                      </div>
                      <Button
                        variant="quiet"
                        size="sm"
                        onClick={handleToggleExplainerRadar}
                      >
                        <IconRadar size={13} />
                        <span>
                          {explainerRadarOpen ? 'Ẩn Radar Benchmark' : 'Radar YouTube Benchmark'}
                        </span>
                      </Button>
                    </div>

                    {/* Row 1: Channel, Aspect Ratio, Duration Presets + Custom Input, Language, Voice */}
                    <div className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-5">
                      <Field
                        label="Kênh đích"
                        hint="16:9 mặc định B1 · 9:16 B1/B3"
                      >
                        <Select
                          value={String(explainerChannelId || selectableChannels[0]?.id || channelId)}
                          onChange={(e) => {
                            const nextId = Number(e.target.value)
                            setExplainerChannelId(nextId)
                            const ch = channels.find((c) => c.id === nextId)
                            if (ch?.language === 'en' || ch?.language === 'ja' || ch?.language === 'vi') {
                              setExplainerLanguage(ch.language)
                            }
                          }}
                        >
                          {selectableChannels.map((c) => (
                            <option key={c.id} value={String(c.id)}>
                              {maskChannel(c.name, c.fleet_code)} (
                              {(c.fleet_code ? `${c.fleet_code} · ` : '') +
                                (c.language || c.market_region || 'en').toUpperCase()}
                              )
                            </option>
                          ))}
                        </Select>
                      </Field>

                      <Field label="Khung hình">
                        <Select
                          value={explainerAspectRatio}
                          onChange={(e) => {
                            const nextRatio = e.target.value as '16:9' | '9:16'
                            setExplainerAspectRatio(nextRatio)
                            if (nextRatio === '9:16' && explainerDuration === 90) {
                              setExplainerDuration(45)
                            } else if (nextRatio === '16:9' && explainerDuration === 45) {
                              setExplainerDuration(90)
                            }
                          }}
                        >
                          <option value="16:9">16:9 YouTube (Ngang)</option>
                          <option value="9:16">9:16 Shorts (Dọc)</option>
                        </Select>
                      </Field>

                      <Field label="Thời lượng (giây)" hint="20–240s">
                        <div className="space-y-1.5">
                          <div className="flex gap-1">
                            {[
                              { value: 45, label: '45s Shorts' },
                              { value: 90, label: '90s' },
                              { value: 150, label: '150s Long' },
                            ].map((preset) => (
                              <button
                                key={preset.value}
                                type="button"
                                onClick={() => setExplainerDuration(preset.value)}
                                className={`flex-1 rounded-md border px-1.5 py-1 text-[11px] transition-colors ${
                                  explainerDuration === preset.value
                                    ? 'border-accent bg-accent/15 font-medium text-accent'
                                    : 'border-edge bg-deep text-ink-dim hover:text-ink'
                                }`}
                              >
                                {preset.label}
                              </button>
                            ))}
                          </div>
                          <TextInput
                            type="number"
                            min={20}
                            max={240}
                            value={explainerDuration}
                            onChange={(e) => setExplainerDuration(Number(e.target.value) || 90)}
                          />
                        </div>
                      </Field>

                      <Field label="Ngôn ngữ">
                        <Select
                          value={explainerLanguage}
                          onChange={(e) => setExplainerLanguage(e.target.value as 'en' | 'ja' | 'vi')}
                        >
                          <option value="en">English (en)</option>
                          <option value="ja">日本語 (ja)</option>
                          <option value="vi">Tiếng Việt (vi)</option>
                        </Select>
                      </Field>

                      <div className="flex flex-col justify-end gap-2 pb-1.5">
                        <Toggle
                          checked={explainerVoiceEnabled}
                          onChange={setExplainerVoiceEnabled}
                          label="Giọng đọc Edge-TTS"
                        />
                      </div>
                    </div>

                    {/* Row 2: Topic + Optional Reference YouTube URL */}
                    <div className="grid gap-4 sm:grid-cols-2">
                      <Field label="Chủ đề / Prompt video (để trống để AI tự đề xuất)">
                        <TextInput
                          value={explainerTopic}
                          onChange={(e) => setExplainerTopic(e.target.value)}
                          placeholder="VD: What happens inside a black hole event horizon?"
                        />
                      </Field>
                      <Field label="Link YouTube tham khảo (tuỳ chọn)">
                        <TextInput
                          value={explainerReferenceUrl}
                          onChange={(e) => setExplainerReferenceUrl(e.target.value)}
                          placeholder="https://www.youtube.com/watch?v=..."
                        />
                      </Field>
                    </div>

                    {/* Collapsible Radar YouTube Benchmark Panel */}
                    {explainerRadarOpen ? (
                      <div className="rounded-xl border border-edge bg-deep p-3.5 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <IconRadar size={15} className="text-accent" />
                            <span className="text-xs font-medium text-ink">
                              Radar YouTube Benchmark (Science / Space / 3D · 0 quota)
                            </span>
                            {explainerRadar.length > 0 ? (
                              <Badge tone="neutral">{explainerRadar.length} video mới</Badge>
                            ) : null}
                          </div>
                          <Button
                            variant="ghost"
                            size="sm"
                            disabled={explainerRadarLoading}
                            onClick={() => void handleFetchExplainerRadar()}
                          >
                            <IconRefresh size={13} />
                            <span>{explainerRadarLoading ? 'Đang quét…' : 'Quét lại Radar'}</span>
                          </Button>
                        </div>

                        {explainerRadarLoading && explainerRadar.length === 0 ? (
                          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                            <SkeletonCard />
                            <SkeletonCard />
                            <SkeletonCard />
                          </div>
                        ) : explainerRadar.length === 0 ? (
                          <p className="py-4 text-center text-xs text-ink-mute">
                            Chưa có dữ liệu Radar. Bấm &ldquo;Quét lại Radar&rdquo; để lấy ý tưởng từ các kênh benchmark.
                          </p>
                        ) : (
                          <div className="grid max-h-60 gap-2 overflow-y-auto pr-1 sm:grid-cols-2 lg:grid-cols-3">
                            {explainerRadar.map((idea) => (
                              <button
                                key={`${idea.video_id}-${idea.url}`}
                                type="button"
                                onClick={() => handleApplyRadarIdea(idea)}
                                className="flex flex-col items-start gap-1 rounded-lg border border-edge bg-panel p-2.5 text-left transition-colors hover:border-accent/60 hover:bg-raised"
                              >
                                <div className="flex w-full items-center justify-between gap-1.5">
                                  <span className="truncate text-[11px] font-medium text-accent">
                                    {idea.channel_name}
                                  </span>
                                  {idea.style_slug ? (
                                    <Badge tone="violet" className="shrink-0">
                                      {idea.style_slug}
                                    </Badge>
                                  ) : null}
                                </div>
                                <span className="line-clamp-2 text-xs font-medium text-ink">
                                  {idea.title}
                                </span>
                                {idea.suggested_angle ? (
                                  <span className="line-clamp-2 text-[11px] text-ink-dim">
                                    {idea.suggested_angle}
                                  </span>
                                ) : null}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    ) : null}

                    {/* Style Picker with Priority Science first + Search filter */}
                    <div className="rounded-xl border border-edge bg-deep p-3.5 space-y-3">
                      <div className="flex flex-wrap items-end justify-between gap-3">
                        <div className="min-w-[220px] flex-1">
                          <Field label={`Style hình ảnh (${filteredStyles.length}/${explainerStyles.length})`}>
                            <div className="relative">
                              <IconSearch
                                size={14}
                                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-mute"
                              />
                              <TextInput
                                value={explainerStyleQuery}
                                onChange={(e) => setExplainerStyleQuery(e.target.value)}
                                placeholder="Tìm style, danh mục hoặc benchmark (VD: kurzgesagt, 3d, blackhole, manim)..."
                                className="pl-8"
                              />
                            </div>
                          </Field>
                        </div>

                        <div className="min-w-[260px] flex-1">
                          <Field label="Chọn nhanh style">
                            <Select
                              value={explainerStyleSlug}
                              onChange={(e) => setExplainerStyleSlug(e.target.value)}
                            >
                              <option value="auto">Tự động chọn theo chủ đề (Auto)</option>
                              {priorityFiltered.length > 0 ? (
                                <optgroup label="Khoa học · Vũ trụ · 3D ưu tiên">
                                  {priorityFiltered.map((s) => (
                                    <option key={s.slug} value={s.slug}>
                                      ★ {s.name}
                                      {s.benchmark_channel ? ` · ${s.benchmark_channel}` : ''}
                                    </option>
                                  ))}
                                </optgroup>
                              ) : null}
                              {otherFiltered.length > 0 ? (
                                <optgroup label="Tất cả style khác">
                                  {otherFiltered.map((s) => (
                                    <option key={s.slug} value={s.slug}>
                                      {s.name}
                                      {s.benchmark_channel ? ` · ${s.benchmark_channel}` : ''}
                                    </option>
                                  ))}
                                </optgroup>
                              ) : null}
                            </Select>
                          </Field>
                        </div>

                        <div className="pb-1.5">
                          <Toggle
                            checked={explainerPriorityOnly}
                            onChange={setExplainerPriorityOnly}
                            label="Chỉ Khoa học / 3D ưu tiên"
                          />
                        </div>
                      </div>

                      {selectedStyleInfo ? (
                        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-accent/40 bg-accent/10 px-3 py-2 text-xs">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-medium text-ink">{selectedStyleInfo.name}</span>
                            <Badge tone={selectedStyleInfo.is_priority_science ? 'emerald' : 'neutral'}>
                              {selectedStyleInfo.is_priority_science
                                ? 'Khoa học / 3D ưu tiên'
                                : selectedStyleInfo.category}
                            </Badge>
                            {selectedStyleInfo.benchmark_channel ? (
                              <span className="text-ink-dim">
                                Benchmark: <strong className="text-ink">{selectedStyleInfo.benchmark_channel}</strong>
                              </span>
                            ) : null}
                          </div>
                          <span className="text-ink-dim">{selectedStyleInfo.description}</span>
                        </div>
                      ) : null}

                      {filteredStyles.length > 0 ? (
                        <div className="grid max-h-48 gap-2 overflow-y-auto pr-1 sm:grid-cols-2 lg:grid-cols-4">
                          {filteredStyles.slice(0, 32).map((s) => {
                            const active = explainerStyleSlug === s.slug
                            return (
                              <button
                                key={s.slug}
                                type="button"
                                onClick={() => setExplainerStyleSlug(s.slug)}
                                className={`flex flex-col items-start gap-1 rounded-lg border p-2.5 text-left transition-colors ${
                                  active
                                    ? 'border-accent bg-raised'
                                    : 'border-edge bg-panel hover:border-ink-mute'
                                }`}
                              >
                                <div className="flex w-full items-center justify-between gap-1.5">
                                  <span className="truncate text-xs font-medium text-ink">
                                    {s.name}
                                  </span>
                                  {s.is_priority_science ? (
                                    <Badge tone="emerald" className="shrink-0">
                                      Ưu tiên
                                    </Badge>
                                  ) : null}
                                </div>
                                <span className="truncate text-[11px] text-accent">
                                  {s.benchmark_channel || s.category}
                                </span>
                                <span className="line-clamp-2 text-[11px] text-ink-mute">
                                  {s.description}
                                </span>
                              </button>
                            )
                          })}
                        </div>
                      ) : null}
                    </div>

                    <div className="flex items-center justify-between gap-3">
                      <span className="text-xs text-ink-mute">
                        Render 100% local (Gemini blueprint + Edge-TTS + Three.js/WebGL + Playwright) · $0 AI video credit
                      </span>
                      <Button
                        variant="primary"
                        onClick={() => void handleCreateExplainer3D()}
                        disabled={creatingExplainer}
                      >
                        <IconLayers size={14} />
                        <span>{creatingExplainer ? 'Đang tạo & xếp hàng…' : 'Tạo Explainer 3D ($0)'}</span>
                      </Button>
                    </div>
                  </div>
                )
              })()
            ) : creationTab === 'healing' ? (
              <div className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-5">
                <Field label="Khung hình">
                  <Select
                    value={healingRatio}
                    onChange={(e) => setHealingRatio(e.target.value as '9:16' | '16:9' | '1:1')}
                  >
                    <option value="9:16">9:16 (Dọc)</option>
                    <option value="16:9">16:9 (Ngang)</option>
                    <option value="1:1">1:1 (Vuông)</option>
                  </Select>
                </Field>
                <Field label="Thời lượng">
                  <Select
                    value={String(healingDuration)}
                    onChange={(e) => setHealingDuration(Number(e.target.value))}
                  >
                    <option value="20">20 giây</option>
                    <option value="28">28 giây</option>
                    <option value="35">35 giây</option>
                    <option value="45">45 giây</option>
                  </Select>
                </Field>
                <Field label="Ngôn ngữ">
                  <Select
                    value={healingLanguage}
                    onChange={(e) => setHealingLanguage(e.target.value as 'vi' | 'en')}
                  >
                    <option value="vi">Tiếng Việt</option>
                    <option value="en">English</option>
                  </Select>
                </Field>
                <Field label="Kênh (tuỳ chọn)">
                  <Select
                    value={String(healingChannelId)}
                    onChange={(e) => setHealingChannelId(Number(e.target.value))}
                  >
                    <option value="0">Tự chọn kênh</option>
                    {channels.map((c) => (
                      <option key={c.id} value={String(c.id)}>
                        {c.name}
                      </option>
                    ))}
                  </Select>
                </Field>
                <div className="flex flex-col gap-2">
                  <Toggle
                    checked={healingVoice}
                    onChange={setHealingVoice}
                    label="Giọng đọc AI"
                  />
                  <Button
                    variant="primary"
                    onClick={() => void handleCreateHealing()}
                    disabled={creatingHealing}
                  >
                    <IconSparkles size={14} />
                    <span>{creatingHealing ? 'Đang tạo…' : 'Tạo Healing ngay'}</span>
                  </Button>
                </div>
              </div>
            ) : creationTab === 'multimarket' || creationTab === 'longform' ? (
              <form
                onSubmit={(e) =>
                  void handleCreateBatch(
                    e,
                    creationTab === 'longform' ? 'longform' : undefined,
                  )
                }
                className="space-y-4"
              >
                <div className="grid gap-3 sm:grid-cols-3">
                  <Field label="Chủ đề gốc (Master Topic) *">
                    <TextInput
                      value={batchTopic}
                      onChange={(e) => setBatchTopic(e.target.value)}
                      placeholder={
                        creationTab === 'longform'
                          ? 'VD: 5 thói quen tối giản thay đổi buổi sáng'
                          : 'VD: Công cụ AI nhỏ gọn giúp làm việc sâu'
                      }
                    />
                  </Field>
                  <Field label="Tóm tắt góc nhìn / Bối cảnh">
                    <TextInput
                      value={batchSummary}
                      onChange={(e) => setBatchSummary(e.target.value)}
                      placeholder="Gợi ý ý chính, thông điệp, độ dài 3–5 phút..."
                    />
                  </Field>
                  {creationTab === 'multimarket' ? (
                    <Field label="Định dạng mục tiêu">
                      <Select
                        value={batchFormat}
                        onChange={(e) =>
                          setBatchFormat(e.target.value as 'shorts' | 'longform' | 'hybrid')
                        }
                      >
                        <option value="shorts">Shorts 9:16 (60s)</option>
                        <option value="longform">Video dài 16:9 (3–5p)</option>
                        <option value="hybrid">Theo cấu hình từng kênh</option>
                      </Select>
                    </Field>
                  ) : (
                    <Field label="Định dạng">
                      <TextInput value="16:9 Long-form (1920×1080 · 3–5 phút)" readOnly />
                    </Field>
                  )}
                </div>

                <div className="space-y-2">
                  <span className="block text-xs text-ink-dim">
                    Chọn kênh phát hành ({batchChannelIds.length} đã chọn)
                  </span>
                  <div className="flex flex-wrap gap-2">
                    {channels.map((ch, idx) => {
                      const active = batchChannelIds.includes(ch.id)
                      return (
                        <button
                          key={ch.id}
                          type="button"
                          onClick={() => toggleBatchChannel(ch.id)}
                          className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs transition-colors ${
                            active
                              ? 'border-accent bg-accent/15 font-medium text-accent'
                              : 'border-edge bg-deep text-ink-dim hover:text-ink'
                          }`}
                        >
                          <span className="font-mono text-[10px]">
                            {ch.market_region || 'VN'}
                          </span>
                          <span>{maskChannel(ch.name, ch.fleet_code, idx)}</span>
                        </button>
                      )
                    })}
                  </div>
                </div>

                <div className="flex justify-end">
                  <Button type="submit" variant="ai" disabled={creatingBatch}>
                    <IconGlobe size={14} />
                    <span>
                      {creatingBatch
                        ? 'Đang khởi tạo…'
                        : creationTab === 'longform'
                          ? 'Tạo Video dài 16:9 (3–5p)'
                          : `Dựng loạt Đa thị trường (${batchChannelIds.length} kênh)`}
                    </span>
                  </Button>
                </div>
              </form>
            ) : (
              <div className="flex flex-wrap items-end justify-between gap-4">
                <div className="flex flex-wrap items-end gap-4">
                  <div className="min-w-[220px]">
                    <Field label="Kênh đích khi nhập từ inbox/">
                      <Select
                        value={String(inboxChannelId)}
                        onChange={(e) => setInboxChannelId(Number(e.target.value))}
                      >
                        <option value="0">Mặc định ({channels[0]?.name ?? 'Kênh đầu tiên'})</option>
                        {channels.map((c) => (
                          <option key={c.id} value={String(c.id)}>
                            {c.name}
                          </option>
                        ))}
                      </Select>
                    </Field>
                  </div>
                  <div className="pb-2">
                    <Toggle
                      checked={inboxAutoRun}
                      onChange={setInboxAutoRun}
                      label="Tự động render ngay sau khi nhập"
                    />
                  </div>
                </div>

                <Button
                  variant="primary"
                  onClick={() => void handleScanInbox()}
                  disabled={scanningInbox}
                >
                  <IconInbox size={14} />
                  <span>{scanningInbox ? 'Đang quét inbox/…' : 'Quét thư mục inbox/ ngay'}</span>
                </Button>
              </div>
            )}
          </div>
        </section>
      ) : null}

      {/* 2-Column Project Workspace */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Danh sách dự án */}
        <section className="rounded-xl border border-edge bg-panel p-4 lg:col-span-4">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-sm font-medium text-ink">
              Danh sách dự án ({projects.length})
            </h3>
            <Button variant="quiet" size="sm" onClick={() => void loadData()}>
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
                const isSelected = selected?.id === p.id
                return (
                  <div
                    key={p.id}
                    onClick={() => void handleSelectProject(p.id)}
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
                              <span
                                className={
                                  p.qa_report.passed ? 'text-pos' : 'text-neg'
                                }
                              >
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
                          void handleDelete(p)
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

        {/* Right: Tabbed Inspector */}
        <section className="rounded-xl border border-edge bg-panel p-5 lg:col-span-8">
          {!selected ? (
            <div className="py-20 text-center text-sm text-ink-mute">
              Chọn một dự án ở danh sách bên trái để xem video, chỉnh storyboard hoặc phân tích AI.
            </div>
          ) : (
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
                    {(() => {
                      const projAudit = audits.find((a) => a.project_id === selected.id)
                      const safety =
                        projAudit?.safety_score ??
                        (typeof selected.brief_json?.editorial_safety_score === 'number'
                          ? (selected.brief_json.editorial_safety_score as number)
                          : null)
                      if (safety === null) return null
                      return (
                        <Badge tone={safety >= 90 ? 'emerald' : safety >= 70 ? 'amber' : 'red'}>
                          <IconShield size={11} />
                          <span>An toàn {safety}/100</span>
                        </Badge>
                      )
                    })()}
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
                    onClick={() => setTab(t.key)}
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
                    <div className="rounded-xl border border-edge bg-deep p-3.5 space-y-2.5">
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
                                  {uploadingSceneId === scene.id
                                    ? 'Đang tải…'
                                    : 'Tải ảnh / Clip AI'}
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
                                <option value="zoom_in">zoom_in</option>
                                <option value="zoom_out">zoom_out</option>
                                <option value="pan_left">pan_left</option>
                                <option value="pan_right">pan_right</option>
                                <option value="ken_burns">ken_burns</option>
                                <option value="static">static</option>
                              </Select>
                            </Field>
                            <Field label="Chuyển cảnh / SFX">
                              <Select
                                value={scene.sfx_cue}
                                onChange={(e) =>
                                  handleSceneChange(scene.id, { sfx_cue: e.target.value })
                                }
                              >
                                <option value="none">none</option>
                                <option value="whoosh">whoosh</option>
                                <option value="pop">pop</option>
                                <option value="ding">ding</option>
                                <option value="riser">riser</option>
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
          )}
        </section>
      </div>
    </PageShell>
  )
}
