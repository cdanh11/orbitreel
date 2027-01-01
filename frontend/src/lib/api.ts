const BASE = '/api'

const SCHEDULER_KEY_KEY = 'scheduler_api_key'
const ORBITREEL_API_KEY_KEY = 'orbitreel_api_key'

export function getSchedulerApiKey(): string {
  return localStorage.getItem(SCHEDULER_KEY_KEY) || ''
}

export function setSchedulerApiKey(key: string): void {
  localStorage.setItem(SCHEDULER_KEY_KEY, key)
}

export function getOrbitReelApiKey(): string {
  if (typeof localStorage === 'undefined') return ''
  return localStorage.getItem(ORBITREEL_API_KEY_KEY) || ''
}

export function setOrbitReelApiKey(key: string): void {
  if (typeof localStorage === 'undefined') return
  const trimmed = key.trim()
  if (trimmed) {
    localStorage.setItem(ORBITREEL_API_KEY_KEY, trimmed)
  } else {
    localStorage.removeItem(ORBITREEL_API_KEY_KEY)
  }
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export function withApiKeyHeaders(init?: RequestInit): RequestInit | undefined {
  const apiKey = getOrbitReelApiKey()
  if (!apiKey) return init
  const headers = new Headers(init?.headers)
  if (!headers.has('X-API-Key')) {
    headers.set('X-API-Key', apiKey)
  }
  return {
    ...init,
    headers,
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, withApiKeyHeaders(init))
  if (!res.ok) {
    throw new ApiError(res.status, await res.text())
  }
  if (res.status === 204) {
    return undefined as T
  }
  return res.json() as Promise<T>
}

function withSchedulerAuth(init?: RequestInit): RequestInit {
  const key = getSchedulerApiKey()
  if (!key) return init || {}
  return {
    ...init,
    headers: {
      ...init?.headers,
      'X-Scheduler-Key': key,
    },
  }
}

export type CheckStatus = 'ok' | 'warn' | 'fail'

export interface DoctorCheck {
  key: string
  label: string
  status: CheckStatus
  detail: string
}

export interface DoctorReport {
  overall: CheckStatus
  project_root: string
  checks: DoctorCheck[]
  counts: Record<CheckStatus, number>
}

export function fetchDoctor(): Promise<DoctorReport> {
  return api<DoctorReport>('/doctor')
}

export interface TemplateOption {
  id: string
  label: string
}

export interface Channel {
  id: number
  name: string
  slug: string
  description: string
  template: string
  voice_enabled: boolean
  voice: string | null
  music_mood: string | null
  source_query: string
  duration_s: number
  width: number
  height: number
  fps: number
  accent_color: string
  font_name: string
  watermark: boolean
  active: boolean
  caption_count: number
  language?: string
  market_region?: string
  timezone?: string
  fleet_code?: string
  niche?: string
  target_format?: string
  monetization_mode?: string
  monetization_config?: Record<string, unknown>
  youtube_channel_id?: string | null
  youtube_handle?: string | null
  oauth_connected?: boolean
  posting_schedule_label?: string
}

export interface ChannelInput {
  name: string
  description?: string
  template?: string
  voice_enabled?: boolean
  voice?: string | null
  music_mood?: string | null
  source_query?: string
  duration_s?: number
  accent_color?: string
  watermark?: boolean
  active?: boolean
  market_region?: string
  timezone?: string
  fleet_code?: string
  niche?: string
  target_format?: string
  monetization_mode?: string
  monetization_config?: Record<string, unknown>
  youtube_channel_id?: string | null
  youtube_handle?: string | null
  posting_schedule_label?: string
}

export interface Caption {
  id: number
  channel_id: number
  hook: string
  text: string
  hashtags: string[]
  active: boolean
  used_count: number
  last_used_at: string | null
}

export interface CaptionInput {
  hook?: string
  text: string
  hashtags?: string[]
  active?: boolean
}

export interface MusicTrack {
  id: number
  path: string
  title: string
  mood: string
  bpm: number | null
  duration_s: number
  license: string
  used_count: number
}

export interface MusicScanResult {
  added: number
  removed: number
  total: number
}

export const listTemplates = () => api<TemplateOption[]>('/channels/templates')
export const listChannels = () => api<Channel[]>('/channels')
export const createChannel = (input: ChannelInput) =>
  api<Channel>('/channels', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) })
export const updateChannel = (id: number, input: Partial<ChannelInput>) =>
  api<Channel>(`/channels/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) })
export const deleteChannel = (id: number) => api<void>(`/channels/${id}`, { method: 'DELETE' })

export const listCaptions = (channelId: number) => api<Caption[]>(`/channels/${channelId}/captions`)
export const createCaption = (channelId: number, input: CaptionInput) =>
  api<Caption>(`/channels/${channelId}/captions`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) })
export const updateCaption = (id: number, input: Partial<CaptionInput>) =>
  api<Caption>(`/captions/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) })
export const deleteCaption = (id: number) => api<void>(`/captions/${id}`, { method: 'DELETE' })

export interface MusicFetchResult {
  added: number
  tracks: MusicTrack[]
}

export const listMusic = () => api<MusicTrack[]>('/music')
export const scanMusic = () => api<MusicScanResult>('/music/scan', { method: 'POST' })
export const fetchMusic = (input: { query: string; mood: string; limit?: number }) =>
  api<MusicFetchResult>('/music/fetch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
export const deleteMusic = (id: number) => api<void>(`/music/${id}`, { method: 'DELETE' })

export interface Clip {
  id: number
  provider: string
  source_id: string
  page_url: string
  file_url: string
  path: string | null
  query: string
  orientation: string
  duration_s: number
  width: number
  height: number
  downloaded_at: string | null
  used_count: number
  last_used_at: string | null
}

export interface FetchRequest {
  channel_id: number
  query?: string
  orientation?: string
  per_page?: number
  download_count?: number
}

export interface FetchResult {
  requested: number
  complete: boolean
  skipped_reasons: Record<string, number>
  stop_reason: string
  provider: string
  searched: number
  downloaded: number
  skipped: number
  errors: string[]
}

export const listClips = () => api<Clip[]>('/clips')
export const fetchClips = (input: FetchRequest) =>
  api<FetchResult>('/clips/fetch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) })
export const deleteClip = (id: number) => api<void>(`/clips/${id}`, { method: 'DELETE' })

export type JobMode = 'auto' | 'manual' | 'own_video'
export type JobStatus = 'queued' | 'running' | 'done' | 'failed'
export type OutputStatus = 'draft' | 'picked' | 'published'

export interface Job {
  id: number
  channel_id: number
  mode: JobMode
  status: JobStatus
  progress: number
  error: string | null
  requested_count: number
  selected_clip_ids: number[]
  own_video_path: string | null
  retry_count: number
  max_retries: number
  started_at: string | null
  finished_at: string | null
  created_at: string
}

export interface QuickStartRequest {
  channel_ids: number[]
  mode?: JobMode
  requested_count?: number
}

export interface QuickStartResult {
  jobs: Job[]
  skipped: { channel_id: string; reason: string }[]
}

export interface JobCreate {
  channel_id: number
  mode?: JobMode
  requested_count?: number
  selected_clip_ids?: number[]
  own_video_path?: string | null
}

export interface Output {
  source_clip_ids: number[]
  id: number
  job_id: number | null
  channel_id: number
  channel_name: string
  caption_id: number | null
  music_id: number | null
  candidate_index: number
  path: string
  filename: string
  thumbnail_path: string | null
  caption_text: string
  hashtags: string[]
  duration_s: number
  status: OutputStatus
  published_at: string | null
  created_at: string
  drive_file_id?: string | null
  drive_url?: string | null
  archived_at?: string | null
  social_package?: SocialPackage
}

export interface ArchivalCandidate {
  output_id: number
  path: string
  filename: string
  channel_id: number
  channel_slug: string
  created_at: string
  size_bytes: number
}

export interface ArchivalStatus {
  retention_days: number
  archive_folder: string
  total_outputs: number
  archived_count: number
  pending_archival_count: number
  pending_bytes: number
  gdrive_available: boolean
  gdrive_authenticated: boolean
  gdrive_detail: string
  candidates: ArchivalCandidate[]
}

export interface ArchiveExpiredResult {
  dry_run: boolean
  retention_days: number
  found: number
  archived: number
  skipped: number
  archived_ids: number[]
  errors: string[]
  candidates: ArchivalCandidate[]
}

export interface OutputsListResponse {
  items: Output[]
  total: number
  page: number
  page_size: number
}

export interface DashboardStats {
  total_channels: number
  total_outputs: number
  published_outputs: number
  draft_outputs: number
  total_duration_s: number
  today_outputs: number
  week_outputs: number
  month_outputs: number
  by_channel: ChannelStat[]
}

export interface ChannelStat {
  channel_id: number
  channel_name: string
  total_videos: number
  published_videos: number
  draft_videos: number
  total_duration_s: number
}

export interface Schedule {
  id: number
  channel_id: number
  channel_name: string
  cron: string
  enabled: boolean
  requested_count: number
  last_run_at: string | null
  next_run_at: string | null
  created_at: string
  updated_at: string
}

export interface ScheduleCreate {
  channel_id: number
  cron?: string
  enabled?: boolean
  requested_count?: number
}

export interface ScheduleUpdate {
  cron?: string
  enabled?: boolean
  requested_count?: number
}

export interface ScheduleLog {
  id: number
  schedule_id: number
  job_id: number | null
  status: string
  error: string | null
  started_at: string | null
  finished_at: string | null
}

export interface SchedulerStatus {
  running: boolean
  jobs: number
}

export interface QueueStatus {
  pending: number
  worker_alive: boolean
}

export const listJobs = (status?: JobStatus) =>
  api<Job[]>(`/jobs${status ? `?status=${status}` : ''}`)
export const createJob = (input: JobCreate) =>
  api<Job>('/jobs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) })
export const quickStart = (input: QuickStartRequest) =>
  api<QuickStartResult>('/jobs/quick-start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
export const getJob = (id: number) => api<Job>(`/jobs/${id}`)
export const updateJob = (id: number, input: { selected_clip_ids?: number[]; own_video_path?: string | null }) =>
  api<Job>(`/jobs/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) })
export const uploadJobVideo = (id: number, file: File) => {
  const form = new FormData()
  form.append('file', file)
  return api<Job>(`/jobs/${id}/upload-video`, { method: 'POST', body: form })
}
export const listJobOutputs = (jobId: number) => api<Output[]>(`/jobs/${jobId}/outputs`)
export const retryJob = (id: number) => api<Job>(`/jobs/${id}/retry`, { method: 'POST' })
export const deleteJob = (id: number) => api<void>(`/jobs/${id}`, { method: 'DELETE' })
export const pickOutput = (jobId: number, outputId: number) =>
  api<Output>(`/jobs/${jobId}/pick-output`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ output_id: outputId }) })
export const deleteUnpickedOutputs = (jobId: number) =>
  api<void>(`/jobs/${jobId}/delete-unpicked`, { method: 'POST' })
export const getQueueStatus = () => api<QueueStatus>('/jobs/queue/status')

// Outputs
export const listOutputs = (params?: {
  channel_id?: number
  status?: OutputStatus
  page?: number
  page_size?: number
}) => {
  const search = new URLSearchParams()
  if (params?.channel_id) search.set('channel_id', String(params.channel_id))
  if (params?.status) search.set('status', params.status)
  if (params?.page) search.set('page', String(params.page))
  if (params?.page_size) search.set('page_size', String(params.page_size))
  return api<OutputsListResponse>(`/outputs${search.toString() ? `?${search}` : ''}`)
}
export const rerenderOutput = (id: number) => api<Job>(`/outputs/${id}/rerender`, { method: 'POST' })
export const getOutput = (id: number) => api<Output>(`/outputs/${id}`)
export const markOutputPublished = (id: number) =>
  api<Output>(`/outputs/${id}/mark-published`, { method: 'POST' })
export const deleteOutput = (id: number) => api<void>(`/outputs/${id}`, { method: 'DELETE' })
export const getArchivalStatus = (retentionDays?: number) =>
  api<ArchivalStatus>(`/outputs/archival-status${retentionDays !== undefined ? `?retention_days=${retentionDays}` : ''}`)
export const archiveExpiredOutputs = (params?: { retention_days?: number; dry_run?: boolean }) => {
  const search = new URLSearchParams()
  if (params?.retention_days !== undefined) search.set('retention_days', String(params.retention_days))
  if (params?.dry_run !== undefined) search.set('dry_run', String(params.dry_run))
  return api<ArchiveExpiredResult>(`/outputs/archive-expired${search.toString() ? `?${search}` : ''}`, {
    method: 'POST',
  })
}

// Studio Projects (AI Product-to-Video & Random Healing)
export type ProjectStatus =
  | 'draft'
  | 'analyzing'
  | 'scripting'
  | 'awaiting_script_approval'
  | 'sourcing'
  | 'rendering'
  | 'qa_checking'
  | 'awaiting_review'
  | 'approved'
  | 'rejected'
  | 'failed'

export type ApprovalMode = 'review_script' | 'review_output' | 'full_auto'

export type SceneVisualType =
  | 'product_image'
  | 'stock_video'
  | 'stock_image'
  | 'ai_image'
  | 'ai_video_slot'

export interface SocialPlatformMeta {
  title: string
  caption: string
  hashtags: string[]
  cta: string
  thumbnail_text: string
}

export type SocialPlatformKey = 'tiktok' | 'youtube' | 'facebook' | 'instagram' | 'x'
export type SocialPackage = Partial<Record<SocialPlatformKey, SocialPlatformMeta>>

export interface OverlayBadge {
  label: string
  value: string
  position?: string
}

export interface ProjectScene {
  id: number
  project_id: number
  scene_index: number
  role: string
  narration_text: string
  on_screen_text: string
  overlay_badge: OverlayBadge | null
  visual_type: SceneVisualType | string
  visual_query: string
  visual_prompt: string
  preferred_input_index: number | null
  asset_path: string | null
  asset_url: string | null
  asset_source: string | null
  asset_license: string | null
  asset_attribution: string | null
  motion_effect: string
  transition_in: string
  sfx_cue: string
  tts_audio_path: string | null
  tts_duration_s: number
  word_timings: Array<Record<string, unknown>>
  duration_s: number
}

export interface ProductionProject {
  id: number
  channel_id: number
  channel_name: string
  title: string
  content_type: string
  source_mode: string
  status: ProjectStatus | string
  progress: number
  language: string
  aspect_ratio: string
  approval_mode: ApprovalMode | string
  voice_enabled: boolean | null
  brief_json: {
    content_brief?: HunterContentBrief
    hunter_score?: HunterScoreBreakdown
    hunter_sources?: HunterRawSignal[]
    [key: string]: unknown
  }
  input_assets: string[]
  input_asset_urls: string[]
  audience_analysis: {
    product_name?: string
    product_summary?: string
    visual_features?: string[]
    target_audience?: string
    pain_points?: string[]
    selling_points?: string[]
    hook_angles?: string[]
    tone?: string
    [key: string]: unknown
  }
  script_json: Record<string, unknown>
  social_package: SocialPackage & {
    title_options?: string[]
    thumbnail_options?: string[]
    selected_option_index?: number
    candidates?: Array<{
      title?: string
      thumbnail?: string
      thumbnail_path?: string
      thumbnail_url?: string
      angle?: string
    }>
    [key: string]: unknown
  }
  qa_report: {
    passed?: boolean
    score?: number
    qa_type?: string
    hunter_score?: HunterScoreBreakdown
    hunter_sources?: HunterRawSignal[]
    checks?:
      | Record<string, boolean>
      | Array<{ name?: string; key?: string; passed?: boolean; status?: string; detail?: string }>
    metrics?: Record<string, unknown>
    failures?: string[]
    [key: string]: unknown
  }
  output_id: number | null
  music_id: number | null
  media_url: string | null
  thumbnail_url: string | null
  error: string | null
  created_at: string
  updated_at: string
  scenes: ProjectScene[]
}

export interface RandomHealingInput {
  channel_id?: number | null
  aspect_ratio?: '9:16' | '16:9' | '1:1'
  language?: 'vi' | 'en'
  voice_enabled?: boolean
  duration_s?: number
  approval_mode?: ApprovalMode
  auto_run?: boolean
}

export type PhysicsASMRMode =
  | 'auto'
  | 'ball_multiply'
  | 'softness_ladder_0_100'
  | 'elements_honey_drop'
  | 'viscosity_race'
  | 'five_elements_reactor'
  | 'hydraulic_press_2d'
  | 'galton_board'
  | 'gravity_sand'
  | 'domino_spiral'
  | 'xylophone_bounce'
  | 'territory_war'
  | 'marble_race'
  | 'plinko_maze'
  | 'ring_escape'
  | 'growing_ball'
  | 'ball_duel'
  | 'pendulum_wave'
  | 'block_breaker'

export interface PhysicsASMRInput {
  channel_id?: number | null
  mode?: PhysicsASMRMode
  aspect_ratio?: '9:16' | '16:9' | '1:1'
  language?: 'vi' | 'en' | 'ja'
  duration_s?: number
  fps?: number
  target_count?: number
  arena_shape?: string
  map_variant?: string
  melody?: string
  palette?: string
  scale?: string
  hook_text?: string
  approval_mode?: ApprovalMode
  auto_run?: boolean
}

export type AIArchetype =
  | 'auto'
  | 'fantasy_story'
  | 'science_what_if'
  | 'quick_quiz'
  | 'how_it_works'
  | 'roblox_lego_story'
  | 'glass_fruit_asmr'
  | 'cozy_cooking_asmr'
  | 'open_topic'

export interface FlowStatus {
  enabled: boolean
  installed: boolean
  cli_path: string
  auth_logged_in?: boolean
  cdp_connected: boolean
  cdp_port: number
  daily_limit: number
  used_today: number
  remaining_today: number
  ready: boolean
  reason: string
}

export interface AIStoryInput {
  channel_id?: number | null
  topic?: string
  archetype?: AIArchetype
  language?: 'vi' | 'en' | 'ja'
  duration_s?: number
  voice_enabled?: boolean | null
  use_flow?: boolean
  seamless_video_chain?: boolean
  approval_mode?: ApprovalMode
  auto_run?: boolean
}

export interface ExplainerStyleInfo {
  slug: string
  name: string
  category: string
  description: string
  best_for: string[]
  bgm: string
  benchmark_channel: string
  benchmark_url: string
  is_priority_science: boolean
  has_demo: boolean
}

export interface ExplainerEngineStatus {
  ready: boolean
  engine_dir: string
  node_modules_ok: boolean
  node_available: boolean
  chrome_path: string
  total_styles: number
  priority_science_count: number
}

export interface BenchmarkVideoIdea {
  video_id: string
  title: string
  channel_handle: string
  channel_name: string
  url: string
  published_at: string
  style_slug: string
  summary: string
  suggested_angle: string
}

export interface Explainer3DCreatePayload {
  channel_id?: number | null
  topic?: string
  style_slug?: string
  reference_url?: string
  aspect_ratio?: '16:9' | '9:16'
  duration_s?: number
  language?: string | null
  voice_enabled?: boolean
  fps?: number
  approval_mode?: ApprovalMode
  auto_run?: boolean
}

export interface ScanInboxResult {
  imported: number
  skipped: number
  projects: ProductionProject[]
}

export const listProjects = (params?: { channel_id?: number; status?: string; content_type?: string }) => {
  const search = new URLSearchParams()
  if (params?.channel_id) search.set('channel_id', String(params.channel_id))
  if (params?.status) search.set('status', params.status)
  if (params?.content_type) search.set('content_type', params.content_type)
  return api<ProductionProject[]>(`/projects${search.toString() ? `?${search}` : ''}`)
}

export const getProject = (id: number) => api<ProductionProject>(`/projects/${id}`)

export const createProject = (formData: FormData) =>
  api<ProductionProject>('/projects', { method: 'POST', body: formData })

export const createRandomHealingProject = (input: RandomHealingInput = {}) =>
  api<ProductionProject>('/projects/random-healing', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const createPhysicsASMRProject = (input: PhysicsASMRInput = {}) =>
  api<ProductionProject>('/projects/physics-asmr', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const getFlowStatus = () => api<FlowStatus>('/projects/flow-status')

export const createAIStoryProject = (input: AIStoryInput = {}) =>
  api<ProductionProject>('/projects/ai-story', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const getExplainerStatus = () =>
  api<ExplainerEngineStatus>('/projects/explainer-status')

export const listExplainerStyles = (priorityOnly?: boolean) => {
  const search = new URLSearchParams()
  if (priorityOnly !== undefined) search.set('priority_only', String(priorityOnly))
  return api<ExplainerStyleInfo[]>(
    `/projects/explainer-styles${search.toString() ? `?${search}` : ''}`,
  )
}

export const getExplainerRadar = (limit?: number) => {
  const search = new URLSearchParams()
  if (limit !== undefined) search.set('limit', String(limit))
  return api<BenchmarkVideoIdea[]>(
    `/projects/explainer-radar${search.toString() ? `?${search}` : ''}`,
  )
}

export const createExplainer3DProject = (payload: Explainer3DCreatePayload = {}) =>
  api<ProductionProject>('/projects/explainer-3d', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

export const scanInboxProjects = (params?: { channel_id?: number; auto_run?: boolean }) =>
  api<ScanInboxResult>('/projects/scan-inbox', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params ?? {}),
  })

export const runProject = (id: number, resumeAfterScript = false) =>
  api<ProductionProject>(`/projects/${id}/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ resume_after_script: resumeAfterScript }),
  })

export const patchProjectScript = (
  id: number,
  payload: {
    title?: string
    script_json?: Record<string, unknown>
    social_package?: SocialPackage
    scenes?: Array<Partial<ProjectScene> & { scene_index: number }>
  },
) =>
  api<ProductionProject>(`/projects/${id}/script`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

export const uploadSceneAsset = (projectId: number, sceneId: number, file: File) => {
  const form = new FormData()
  form.append('file', file)
  return api<ProductionProject>(`/projects/${projectId}/scenes/${sceneId}/upload-asset`, {
    method: 'POST',
    body: form,
  })
}

export const approveProject = (id: number, reason: string) =>
  api<ProductionProject>(`/projects/${id}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reason }),
  })

export const rejectProject = (id: number, reason = '') =>
  api<ProductionProject>(`/projects/${id}/reject`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reason }),
  })

export const deleteProject = (id: number) =>
  api<void>(`/projects/${id}`, { method: 'DELETE' })

// Dashboard
export const getDashboardStats = (days = 30) =>
  api<DashboardStats>(`/dashboard/stats?days=${days}`)

// Schedules
export const listSchedules = () => api<Schedule[]>('/schedules', withSchedulerAuth())
export const createSchedule = (input: ScheduleCreate) =>
  api<Schedule>('/schedules', withSchedulerAuth({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) }))
export const getSchedule = (id: number) => api<Schedule>(`/schedules/${id}`, withSchedulerAuth())
export const updateSchedule = (id: number, input: ScheduleUpdate) =>
  api<Schedule>(`/schedules/${id}`, withSchedulerAuth({ method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input) }))
export const deleteSchedule = (id: number) => api<void>(`/schedules/${id}`, withSchedulerAuth({ method: 'DELETE' }))
export const listScheduleLogs = (scheduleId: number, limit = 50) =>
  api<ScheduleLog[]>(`/schedules/${scheduleId}/logs?limit=${limit}`, withSchedulerAuth())
export const startScheduler = () => api<{ status: string }>('/schedules/start', withSchedulerAuth({ method: 'POST' }))
export const stopScheduler = () => api<{ status: string }>('/schedules/stop', withSchedulerAuth({ method: 'POST' }))
export const getSchedulerStatus = () => api<SchedulerStatus>('/schedules/status', withSchedulerAuth())

// Phase 2: Command Center, Automation Rules, Trends & Product Queue
export type AutomationKind =
  | 'storybook_factory'
  | 'healing_random'
  | 'inbox_watch'
  | 'product_queue'
  | 'trend_video'
  | 'physics_asmr'
  | 'ai_visual_story'
  | 'explainer_3d'
export type TrendStatus = 'new' | 'queued' | 'produced' | 'dismissed'
export type QueueItemStatus = 'queued' | 'processing' | 'done' | 'failed'

export interface AdminSummary {
  pending_review_count: number
  running_count: number
  today_created: number
  today_approved: number
  new_trends_count: number
  queued_products_count: number
  active_rules_count: number
  pending_archival_count: number
}

export interface DigestFailureItem {
  id: number
  title: string
  content_type?: string
  error?: string | null
  updated_at?: string
}

export interface DigestReadyItem {
  id: number
  title: string
  content_type: string
  channel_name?: string
  aspect_ratio?: string
  qa_score?: number | null
  thumbnail_url?: string | null
  created_at?: string
}

export interface DailyDigest {
  digest_date: string
  projects_created_24h: number
  pending_review_count: number
  approved_today: number
  failed_24h: number
  healing_count_24h: number
  product_count_24h: number
  trend_count_24h: number
  new_trends_count: number
  queued_products_count: number
  active_rules_count: number
  pending_archival_count: number
  estimated_review_minutes: number
  recent_failures: DigestFailureItem[]
  ready_items: DigestReadyItem[]
  notified_at?: string | null
  telegram_configured?: boolean
  discord_configured?: boolean
}

export interface NotifyDigestResult {
  sent: boolean
  channels: string[]
  detail: string
}

export interface AutomationRule {
  id: number
  name: string
  channel_id: number
  channel_name?: string
  kind: AutomationKind | string
  cron: string
  enabled: boolean
  videos_per_run: number
  aspect_ratio: string
  language: string
  voice_enabled: boolean
  approval_mode: string
  config_json: Record<string, unknown>
  last_run_at: string | null
  next_run_at: string | null
  last_status: string | null
  last_error: string | null
  created_at?: string
  updated_at?: string
}

export interface AutomationRuleCreate {
  name: string
  channel_id: number
  kind: AutomationKind | string
  cron?: string
  enabled?: boolean
  videos_per_run?: number
  aspect_ratio?: string
  language?: string
  voice_enabled?: boolean
  approval_mode?: string
  config_json?: Record<string, unknown>
}

export type AutomationRuleUpdate = Partial<AutomationRuleCreate>

export interface RunAutomationRuleResult {
  rule_id?: number
  status?: string
  created_count?: number
  project_ids?: number[]
  projects?: ProductionProject[]
  detail?: string
  [key: string]: unknown
}

export interface TrendTopic {
  id: number
  source: string
  region: string
  title: string
  summary: string
  url: string
  category: string
  score: number
  status: TrendStatus | string
  project_id: number | null
  discovered_at: string
}

export interface DiscoverTrendsInput {
  regions?: string[]
  include_rss?: boolean
  custom_feeds?: string[]
  limit_per_source?: number
}

export interface DiscoverTrendsResult {
  added: number
  total_fetched: number
  blocked_count?: number
  topics: TrendTopic[]
}

export interface ProduceTrendInput {
  channel_id?: number
  aspect_ratio?: '9:16' | '16:9' | '1:1'
  language?: 'vi' | 'en'
  duration_s?: number
  approval_mode?: ApprovalMode
  auto_run?: boolean
}

export interface ProductQueueItem {
  id: number
  channel_id: number
  channel_name?: string
  product_name: string
  price: string
  highlights: string
  product_url: string
  image_paths: string[]
  image_urls?: string[]
  priority: number
  status: QueueItemStatus | string
  project_id: number | null
  error: string | null
  created_at?: string
  updated_at?: string
}

export const getAdminSummary = () => api<AdminSummary>('/automation/admin-summary')

export const getDailyDigest = () => api<DailyDigest>('/automation/digest')

export const notifyDailyDigest = () =>
  api<NotifyDigestResult>('/automation/digest/notify', { method: 'POST' })

export const listAutomationRules = () => api<AutomationRule[]>('/automation/rules')

export const createAutomationRule = (input: AutomationRuleCreate) =>
  api<AutomationRule>('/automation/rules', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const updateAutomationRule = (id: number, input: AutomationRuleUpdate) =>
  api<AutomationRule>(`/automation/rules/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const deleteAutomationRule = (id: number) =>
  api<void>(`/automation/rules/${id}`, { method: 'DELETE' })

export const runAutomationRuleNow = (id: number) =>
  api<RunAutomationRuleResult>(`/automation/rules/${id}/run-now`, { method: 'POST' })

export const listTrends = (params?: {
  status?: string
  region?: string
  source?: string
  category?: string
}) => {
  const search = new URLSearchParams()
  if (params?.status) search.set('status', params.status)
  if (params?.region) search.set('region', params.region)
  if (params?.source) search.set('source', params.source)
  if (params?.category) search.set('category', params.category)
  return api<TrendTopic[]>(`/automation/trends${search.toString() ? `?${search}` : ''}`)
}

export const discoverTrends = (input: DiscoverTrendsInput = {}) =>
  api<DiscoverTrendsResult>('/automation/trends/discover', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const produceTrendVideo = (id: number, input: ProduceTrendInput = {}) =>
  api<ProductionProject | { project: ProductionProject; topic?: TrendTopic }>(
    `/automation/trends/${id}/produce`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    },
  )

export const dismissTrend = (id: number) =>
  api<TrendTopic>(`/automation/trends/${id}/dismiss`, { method: 'POST' })

export const listProductQueue = (status?: string) => {
  const search = new URLSearchParams()
  if (status) search.set('status', status)
  return api<ProductQueueItem[]>(
    `/automation/product-queue${search.toString() ? `?${search}` : ''}`,
  )
}

export const addProductQueueItem = (formData: FormData) =>
  api<ProductQueueItem>('/automation/product-queue', {
    method: 'POST',
    body: formData,
  })

export const deleteProductQueueItem = (id: number) =>
  api<void>(`/automation/product-queue/${id}`, { method: 'DELETE' })

// Phase 3: OrbitReel MCN, Multi-Market Localization, 3-Layer Editorial & YouTube OAuth
export type MonetizationMode = 'adsense_ypp' | 'affiliate_cta' | 'dropship_cta'

export interface McnJourneyInfo {
  first_video_at: string | null
  elapsed_seconds: number
  milestone_label: string
}

export interface McnYppTargets {
  subscribers: number
  watch_hours: number
  shorts_views: number
}

export interface McnFleetChannel {
  id: number
  channel_id?: number
  name: string
  slug: string
  fleet_code: string
  market_region: string
  timezone: string
  niche: string
  target_format: string
  monetization_mode: MonetizationMode | string
  monetization_config?: Record<string, unknown>
  youtube_channel_id: string | null
  youtube_handle: string | null
  oauth_connected: boolean
  posting_schedule_label: string
  subscribers: number
  total_views: number
  long_views: number
  shorts_views: number
  watch_hours_365d: number
  shorts_views_90d: number
  live_video_count: number
  scheduled_video_count: number
  estimated_rpm_usd: number
  source?: string
  synced_at?: string | null
}

export interface McnOverview {
  journey: McnJourneyInfo
  ypp_targets: McnYppTargets
  aggregate: {
    subscribers: number
    total_views: number
    long_views: number
    shorts_views: number
    watch_hours_365d: number
    shorts_views_90d: number
    live_video_count: number
    scheduled_video_count: number
    estimated_rpm_usd?: number
    estimated_monthly_revenue_usd?: number
  }
  fleet: McnFleetChannel[]
  editorial: {
    auto_approved: number
    needs_review: number
    rejected: number
  }
  oauth_configured: boolean
}

export interface SeedFleetResult {
  created?: number
  channels?: Channel[]
  fleet?: Channel[]
  [key: string]: unknown
}

export interface LocalizeBatchInput {
  master_topic: string
  topic_summary?: string
  channel_ids: number[]
  target_format?: 'shorts' | 'longform' | 'hybrid'
  auto_run?: boolean
}

export interface LocalizeBatchResult {
  created?: number
  projects: ProductionProject[]
}

export interface EditorialAuditItem {
  id: number
  project_id: number | null
  project_title?: string | null
  trend_topic_id: number | null
  trend_title?: string | null
  stage: string
  topic_score: number
  rpm_score: number
  safety_score: number
  policy_flags: string[]
  decision: string
  reasoning: string
  created_at?: string
}

export interface PublishQueueItem {
  id: number
  project_id: number | null
  output_id: number | null
  channel_id: number
  channel_name?: string
  market_region?: string
  platform: string
  remote_video_id: string | null
  remote_url: string | null
  title: string
  visibility: string
  scheduled_publish_at: string | null
  published_at: string | null
  status: string
  error: string | null
  created_at?: string
}

export interface YouTubeOAuthStatus {
  oauth_configured: boolean
  client_secrets_path: string
  redirect_uri: string
  channels: Array<{
    channel_id: number
    name: string
    fleet_code?: string
    market_region?: string
    youtube_channel_id: string | null
    youtube_handle: string | null
    oauth_connected: boolean
  }>
}

export interface ChannelCommentItem {
  id: number
  channel_id: number
  channel_name?: string
  market_region?: string
  fleet_code?: string
  remote_video_id: string
  video_title: string
  remote_comment_id: string
  author_name: string
  text: string
  published_at: string | null
  ai_suggested_reply: string
  reply_status: 'new' | 'replied' | 'ignored' | string
  replied_at: string | null
}

export const getMcnOverview = () => api<McnOverview>('/mcn/overview')

export const seedFleetChannels = () =>
  api<SeedFleetResult | Channel[]>('/mcn/seed-fleet', { method: 'POST' })

export const createLocalizedBatch = (input: LocalizeBatchInput) =>
  api<LocalizeBatchResult | ProductionProject[]>('/mcn/localize-batch', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const listEditorialAudits = (params?: { stage?: string; decision?: string; limit?: number }) => {
  const search = new URLSearchParams()
  if (params?.stage) search.set('stage', params.stage)
  if (params?.decision) search.set('decision', params.decision)
  if (params?.limit) search.set('limit', String(params.limit))
  return api<EditorialAuditItem[]>(`/mcn/audits${search.toString() ? `?${search}` : ''}`)
}

export const listPublishQueue = (params?: { channel_id?: number; status?: string }) => {
  const search = new URLSearchParams()
  if (params?.channel_id) search.set('channel_id', String(params.channel_id))
  if (params?.status) search.set('status', params.status)
  return api<PublishQueueItem[]>(`/mcn/publish-queue${search.toString() ? `?${search}` : ''}`)
}

export const updateChannelMonetization = (
  channelId: number,
  input: {
    monetization_mode: MonetizationMode | string
    monetization_config?: Record<string, unknown>
  },
) =>
  api<Channel>(`/mcn/channels/${channelId}/monetization`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const getYouTubeStatus = () => api<YouTubeOAuthStatus>('/youtube/status')

export const getYouTubeAuthUrl = (channelId: number) =>
  api<{ url: string; auth_url?: string }>(`/youtube/auth-url/${channelId}`)

export const syncYouTubeMetrics = (channelId?: number) =>
  api<{ synced: number; snapshots?: unknown[]; detail?: string }>(
    `/youtube/sync${channelId ? `?channel_id=${channelId}` : ''}`,
    { method: 'POST' },
  )

export const publishProjectToYouTube = (
  projectId: number,
  input?: { scheduled_publish_at?: string; dry_run?: boolean },
) =>
  api<PublishQueueItem>(`/youtube/publish/${projectId}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input ?? {}),
  })

export const listChannelComments = (params?: { channel_id?: number; status?: string }) => {
  const search = new URLSearchParams()
  if (params?.channel_id) search.set('channel_id', String(params.channel_id))
  if (params?.status) search.set('status', params.status)
  return api<ChannelCommentItem[]>(
    `/youtube/comments${search.toString() ? `?${search}` : ''}`,
  )
}

export const syncChannelComments = (channelId?: number) =>
  api<{ synced: number; added?: number; detail?: string }>(
    `/youtube/comments/sync${channelId ? `?channel_id=${channelId}` : ''}`,
    { method: 'POST' },
  )

export const suggestCommentReply = (commentId: number) =>
  api<ChannelCommentItem>(`/youtube/comments/${commentId}/suggest-reply`, { method: 'POST' })

export const replyToComment = (commentId: number, replyText: string) =>
  api<ChannelCommentItem>(`/youtube/comments/${commentId}/reply`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reply_text: replyText }),
  })

export const ignoreComment = (commentId: number) =>
  api<ChannelCommentItem>(`/youtube/comments/${commentId}/ignore`, { method: 'POST' })

// Phase 4: Commerce Offers, 5-Platform Publishers, CTR Thumbnails, Export Bundle & Maintenance
export type OfferNetwork = 'amazon' | 'shopee' | 'tiktok_shop' | 'dropship' | 'saas' | 'custom'

export interface MonetizationOffer {
  id: number
  channel_id: number | null
  channel_name?: string | null
  name: string
  network: OfferNetwork | string
  slug: string
  destination_url: string
  cta_text: string
  disclosure_text: string
  market_region: string
  active: boolean
  click_count: number
  last_clicked_at: string | null
  tracked_url?: string
  created_at?: string
  updated_at?: string
}

export interface MonetizationOfferCreate {
  channel_id?: number | null
  name: string
  network: OfferNetwork | string
  slug?: string
  destination_url: string
  cta_text?: string
  disclosure_text?: string
  market_region?: string
  active?: boolean
}

export type MonetizationOfferUpdate = Partial<MonetizationOfferCreate>

export interface PublisherStatus {
  platform: string
  name?: string
  label?: string
  configured?: boolean
  authenticated?: boolean
  connected?: boolean
  detail?: string
  [key: string]: unknown
}

export interface MaintenanceStatus {
  backup_count: number
  latest_backup_at: string | null
  cache_mb: number
  out_mb: number
  free_disk_gb: number
  backup_dir: string
}

export interface RunMaintenanceResult {
  backup?: {
    backup_path: string
    size_bytes: number
    total_backups: number
    pruned: number
  }
  cleanup?: {
    removed_files: number
    freed_bytes: number
  }
  backup_path?: string
  removed_files?: number
  freed_bytes?: number
  [key: string]: unknown
}

export const listOffers = (params?: { channel_id?: number; active?: boolean }) => {
  const search = new URLSearchParams()
  if (params?.channel_id) search.set('channel_id', String(params.channel_id))
  if (params?.active !== undefined) search.set('active', String(params.active))
  return api<MonetizationOffer[]>(`/commerce/offers${search.toString() ? `?${search}` : ''}`)
}

export const createOffer = (input: MonetizationOfferCreate) =>
  api<MonetizationOffer>('/commerce/offers', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const updateOffer = (id: number, input: MonetizationOfferUpdate) =>
  api<MonetizationOffer>(`/commerce/offers/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const deleteOffer = (id: number) =>
  api<void>(`/commerce/offers/${id}`, { method: 'DELETE' })

export const listPublishersStatus = () => api<PublisherStatus[]>('/commerce/publishers')

export const getProjectExportBundleUrl = (projectId: number) =>
  `${BASE}/commerce/projects/${projectId}/export-bundle`

export async function downloadProjectExportBundle(projectId: number): Promise<string> {
  const res = await fetch(getProjectExportBundleUrl(projectId), withApiKeyHeaders({ method: 'POST' }))
  if (!res.ok) {
    throw new ApiError(res.status, await res.text())
  }
  const blob = await res.blob()
  const disp = res.headers.get('content-disposition') || ''
  const match = disp.match(/filename="?([^";]+)"?/i)
  const filename = match?.[1] || `orbitreel_project_${projectId}.zip`
  const objectUrl = window.URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = objectUrl
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.URL.revokeObjectURL(objectUrl)
  return filename
}

export const regenerateProjectThumbnail = (
  projectId: number,
  input?: { headline?: string; badge_text?: string },
) =>
  api<{ thumbnail_url: string; path: string }>(
    `/commerce/projects/${projectId}/regenerate-thumbnail`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input ?? {}),
    },
  )

export const getMaintenanceStatus = () => api<MaintenanceStatus>('/commerce/maintenance/status')

export const runMaintenanceNow = () =>
  api<RunMaintenanceResult>('/commerce/maintenance/run', { method: 'POST' })


// Xưởng Hoạt Hình · Sổ Chuyện (Storybook)
export type StoryLanguage = 'vi' | 'en' | 'ja'
export type StoryEngineStyle = 'sketchbook_2d' | 'neo_brutalist_chibi' | 'explainer_3d'
export type SketchPreset = 'colored_pencil' | 'graphite_pencil' | 'inked_cartoon'
export type StorybookStatus = 'queued' | 'in_progress' | 'done' | 'failed' | 'archived'

export interface StorybookEntry {
  id: number
  title: string
  premise: string
  category: string
  language: StoryLanguage
  aspect_ratio: '9:16' | '16:9'
  duration_s: number
  engine_style: StoryEngineStyle
  explainer_slug: string
  brand_label: string
  reference_url: string
  channel_id: number | null
  priority: number
  status: StorybookStatus
  project_id: number | null
  last_score: number | null
  notes_json: Record<string, unknown>
}

export type StorybookInput = Partial<Omit<StorybookEntry, 'id' | 'status' | 'project_id' | 'last_score'>> & {
  title: string
  status?: StorybookStatus
  duration_mode?: 'auto' | 'custom'
  sketch_preset?: SketchPreset
  use_veo_hook?: boolean
}

export interface StorybookListParams {
  status?: string
  language?: string
  engine_style?: string
}

export const listStorybook = (params: StorybookListParams = {}) => {
  const qs = new URLSearchParams()
  if (params.status) qs.set('status', params.status)
  if (params.language) qs.set('language', params.language)
  if (params.engine_style) qs.set('engine_style', params.engine_style)
  const q = qs.toString()
  return api<StorybookEntry[]>(`/storybook${q ? `?${q}` : ''}`)
}

export const createStorybookEntry = (input: StorybookInput) =>
  api<StorybookEntry>('/storybook', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export const discoverStorybook = () =>
  api<{ created: number; items: StorybookEntry[] }>('/storybook/discover', { method: 'POST' })

export const updateStorybookEntry = (id: number, patch: Partial<StorybookInput> & { status?: StorybookStatus }) =>
  api<StorybookEntry>(`/storybook/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(patch),
  })

export const deleteStorybookEntry = (id: number) => api<void>(`/storybook/${id}`, { method: 'DELETE' })

export const startStorybookEntry = (
  id: number,
  options?: { sketch_preset?: SketchPreset; use_veo_hook?: boolean },
) =>
  api<{ story: StorybookEntry; project: ProductionProject }>(`/storybook/${id}/start`, {
    method: 'POST',
    ...(options
      ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(options) }
      : {}),
  })

export interface DailyMissionResult {
  launched: number
  replenished: number
  items: Array<{
    channel_id: number
    channel_name: string
    story: StorybookEntry
    project: ProductionProject
  }>
}

export const runDailyMission = (options?: { max_per_channel?: number; include_vi_demo?: boolean }) =>
  api<DailyMissionResult>('/storybook/daily-mission', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(options ?? {}),
  })

export interface EvolutionTopPerformer {
  id: number
  title: string
  language: string
  engine_style: string
  last_score: number | null
  evolution_action: string | null
}

export interface EvolutionSummary {
  total_stories: number
  queued: number
  in_progress: number
  done: number
  failed: number
  evolved_generated: number
  avg_gatekeeper_score: number | null
  total_channel_views: number
  total_subscribers: number
  shorts_quota_saved_units: number
  top_performers: EvolutionTopPerformer[]
}

export interface EvolutionResult {
  evaluated: number
  created: number
  actions: Record<string, number>
  items: StorybookEntry[]
}

export const getEvolutionSummary = () => api<EvolutionSummary>('/storybook/evolution-summary')

export const evolveStorybook = (options?: { channel_id?: number; max_new?: number }) =>
  api<EvolutionResult>('/storybook/evolve', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(options ?? {}),
  })

export interface LiveTrackerSummary {
  total_views: number
  total_likes: number
  total_comments: number
  total_subscribers: number
  total_videos: number
  avg_engagement_rate: number
  connected_channels: number
}

export interface LiveTrackerGeoItem {
  country: string
  views: number
  share_pct: number
}

export interface AnalyticsRetention {
  average_view_duration_s: number
  average_view_percentage: number
  source?: string
}

export interface Ypp2027DecisionGate6w {
  shorts_retention_target: number
  long_retention_target: number
  subs_per_1k_views_target: number
  current_avg_view_percentage?: number
  current_shorts_retention?: number
  current_long_retention?: number
  current_subs_per_1k_views?: number
}

export interface Ypp2027Progress {
  fan_funding_subs_target: number
  full_subs_target: number
  watch_hours_target: number
  shorts_views_90d_target: number
  current_subs?: number
  current_watch_hours?: number
  current_shorts_views_90d?: number
  fan_funding_subs_pct?: number
  full_subs_pct?: number
  watch_hours_pct?: number
  shorts_views_90d_pct?: number
  decision_gate_6w?: Ypp2027DecisionGate6w
}

export interface SystemAlertItem {
  id: number
  severity: 'info' | 'warning' | 'error' | 'critical' | string
  category: string
  title: string
  detail: string
  resolved: boolean
  resolved_at?: string | null
  created_at: string
}

export interface DiskUsageDirectory {
  path: string
  bytes: number
  mb: number
  gb: number
}

export interface DiskUsageReport {
  disk_cap_gb: number
  total_bytes: number
  total_mb: number
  total_gb: number
  usage_pct: number
  over_cap: boolean
  directories: Record<string, DiskUsageDirectory>
}

export interface DiskCleanupResult {
  removed_files: number
  freed_bytes: number
  preserved_final_count?: number
  by_root?: Record<string, { removed_files: number; freed_bytes: number }>
  disk_usage?: DiskUsageReport
}

export interface CreativeIdeaSource {
  title?: string
  url?: string
  note?: string
}

export interface CreativeIdeaItem {
  id: number
  channel_id: number
  pillar: 'probability_visual' | 'algorithm_race' | 'what_if_physics' | string
  title: string
  hook_question: string
  hypothesis: string
  simulation_spec_json: Record<string, unknown>
  sources_json: Array<string | CreativeIdeaSource>
  brand_safety_score: number
  status: string
  created_at?: string
  updated_at?: string
}

export interface CreativeIdeaCreateInput {
  channel_id: number
  pillar: string
  title: string
  hook_question: string
  hypothesis?: string
  simulation_spec_json?: Record<string, unknown>
  sources_json: Array<string | CreativeIdeaSource>
}

export interface ProductionJobSummary {
  total_projects?: number
  awaiting_review?: number
  approved?: number
  rejected?: number
  running?: number
  queued?: number
  failed?: number
  done?: number
  published_count?: number
  active_leases?: number
  needs_reconcile?: number
}

export interface LiveTrackerChannel {
  channel_id: number
  name: string
  fleet_code: string
  market_region: string
  youtube_handle: string
  subscribers: number
  total_views: number
  total_likes: number
  video_count: number
  avg_views_per_video: number
  top_video_title: string
  top_video_views: number
  top_geographies?: LiveTrackerGeoItem[]
  target_market_share_pct?: number
  retention?: AnalyticsRetention
  average_view_duration_s?: number
  average_view_percentage?: number
  ypp_2027?: Ypp2027Progress
}

export interface LiveTrackerVideo {
  video_id: string
  channel_id: number
  channel_name: string
  fleet_code: string
  market_region: string
  youtube_handle: string
  title: string
  published_at: string
  thumbnail_url: string
  youtube_url: string
  views: number
  likes: number
  comments: number
  engagement_rate: number
  category: string
}

export interface LiveTrackerCategory {
  category: string
  video_count: number
  total_views: number
  avg_views: number
  total_likes: number
  avg_engagement_rate: number
  is_winner: boolean
}

export interface LiveTrackerRecommendation {
  mode: string
  title_en: string
  title_ja: string
  reason: string
  expected_hook: string
}

export interface LiveTrackerPipeline {
  done: number
  running: number
  queued: number
  failed: number
  total_outputs: number
}

export interface YoutubeLiveTrackerResponse {
  synced_at: string
  summary: LiveTrackerSummary
  channels: LiveTrackerChannel[]
  videos: LiveTrackerVideo[]
  category_performance: LiveTrackerCategory[]
  recommendations: LiveTrackerRecommendation[]
  pipeline_progress: LiveTrackerPipeline
  active_alerts?: SystemAlertItem[]
  disk_usage?: DiskUsageReport
  job_summary?: ProductionJobSummary
  ypp_2027?: Ypp2027Progress
}

export const getYoutubeLiveTracker = (refresh = false) =>
  api<YoutubeLiveTrackerResponse>(`/youtube/live-tracker${refresh ? '?refresh=true' : ''}`)

export interface YouTubeReconcileResult {
  total_channels?: number
  total_fetched?: number
  created?: number
  updated?: number
  results?: Array<Record<string, unknown>>
}

export const reconcileYouTube = () =>
  api<YouTubeReconcileResult>('/youtube/reconcile', { method: 'POST' })

export const getSystemAlerts = async (): Promise<SystemAlertItem[]> => {
  const res = await api<{ items?: SystemAlertItem[]; total?: number } | SystemAlertItem[]>('/alerts')
  return Array.isArray(res) ? res : (res.items ?? [])
}

export const resolveSystemAlert = (id: number) =>
  api<SystemAlertItem>(`/alerts/${id}/resolve`, { method: 'POST' })

export const getDiskUsage = () => api<DiskUsageReport>('/outputs/disk-usage')

export const cleanupIntermediateDisk = () =>
  api<DiskCleanupResult>('/outputs/cleanup-disk', { method: 'POST' })

export const getResearchIdeas = async (channelId?: number): Promise<CreativeIdeaItem[]> => {
  const res = await api<{ items?: CreativeIdeaItem[]; total?: number } | CreativeIdeaItem[]>(
    `/research/ideas${channelId ? `?channel_id=${channelId}` : ''}`,
  )
  return Array.isArray(res) ? res : (res.items ?? [])
}

export const createResearchIdea = (input: CreativeIdeaCreateInput) =>
  api<CreativeIdeaItem>('/research/ideas', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })

export interface PromoteResearchIdeaResponse {
  idea?: CreativeIdeaItem
  project?: ProductionProject
  project_id?: number
}

export const promoteResearchIdea = async (ideaId: number): Promise<ProductionProject> => {
  const res = await api<PromoteResearchIdeaResponse | ProductionProject>(
    `/research/ideas/${ideaId}/promote`,
    { method: 'POST' },
  )
  if ('project' in res && res.project) {
    return res.project
  }
  if ('project_id' in res && typeof res.project_id === 'number' && !('id' in res)) {
    return { ...(res as unknown as ProductionProject), id: res.project_id }
  }
  return res as ProductionProject
}

export interface Autopilot12hStatus {
  enabled: boolean
  interval_hours: number
  schedule_hours_vn: number[]
  last_asmr_run_at: string | null
  last_flow_run_date: string | null
  next_run_at?: string | null
  next_asmr_item: {
    key: string
    mode: string
    title_en: string
    title_ja: string
  }
  next_flow_topic: {
    slug: string
    theme: string
    example_en: string
    example_ja: string
  }
  history: Array<{
    ts: string
    kind: string
    mode_or_topic: string
    us_url: string | null
    jp_url: string | null
    status: string
    error: string | null
  }>
}

export const getAutopilot12hStatus = () => api<Autopilot12hStatus>('/automation/autopilot-12h')

export const toggleAutopilot12h = (enabled: boolean) =>
  api<Autopilot12hStatus>('/automation/autopilot-12h', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ enabled }),
  })

export const triggerAutopilot12hNow = () =>
  api<{ started: boolean; message: string }>('/automation/autopilot-12h/run-now', {
    method: 'POST',
  })

export interface DistributionPlatformCounts {
  queued: number
  scheduled: number
  published: number
}

export interface DistributionQueueItem {
  id: string
  platform: string
  content_kind: string
  title: string
  status: string
  scheduled_at: string | null
  video_path: string
  copy_preview: string
  remote_url: string | null
  created_at: string
}

export interface DistributionQueueResponse {
  platform_counts: Record<string, DistributionPlatformCounts>
  queue_items: DistributionQueueItem[]
  offers_summary: {
    total_offers: number
    active_offers: number
    total_clicks: number
  }
  monetization_auto_inject: boolean
}

export const getDistributionQueue = () => api<DistributionQueueResponse>('/distribution/queue')

export const toggleCommerceAutoInject = (enabled: boolean) =>
  api<{ monetization_auto_inject: boolean }>('/distribution/commerce-settings', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ monetization_auto_inject: enabled }),
  })

export type FlowActionType = 'veo_i2v' | 'veo_extend_chain' | 'local_sim_cutaway'
export type FlowFormatMode = 'short_3d' | 'hybrid_longform'
export type FlowScheduleSlot = 'daily_50cr' | 'weekend_longform' | 'adhoc'
export type FlowChannelRotation = 'alternate' | 'US' | 'JP'
export type FlowVerdict = 'STRONG_GO' | 'REVISE' | 'REJECT'

export interface FlowArchetypeInfo {
  id: string
  label: string
  description: string
  ideal_for: string
}

export interface FlowResearchSignal {
  signal_id: string
  source: 'youtube_outlier' | 'google_trends' | 'reddit_community' | 'channel_memory'
  market_region: 'US' | 'JP'
  title: string
  summary: string
  url: string
  query: string
  views: number
  subscribers: number
  outlier_ratio: number
  views_per_day: number
  engagement_rate: number
  published_at: string
}

export interface FlowTopicCandidate {
  topic_id: string
  market_region: 'US' | 'JP'
  archetype: string
  archetype_label: string
  title: string
  hook_question: string
  logline: string
  character_name: string
  character_role: string
  character_visual: string
  location_1_name: string
  location_1_lighting: string
  location_2_name: string
  location_2_lighting: string
  sequel_hook: string
  recommended_format: FlowFormatMode
  evidence_refs: string[]
  verdict: FlowVerdict
  overall_score: number
  hook_2s_score: number
  retention_replay_score: number
  veo_feasibility_score: number
  series_potential_score: number
  audience_fit_score: number
  brand_safety_score: number
  policy_flags: string[]
  strengths: string[]
  weaknesses: string[]
  veo_risks: string[]
  improvement_tip: string
  evidence_alignment: string
  verdict_rationale: string
  evaluator_unit: string
  evaluated_at: string
  why_it_works: string
}

export interface FlowTopicResearchReport {
  status: 'ok' | 'unavailable'
  status_message: string
  market_region: 'US' | 'JP'
  researched_at: string
  evaluator_unit: string
  source_status: Record<string, string>
  raw_signals: FlowResearchSignal[]
  approved_candidates: FlowTopicCandidate[]
  rejected_candidates: FlowTopicCandidate[]
  candidates: FlowTopicCandidate[]
  archetypes: FlowArchetypeInfo[]
}

export interface FlowDailyAutoprepConfig {
  daily_autoprep_enabled: boolean
  daily_prep_hour: number
  daily_prep_minute: number
  channel_rotation: FlowChannelRotation
  preferred_archetype: string
  use_ai_discovery: boolean
  last_daily_prep_date: string | null
  last_daily_region: 'US' | 'JP' | null
}

export interface FlowRunDailyResponse {
  created: boolean
  reason: string
  detail?: string
  today_date: string
  pack: FlowSeriesPack | null
}

export interface FlowCharacterAnchor {
  name: string
  role: string
  ref_tag: string
  immutable_descriptor: string
  image_prompt: string
  negative_prompt: string
}

export interface FlowLocationAnchor {
  id: string
  name: string
  ref_tag: string
  lighting_palette: string
  image_prompt: string
}

export interface FlowUsageStep {
  step_number: number
  title: string
  detail: string
  tip: string
}

export interface FlowScenePrompt {
  scene_number: number
  chapter: string
  title: string
  duration_s: number
  credit_cost: number
  flow_action_type: FlowActionType
  required_refs: string[]
  location_ref_id: string
  keyframe_prompt: string
  flow_video_prompt: string
  camera_motion: string
  continuity_note: string
  narration_script: string
  completed: boolean
}

export interface FlowSeriesPack {
  id: string
  week_label: string
  episode_number: number
  channel_id: number
  market_region: 'US' | 'JP'
  language: 'en-US' | 'ja'
  aspect_ratio: '9:16' | '16:9'
  format_mode: FlowFormatMode
  series_slug: string
  title: string
  logline: string
  credit_estimate: number
  flow_clip_count: number
  contains_synthetic_media: boolean
  generation_source: 'curated_template' | 'gemini'
  schedule_slot: FlowScheduleSlot
  target_date: string
  archetype: string
  topic_score: number
  verdict: string
  evaluator_unit: string
  sequel_hook: string
  created_at: string
  character_anchor: FlowCharacterAnchor
  location_anchors: FlowLocationAnchor[]
  usage_guide: FlowUsageStep[]
  scenes: FlowScenePrompt[]
}

export interface FlowCreditBudget {
  daily_limit: number
  monthly_reserve_limit: number
  veo_clip_cost: number
  planned_credits_this_week: number
  completed_credits_this_week: number
  active_packs_count: number
  today_date: string
  today_daily_pack_id: string | null
  today_daily_region: 'US' | 'JP' | null
  today_daily_planned_credits: number
  today_daily_completed_credits: number
  today_daily_done: boolean
  month_label: string
  month_longform_planned_credits: number
  month_longform_completed_credits: number
  month_longform_packs_count: number
}

export interface FlowSeriesListResponse {
  items: FlowSeriesPack[]
  total: number
  budget: FlowCreditBudget
  autoprep: FlowDailyAutoprepConfig
  archetypes: FlowArchetypeInfo[]
  default_usage_guide: FlowUsageStep[]
}

export const getFlowSeriesList = (marketRegion?: 'US' | 'JP') => {
  const qs = marketRegion ? `?market_region=${encodeURIComponent(marketRegion)}` : ''
  return api<FlowSeriesListResponse>(`/flow-studio/series${qs}`)
}

export const generateFlowSeries = (payload: {
  market_region: 'US' | 'JP'
  format_mode: FlowFormatMode
  theme_hint?: string
  use_ai?: boolean
  archetype?: string
  schedule_slot?: FlowScheduleSlot
  topic_candidate?: FlowTopicCandidate
}) =>
  api<FlowSeriesPack>('/flow-studio/series/generate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

export const discoverFlowTopics = (payload: {
  market_region: 'US' | 'JP'
  archetype?: string
  format_mode: FlowFormatMode
  keyword?: string
  limit?: number
}) =>
  api<FlowTopicResearchReport>('/flow-studio/topics/discover', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

export const evaluateCustomFlowTopic = (payload: {
  title: string
  market_region: 'US' | 'JP'
  format_mode: FlowFormatMode
  notes?: string
}) =>
  api<FlowTopicCandidate>('/flow-studio/topics/evaluate-custom', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

export const updateFlowAutoprepConfig = (payload: Partial<FlowDailyAutoprepConfig>) =>
  api<FlowDailyAutoprepConfig>('/flow-studio/autoprep', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

export const runDailyFlowPrepNow = (force = false) =>
  api<FlowRunDailyResponse>('/flow-studio/autoprep/run-today', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ force }),
  })

export const toggleFlowSceneDone = (packId: string, sceneNumber: number, completed: boolean) =>
  api<FlowSeriesPack>(`/flow-studio/series/${encodeURIComponent(packId)}/scenes/${sceneNumber}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ completed }),
  })

export const deleteFlowSeries = (packId: string) =>
  api<{ deleted: boolean; id: string }>(`/flow-studio/series/${encodeURIComponent(packId)}`, {
    method: 'DELETE',
  })

// Satisfying Physics Engine (10-Min Admin Review & Format Bandit)
export interface SatisfyingFormatInfo {
  name: string
  family: string
  description: string
  default_palette?: number[][]
}

export interface ProduceSatisfyingInput {
  channel_id: number
  preferred_variant?: string | null
  seed?: number | null
  width?: number
  height?: number
  fps?: number
  duration_s?: number
}

export interface WeeklyFormatVariantStats {
  family: string
  video_count: number
  total_views: number
  avg_retention: number
  recommendation: 'keep' | 'explore' | 'pause' | 'insufficient_data' | string
}

export interface WeeklyFormatReport {
  channel_id: number
  window_days: number
  total_videos: number
  total_views: number
  avg_retention: number
  analytics_status: 'insufficient_data' | 'data_driven' | string
  recommendation: 'keep' | 'explore' | 'pause' | 'insufficient_data' | string
  variants: Record<string, WeeklyFormatVariantStats>
}

export const fetchSatisfyingFormats = () =>
  api<SatisfyingFormatInfo[]>('/projects/satisfying/formats')

export const produceSatisfyingProject = (payload: ProduceSatisfyingInput) =>
  api<ProductionProject>('/projects/satisfying/produce', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

export const selectProjectPackage = (projectId: number, optionIndex: number) =>
  api<ProductionProject>(`/projects/${projectId}/select-package`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ option_index: optionIndex }),
  })

export const fetchWeeklyFormatReport = (channelId: number) =>
  api<WeeklyFormatReport>(`/projects/satisfying/weekly-report?channel_id=${encodeURIComponent(String(channelId))}`)

// Content Hunter Brain (v3 Signal Drop & Brief Intake)
export interface HunterScoreBreakdown {
  outlier_signal: number
  visual_hook_2s: number
  escalation_climax: number
  zero_cost_render_fit: number
  brand_safety: number
  total: number
}

export interface HunterRawSignal {
  signal_id?: string
  source: string
  title: string
  url?: string | null
  summary?: string
  author_or_channel?: string
  market?: 'US' | 'JP' | string
  outlier_ratio?: number | null
  tags?: string[]
}

export interface HunterContentBrief {
  version?: string
  brief_id: string
  target_engine: 'juicy_asmr' | 'explainer_3d' | string
  template_id: string
  market: 'US' | 'JP' | string
  hook_concept: string
  escalation_arc: string
  climax_payoff: string
  curiosity_question?: string
  angle_type?: string
  cliche_penalty?: number
  audio_spec?: Record<string, unknown>
  render_params?: Record<string, unknown>
  sources?: HunterRawSignal[]
  score: HunterScoreBreakdown
  fingerprint?: string
  created_at?: string
}

export interface HunterIngestPayload {
  platform: string
  url: string
  notes?: string
  title?: string
  market?: string
}

export interface HunterIngestResponse {
  brief: HunterContentBrief
}

export interface HunterIntakeBriefPayload {
  channel_id: number
  brief: Record<string, unknown>
  run_worker?: boolean
  width?: number
  height?: number
  fps?: number
  duration_s?: number
}

export interface HunterIntakeBriefResponse {
  project_id: number
  job_id: number
  step_state: string
  project_status: string
  qa_report?: ProductionProject['qa_report']
}

export interface HunterFeedbackPayload {
  brief_id: string
  decision: 'approved' | 'rejected'
  reason?: string
  tags?: string[]
}

export interface HunterFeedbackResponse {
  ok: boolean
  brief_id: string
  decision: 'approved' | 'rejected' | string
}

export const ingestHunterSignal = (payload: HunterIngestPayload) =>
  api<HunterIngestResponse>('/projects/hunter/ingest', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

export const intakeHunterBrief = (payload: HunterIntakeBriefPayload) =>
  api<HunterIntakeBriefResponse>('/projects/hunter/intake-brief', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

export const submitHunterFeedback = (payload: HunterFeedbackPayload) =>
  api<HunterFeedbackResponse>('/projects/hunter/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })


