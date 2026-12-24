import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  IconExternal,
  IconFlame,
  IconGlobe,
  IconRefresh,
  IconSearch,
  IconShield,
  IconSparkles,
  IconX,
} from '../components/Icons'
import { PageShell } from '../components/PageShell'
import { useToast } from '../components/ToastProvider'
import {
  Badge,
  Button,
  Card,
  Select,
  SkeletonCard,
  TextInput,
  Toggle,
  type BadgeTone,
} from '../components/ui'
import {
  createLocalizedBatch,
  dismissTrend,
  discoverTrends,
  listChannels,
  listEditorialAudits,
  listTrends,
  produceTrendVideo,
  type Channel,
  type EditorialAuditItem,
  type ProductionProject,
  type TrendTopic,
} from '../lib/api'
import { formatDateTime } from '../lib/format'

type RegionChoice = 'VN' | 'US' | 'JP' | 'ALL'
type StatusFilter = 'new' | 'produced' | 'dismissed' | 'all'
type SourceFilter = 'all' | 'google_trends' | 'rss'

function extractProject(
  res: ProductionProject | { project: ProductionProject; topic?: TrendTopic },
): ProductionProject {
  if ('project' in res && res.project) return res.project
  return res as ProductionProject
}

function sourceBadge(source: string): { label: string; tone: BadgeTone } {
  if (source.toLowerCase().includes('google')) {
    return { label: 'Google Trends', tone: 'amber' }
  }
  return { label: 'RSS', tone: 'violet' }
}

export function TrendsPage() {
  const toast = useToast()
  const [topics, setTopics] = useState<TrendTopic[]>([])
  const [channels, setChannels] = useState<Channel[]>([])
  const [audits, setAudits] = useState<EditorialAuditItem[]>([])
  const [loading, setLoading] = useState(true)

  // Discovery options
  const [regionChoice, setRegionChoice] = useState<RegionChoice>('ALL')
  const [includeRss, setIncludeRss] = useState(true)
  const [discovering, setDiscovering] = useState(false)

  // Production options
  const [targetChannelId, setTargetChannelId] = useState<number>(0)
  const [producingId, setProducingId] = useState<number | null>(null)
  const [batchProducingId, setBatchProducingId] = useState<number | null>(null)
  const [dismissingId, setDismissingId] = useState<number | null>(null)

  // Filters
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('new')
  const [sourceFilter, setSourceFilter] = useState<SourceFilter>('all')
  const [query, setQuery] = useState('')

  const loadData = useCallback(async () => {
    try {
      const [tr, ch, au] = await Promise.all([
        listTrends(),
        listChannels(),
        listEditorialAudits({ stage: 'topic', limit: 150 }).catch(
          () => [] as EditorialAuditItem[],
        ),
      ])
      setTopics(tr)
      setChannels(ch)
      setAudits(au)
      if (ch.length > 0) {
        setTargetChannelId((prev) => prev || ch[0].id)
      }
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => {
    void loadData()
  }, [loadData])

  const handleDiscover = async () => {
    setDiscovering(true)
    try {
      const regions =
        regionChoice === 'ALL' ? ['US', 'JP', 'VN'] : [regionChoice]
      const res = await discoverTrends({
        regions,
        include_rss: includeRss,
      })
      const blocked = res.blocked_count ?? 0
      toast.success(
        `Đã săn ${res.added} chủ đề sạch${blocked > 0 ? ` (chặn ${blocked} tin cấm/rác)` : ''} (${res.total_fetched} mục)`,
      )
      await loadData()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setDiscovering(false)
    }
  }

  const handleProduce = async (topic: TrendTopic) => {
    setProducingId(topic.id)
    try {
      const raw = await produceTrendVideo(topic.id, {
        channel_id: targetChannelId || undefined,
        aspect_ratio: '9:16',
        language: 'vi',
        auto_run: true,
      })
      const project = extractProject(raw)
      setTopics((prev) =>
        prev.map((t) =>
          t.id === topic.id ? { ...t, status: 'produced', project_id: project.id } : t,
        ),
      )
      toast.success(`Đã tạo & chạy dự án Trend #${project.id} cho "${topic.title}"`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setProducingId(null)
    }
  }

  const handleProduceMultiMarket = async (topic: TrendTopic) => {
    const fleetIds = channels.filter((c) => c.fleet_code).map((c) => c.id)
    const targetIds =
      fleetIds.length > 0 ? fleetIds : channels.filter((c) => c.active).map((c) => c.id)
    if (targetIds.length === 0) {
      toast.error('Chưa có kênh nào khả dụng để dựng đa thị trường.')
      return
    }
    setBatchProducingId(topic.id)
    try {
      const raw = await createLocalizedBatch({
        master_topic: topic.title,
        topic_summary: topic.summary,
        channel_ids: targetIds,
        target_format: 'shorts',
        auto_run: true,
      })
      const created = Array.isArray(raw) ? raw : raw.projects ?? []
      setTopics((prev) =>
        prev.map((t) =>
          t.id === topic.id
            ? { ...t, status: 'produced', project_id: created[0]?.id ?? t.project_id }
            : t,
        ),
      )
      toast.success(
        `Đã dựng ${created.length} phiên bản Đa thị trường (US/JP/VN) cho "${topic.title}"`,
      )
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBatchProducingId(null)
    }
  }

  const handleDismiss = async (topic: TrendTopic) => {
    setDismissingId(topic.id)
    try {
      const updated = await dismissTrend(topic.id)
      setTopics((prev) => prev.map((t) => (t.id === topic.id ? updated : t)))
      toast.info(`Đã bỏ qua "${topic.title}"`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setDismissingId(null)
    }
  }

  const filteredTopics = useMemo(() => {
    const q = query.trim().toLowerCase()
    return topics.filter((t) => {
      if (statusFilter !== 'all' && t.status !== statusFilter) return false
      if (sourceFilter === 'google_trends' && !t.source.toLowerCase().includes('google')) {
        return false
      }
      if (sourceFilter === 'rss' && t.source.toLowerCase().includes('google')) {
        return false
      }
      if (q) {
        const hay = `${t.title} ${t.summary} ${t.category}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [topics, statusFilter, sourceFilter, query])

  const counts = useMemo(() => {
    let newCount = 0
    let producedCount = 0
    let dismissedCount = 0
    for (const t of topics) {
      if (t.status === 'new') newCount += 1
      else if (t.status === 'produced') producedCount += 1
      else if (t.status === 'dismissed') dismissedCount += 1
    }
    return { newCount, producedCount, dismissedCount, all: topics.length }
  }, [topics])

  return (
    <PageShell
      title="Săn Trend"
      badge={<Badge tone="violet">{counts.newCount} chủ đề mới</Badge>}
      subtitle="Tổng hợp xu hướng từ Google Trends & RSS công nghệ/đời sống, dựng video faceless AI chỉ với 1 chạm"
      actions={
        <Button variant="quiet" size="sm" onClick={() => void loadData()}>
          <IconRefresh size={14} />
          <span>Làm mới</span>
        </Button>
      }
    >
      {/* Discovery Control Bar */}
      <Card className="mb-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <div className="flex items-center gap-1.5">
              <span className="text-xs text-ink-mute mr-1">Khu vực:</span>
              {(
                [
                  { key: 'VN', label: 'VN' },
                  { key: 'US', label: 'US' },
                  { key: 'JP', label: 'JP' },
                  { key: 'ALL', label: 'US + JP + VN' },
                ] as const
              ).map((r) => (
                <button
                  key={r.key}
                  type="button"
                  onClick={() => setRegionChoice(r.key)}
                  className={`rounded-lg px-2.5 py-1 text-xs transition-colors ${
                    regionChoice === r.key
                      ? 'bg-accent font-medium text-deep'
                      : 'bg-raised text-ink-dim hover:text-ink'
                  }`}
                >
                  {r.label}
                </button>
              ))}
            </div>

            <Toggle
              checked={includeRss}
              onChange={setIncludeRss}
              label="Kèm tin RSS sạch (BBC, ScienceDaily, NHK, VnExpress)"
            />
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {channels.length > 0 ? (
              <div className="w-44">
                <Select
                  value={String(targetChannelId)}
                  onChange={(e) => setTargetChannelId(Number(e.target.value))}
                  aria-label="Kênh dựng video Trend"
                >
                  {channels.map((c) => (
                    <option key={c.id} value={String(c.id)}>
                      Kênh: {c.name}
                    </option>
                  ))}
                </Select>
              </div>
            ) : null}

            <Button
              variant="ai"
              onClick={() => void handleDiscover()}
              disabled={discovering}
            >
              <IconFlame size={15} />
              <span>{discovering ? 'Đang săn Trend…' : 'Săn Trend hôm nay'}</span>
            </Button>
          </div>
        </div>
      </Card>

      {/* Filters */}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {(
            [
              { key: 'new', label: 'Mới', count: counts.newCount },
              { key: 'produced', label: 'Đã dựng', count: counts.producedCount },
              { key: 'dismissed', label: 'Đã bỏ qua', count: counts.dismissedCount },
              { key: 'all', label: 'Tất cả', count: counts.all },
            ] as const
          ).map((f) => (
            <button
              key={f.key}
              type="button"
              onClick={() => setStatusFilter(f.key)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs transition-colors ${
                statusFilter === f.key
                  ? 'bg-accent font-medium text-deep'
                  : 'bg-panel border border-edge text-ink-dim hover:text-ink'
              }`}
            >
              <span>{f.label}</span>
              <span className="font-mono text-[11px] opacity-80">{f.count}</span>
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="w-40">
            <Select
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value as SourceFilter)}
              aria-label="Lọc theo nguồn"
            >
              <option value="all">Tất cả nguồn</option>
              <option value="google_trends">Google Trends</option>
              <option value="rss">RSS Feeds</option>
            </Select>
          </div>
          <div className="relative w-60">
            <IconSearch
              size={14}
              className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-ink-mute"
            />
            <TextInput
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Tìm chủ đề, danh mục..."
              className="pl-8"
            />
          </div>
        </div>
      </div>

      {/* Topic Grid */}
      {loading ? (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : filteredTopics.length === 0 ? (
        <Card className="py-14 text-center">
          <p className="text-sm text-ink-dim">
            Không có chủ đề nào phù hợp bộ lọc hiện tại.
          </p>
          <p className="mt-1 text-xs text-ink-mute">
            Bấm “Săn Trend hôm nay” để lấy chủ đề nóng mới nhất từ Google Trends & RSS.
          </p>
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
          {filteredTopics.map((topic) => {
            const src = sourceBadge(topic.source)
            const audit = audits.find((a) => a.trend_topic_id === topic.id)
            return (
              <article
                key={topic.id}
                className="flex flex-col justify-between rounded-xl border border-edge bg-panel p-4 transition-colors hover:border-ink-mute"
              >
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge tone={src.tone}>{src.label}</Badge>
                      <Badge tone="neutral">{topic.region}</Badge>
                      {topic.category ? (
                        <Badge tone="neutral">{topic.category}</Badge>
                      ) : null}
                      {audit ? (
                        <>
                          <Badge tone={audit.safety_score >= 85 ? 'emerald' : 'red'}>
                            <IconShield size={10} />
                            <span>An toàn {audit.safety_score}</span>
                          </Badge>
                          <Badge tone="amber">RPM {audit.rpm_score}</Badge>
                        </>
                      ) : topic.status === 'new' ? (
                        <Badge tone="emerald">
                          <IconShield size={10} />
                          <span>Sạch (Lớp 1)</span>
                        </Badge>
                      ) : null}
                    </div>
                    {topic.score > 0 ? (
                      <span className="font-mono text-xs text-accent tabular-nums">
                        {Math.round(topic.score)}
                      </span>
                    ) : null}
                  </div>

                  <h3 className="mt-3 text-sm font-medium leading-snug text-ink">
                    {topic.title}
                  </h3>

                  {topic.summary ? (
                    <p className="mt-1.5 line-clamp-3 text-xs leading-relaxed text-ink-dim">
                      {topic.summary}
                    </p>
                  ) : null}
                </div>

                <div className="mt-4 space-y-3 border-t border-edge/60 pt-3">
                  <div className="flex items-center justify-between gap-2 text-[11px] text-ink-mute">
                    <span>{formatDateTime(topic.discovered_at)}</span>
                    {topic.url ? (
                      <a
                        href={topic.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-ink-dim hover:text-accent"
                      >
                        <span>Nguồn</span>
                        <IconExternal size={11} />
                      </a>
                    ) : null}
                  </div>

                  {topic.status === 'produced' && topic.project_id ? (
                    <div className="flex items-center justify-between rounded-lg border border-pos/30 bg-pos/10 px-3 py-1.5 text-xs">
                      <span className="text-pos">Đã tạo video</span>
                      <Link
                        to={`/studio?id=${topic.project_id}`}
                        className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
                      >
                        <span>Mở Dự án #{topic.project_id}</span>
                        <IconExternal size={12} />
                      </Link>
                    </div>
                  ) : (
                    <div className="space-y-2">
                      <div className="flex items-center gap-2">
                        <Button
                          variant="primary"
                          size="sm"
                          className="flex-1"
                          disabled={producingId === topic.id || topic.status === 'dismissed'}
                          onClick={() => void handleProduce(topic)}
                        >
                          <IconSparkles size={13} />
                          <span>
                            {producingId === topic.id ? 'Đang khởi tạo…' : 'Dựng video AI'}
                          </span>
                        </Button>
                        {topic.status === 'new' ? (
                          <Button
                            variant="quiet"
                            size="sm"
                            disabled={dismissingId === topic.id}
                            onClick={() => void handleDismiss(topic)}
                            title="Bỏ qua chủ đề này"
                          >
                            <IconX size={13} />
                            <span>Bỏ qua</span>
                          </Button>
                        ) : null}
                      </div>
                      {topic.status === 'new' ? (
                        <Button
                          variant="ai"
                          size="sm"
                          className="w-full"
                          disabled={batchProducingId === topic.id}
                          onClick={() => void handleProduceMultiMarket(topic)}
                        >
                          <IconGlobe size={13} />
                          <span>
                            {batchProducingId === topic.id
                              ? 'Đang dựng loạt kênh…'
                              : 'Dựng đa thị trường (US+JP+VN)'}
                          </span>
                        </Button>
                      ) : null}
                    </div>
                  )}
                </div>
              </article>
            )
          })}
        </div>
      )}
    </PageShell>
  )
}
