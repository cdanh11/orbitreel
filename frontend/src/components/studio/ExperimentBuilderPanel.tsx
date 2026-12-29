import { useCallback, useEffect, useState } from 'react'
import { IconBolt, IconRefresh, IconShield, IconSparkles } from '../Icons'
import { Badge, Button, Card, Field, Select, TextInput } from '../ui'
import {
  createResearchIdea,
  getResearchIdeas,
  promoteResearchIdea,
  type Channel,
  type CreativeIdeaItem,
  type ProductionProject,
} from '../../lib/api'

const PILLARS = [
  {
    id: 'probability_visual',
    label: 'Pillar 1 · Xác suất trực quan (Probability Visual)',
    hint: 'Galton, nhân đôi bóng, Plinko, hội tụ thống kê',
  },
  {
    id: 'algorithm_race',
    label: 'Pillar 2 · Đua thuật toán & Mô phỏng (Algorithm Race)',
    hint: 'Đua bi, chiến tranh lãnh thổ, mê cung, sắp xếp',
  },
  {
    id: 'what_if_physics',
    label: 'Pillar 3 · Vật lý What-If (What-If Physics)',
    hint: 'Máy ép thủy lực, độ nhớt, cát trọng lực, con lắc',
  },
] as const

export interface ExperimentBuilderPanelProps {
  channels: Channel[]
  onPromoted: (project: ProductionProject) => void
  onNotify?: (msg: string, tone?: 'success' | 'error' | 'info') => void
}

export function ExperimentBuilderPanel({
  channels,
  onPromoted,
  onNotify,
}: ExperimentBuilderPanelProps) {
  const [ideas, setIdeas] = useState<CreativeIdeaItem[]>([])
  const [loading, setLoading] = useState(false)
  const [creating, setCreating] = useState(false)
  const [promotingId, setPromotingId] = useState<number | null>(null)

  const [channelId, setChannelId] = useState<number>(channels[0]?.id ?? 0)
  const [pillar, setPillar] = useState<string>('probability_visual')
  const [title, setTitle] = useState('')
  const [hookQuestion, setHookQuestion] = useState('')
  const [hypothesis, setHypothesis] = useState('')
  const [source1, setSource1] = useState('')
  const [source2, setSource2] = useState('')

  useEffect(() => {
    if (!channelId && channels.length > 0) {
      setChannelId(channels[0].id)
    }
  }, [channels, channelId])

  const loadIdeas = useCallback(async () => {
    setLoading(true)
    try {
      const rows = await getResearchIdeas()
      setIdeas(Array.isArray(rows) ? rows : [])
    } catch {
      // Research endpoint may not be populated yet
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadIdeas()
  }, [loadIdeas])

  const handleCreateIdea = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!channelId) {
      onNotify?.('Vui lòng chọn kênh', 'error')
      return
    }
    if (!title.trim() || !hookQuestion.trim()) {
      onNotify?.('Cần nhập Tiêu đề và Câu hỏi Hook 0.0s', 'error')
      return
    }
    const sources = [source1.trim(), source2.trim()].filter(Boolean)
    if (sources.length < 2) {
      onNotify?.('Research Brain yêu cầu tối thiểu 2 nguồn trích dẫn (>= 2 sources)', 'error')
      return
    }

    setCreating(true)
    try {
      const created = await createResearchIdea({
        channel_id: channelId,
        pillar,
        title: title.trim(),
        hook_question: hookQuestion.trim(),
        hypothesis: hypothesis.trim(),
        simulation_spec_json: { pillar, hook_0s: hookQuestion.trim() },
        sources_json: sources.map((s) => ({ title: s, url: s.startsWith('http') ? s : '' })),
      })
      setIdeas((prev) => [created, ...prev])
      setTitle('')
      setHookQuestion('')
      setHypothesis('')
      setSource1('')
      setSource2('')
      onNotify?.(`Đã tạo ý tưởng #${created.id} (Brand Safety ${created.brand_safety_score}/100)`, 'success')
    } catch (exc) {
      onNotify?.(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setCreating(false)
    }
  }

  const handlePromote = async (idea: CreativeIdeaItem) => {
    setPromotingId(idea.id)
    try {
      const proj = await promoteResearchIdea(idea.id)
      onPromoted(proj)
      setIdeas((prev) =>
        prev.map((it) => (it.id === idea.id ? { ...it, status: 'promoted' } : it)),
      )
      onNotify?.(`Đã đưa ý tưởng #${idea.id} vào sản xuất -> Dự án #${proj.id}`, 'success')
    } catch (exc) {
      onNotify?.(exc instanceof Error ? exc.message : String(exc), 'error')
    } finally {
      setPromotingId(null)
    }
  }

  return (
    <Card className="mb-6">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-edge pb-3">
        <div>
          <div className="flex items-center gap-2">
            <IconSparkles size={16} className="text-ai" />
            <h2 className="text-sm font-semibold text-ink">
              Research Brain · 3-Pillar Simulation Builder
            </h2>
            <Badge tone="violet">Simulation Experiments with a Question</Badge>
          </div>
          <p className="mt-0.5 text-xs text-ink-dim">
            5-beat contract (Question → Guess → Simulation → Result → Explanation) · Yêu cầu ≥ 2 nguồn trích dẫn &amp; Brand Safety Gate.
          </p>
        </div>
        <Button variant="quiet" size="sm" onClick={() => void loadIdeas()} disabled={loading}>
          <IconRefresh size={13} className={loading ? 'animate-spin' : ''} />
          <span>Làm mới</span>
        </Button>
      </div>

      <form onSubmit={(e) => void handleCreateIdea(e)} className="mt-4 grid gap-3 md:grid-cols-2 lg:grid-cols-3">
        <Field label="Kênh mục tiêu (JP Primary / US Secondary)">
          <Select
            value={String(channelId)}
            onChange={(e) => setChannelId(Number(e.target.value))}
          >
            {channels.map((ch) => (
              <option key={ch.id} value={String(ch.id)}>
                {ch.market_region ? `[${ch.market_region}] ` : ''}{ch.name}
              </option>
            ))}
          </Select>
        </Field>

        <Field label="Trụ cột (3 Pillars)">
          <Select value={pillar} onChange={(e) => setPillar(e.target.value)}>
            {PILLARS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </Select>
        </Field>

        <Field label="Tiêu đề thí nghiệm">
          <TextInput
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="VD: 1,024 Balls vs Galton Board — Which Bin Wins?"
          />
        </Field>

        <Field label="Câu hỏi Hook (0.0s)">
          <TextInput
            value={hookQuestion}
            onChange={(e) => setHookQuestion(e.target.value)}
            placeholder="VD: Can 1 bounce double to 1,024 in 15s?"
          />
        </Field>

        <Field label="Nguồn trích dẫn #1 (Bắt buộc)">
          <TextInput
            value={source1}
            onChange={(e) => setSource1(e.target.value)}
            placeholder="URL hoặc tên tài liệu khoa học #1"
          />
        </Field>

        <Field label="Nguồn trích dẫn #2 (Bắt buộc)">
          <TextInput
            value={source2}
            onChange={(e) => setSource2(e.target.value)}
            placeholder="URL hoặc tên tài liệu khoa học #2"
          />
        </Field>

        <div className="md:col-span-2 lg:col-span-3 flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-[260px] flex-1">
            <Field label="Giả thuyết / Giải thích ngắn (tuỳ chọn)">
              <TextInput
                value={hypothesis}
                onChange={(e) => setHypothesis(e.target.value)}
                placeholder="Dự đoán phân phối chuẩn / định luật bảo toàn..."
              />
            </Field>
          </div>
          <Button type="submit" variant="primary" size="sm" disabled={creating}>
            <IconBolt size={14} />
            <span>{creating ? 'Đang kiểm duyệt…' : 'Lưu ý tưởng vào Research Brain'}</span>
          </Button>
        </div>
      </form>

      {ideas.length > 0 ? (
        <div className="mt-4 space-y-2 border-t border-edge/70 pt-3">
          <div className="text-[11px] font-medium text-ink-mute uppercase">
            Ý tưởng đã kiểm duyệt ({ideas.length})
          </div>
          <div className="grid gap-2.5 md:grid-cols-2">
            {ideas.slice(0, 6).map((idea) => (
              <div
                key={idea.id}
                className="flex items-center justify-between gap-3 rounded-xl border border-edge bg-deep/50 px-3 py-2.5 text-xs"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge tone="violet">{idea.pillar}</Badge>
                    <Badge tone={idea.brand_safety_score >= 80 ? 'emerald' : 'amber'}>
                      <IconShield size={10} />
                      <span>{idea.brand_safety_score}/100</span>
                    </Badge>
                    <Badge tone={idea.status === 'promoted' ? 'emerald' : 'neutral'}>
                      {idea.status}
                    </Badge>
                  </div>
                  <div className="mt-1 truncate font-medium text-ink">{idea.title}</div>
                  <div className="truncate text-[11px] text-ink-mute">{idea.hook_question}</div>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={promotingId === idea.id || idea.status === 'promoted'}
                  onClick={() => void handlePromote(idea)}
                >
                  {promotingId === idea.id
                    ? 'Đang tạo…'
                    : idea.status === 'promoted'
                      ? 'Đã tạo'
                      : 'Sản xuất'}
                </Button>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </Card>
  )
}
