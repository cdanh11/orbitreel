import type { BadgeTone } from '../ui'
import type { CheckStatus } from '../../lib/api'

export const STATUS_DOT: Record<string, CheckStatus> = {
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

export const STATUS_LABELS: Record<string, string> = {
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

export const ACTIVE_STATUSES = new Set([
  'analyzing',
  'scripting',
  'sourcing',
  'rendering',
  'qa_checking',
])

export type CreationTab =
  | 'product'
  | 'physics_asmr'
  | 'ai_story'
  | 'explainer_3d'
  | 'healing'
  | 'inbox'
  | 'multimarket'
  | 'longform'

export type InspectorTab = 'preview' | 'storyboard' | 'analysis'

export type NotifyFn = (msg: string, tone?: 'success' | 'error' | 'info') => void

export function typeBadge(contentType: string): { label: string; tone: BadgeTone } {
  if (contentType === 'physics_asmr') return { label: '2D ASMR', tone: 'emerald' }
  if (contentType === 'ai_visual_story') return { label: 'AI Story', tone: 'violet' }
  if (contentType === 'explainer_3d') return { label: 'Explainer 3D', tone: 'violet' }
  if (contentType === 'healing_random') return { label: 'Healing', tone: 'emerald' }
  if (contentType === 'trend_video') return { label: 'Trend', tone: 'violet' }
  if (contentType === 'longform_video') return { label: 'Long 16:9', tone: 'violet' }
  return { label: 'Sản phẩm', tone: 'amber' }
}

export const CREATION_TAB_DESCRIPTIONS: Record<CreationTab, string> = {
  product: '1–10 ảnh hoặc link sản phẩm · Gemini Vision + TTS + 5 MXH',
  physics_asmr:
    'Mô phỏng vật lý 2D 60 FPS + Nhạc cụ ASMR đồng bộ va chạm (Không bản quyền)',
  ai_story:
    'Kịch bản 3 hồi mở · Google Flow Veo/Imagen + Vision Critic ≥80 + Edge-TTS + Foley',
  explainer_3d: '132+ style Three.js / WebGL / Canvas · Edge-TTS + BGM · $0 credit',
  healing: 'Zero-Input · Cảnh thiên nhiên + Nhạc an yên + Phụ đề thơ',
  multimarket: '1 chủ đề gốc → kịch bản bản địa hoá EN / JA / VI không trùng clip',
  longform: '12–16 phân cảnh 16:9 · 4 chương · Timestamp YouTube tự động',
  inbox: 'Tự động nhập thư mục con từ inbox/',
}

export const SCENE_MOTION_OPTIONS = [
  'zoom_in',
  'zoom_out',
  'pan_left',
  'pan_right',
  'ken_burns',
  'static',
] as const

export const SCENE_SFX_OPTIONS = ['none', 'whoosh', 'pop', 'ding', 'riser'] as const
