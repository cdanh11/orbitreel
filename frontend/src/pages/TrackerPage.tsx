import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  IconBolt,
  IconChart,
  IconExternal,
  IconFlame,
  IconRadar,
  IconRefresh,
  IconSparkles,
} from '../components/Icons'
import { PageShell } from '../components/PageShell'
import { useStealth } from '../components/StealthContext'
import { useToast } from '../components/ToastProvider'
import { Badge, Button, Card, Select, SkeletonCard, type BadgeTone } from '../components/ui'
import {
  getAutopilot12hStatus,
  getDistributionQueue,
  getYoutubeLiveTracker,
  reconcileYouTube,
  resolveSystemAlert,
  toggleAutopilot12h,
  toggleCommerceAutoInject,
  triggerAutopilot12hNow,
  type Autopilot12hStatus,
  type DistributionQueueResponse,
  type SystemAlertItem,
  type YoutubeLiveTrackerResponse,
} from '../lib/api'
import { formatDateTime } from '../lib/format'

function regionTone(region: string): BadgeTone {
  const r = region.toUpperCase()
  if (r === 'US') return 'violet'
  if (r === 'JP') return 'amber'
  if (r === 'VN') return 'emerald'
  return 'neutral'
}

function categoryTone(cat: string): BadgeTone {
  if (cat === 'ASMR Physics') return 'emerald'
  if (cat === 'Science & Explainer') return 'amber'
  if (cat === 'AI Story / Flow') return 'violet'
  return 'neutral'
}

function fmtNum(v: number): string {
  return new Intl.NumberFormat('vi-VN').format(v)
}

export function TrackerPage() {
  const toast = useToast()
  const { maskChannel, maskHandle } = useStealth()

  const [data, setData] = useState<YoutubeLiveTrackerResponse | null>(null)
  const [autopilot, setAutopilot] = useState<Autopilot12hStatus | null>(null)
  const [distribution, setDistribution] = useState<DistributionQueueResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [reconciling, setReconciling] = useState(false)
  const [resolvingAlertId, setResolvingAlertId] = useState<number | null>(null)
  const [togglingAp, setTogglingAp] = useState(false)
  const [runningAp, setRunningAp] = useState(false)
  const [togglingCommerce, setTogglingCommerce] = useState(false)

  const [regionFilter, setRegionFilter] = useState<string>('all')
  const [categoryFilter, setCategoryFilter] = useState<string>('all')
  const [sortBy, setSortBy] = useState<'views' | 'likes' | 'newest'>('views')

  const loadTracker = useCallback(
    async (refresh = false) => {
      if (refresh) setRefreshing(true)
      try {
        const [res, ap, dist] = await Promise.all([
          getYoutubeLiveTracker(refresh),
          getAutopilot12hStatus().catch(() => null),
          getDistributionQueue().catch(() => null),
        ])
        setData(res)
        if (ap) setAutopilot(ap)
        if (dist) setDistribution(dist)
        if (refresh) {
          toast.success('Đã đồng bộ số liệu YouTube mới nhất')
        }
      } catch (exc) {
        toast.error(exc instanceof Error ? exc.message : String(exc))
      } finally {
        setLoading(false)
        setRefreshing(false)
      }
    },
    [toast],
  )

  const handleReconcile = async () => {
    setReconciling(true)
    try {
      const res = await reconcileYouTube()
      toast.success(
        `Đối soát YouTube (Read-Only): ${res.total_fetched ?? 0} video · +${res.created ?? 0} mới · ${res.updated ?? 0} cập nhật`,
      )
      await loadTracker(false)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setReconciling(false)
    }
  }

  const handleResolveAlert = async (alertId: number) => {
    setResolvingAlertId(alertId)
    try {
      await resolveSystemAlert(alertId)
      setData((prev) =>
        prev
          ? { ...prev, active_alerts: (prev.active_alerts ?? []).filter((a) => a.id !== alertId) }
          : prev,
      )
      toast.success('Đã đánh dấu xử lý cảnh báo')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setResolvingAlertId(null)
    }
  }

  const handleToggleAutopilot = async () => {
    if (!autopilot) return
    setTogglingAp(true)
    try {
      const next = await toggleAutopilot12h(!autopilot.enabled)
      setAutopilot(next)
      toast.success(next.enabled ? 'Đã bật lịch tự động mỗi 12 giờ' : 'Đã tạm dừng lịch tự động')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setTogglingAp(false)
    }
  }

  const handleRunAutopilotNow = async () => {
    setRunningAp(true)
    try {
      const res = await triggerAutopilot12hNow()
      toast.success(res.message)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setRunningAp(false)
    }
  }

  const handleToggleCommerce = async () => {
    const current = distribution?.monetization_auto_inject ?? false
    setTogglingCommerce(true)
    try {
      const res = await toggleCommerceAutoInject(!current)
      setDistribution((prev) =>
        prev
          ? { ...prev, monetization_auto_inject: res.monetization_auto_inject }
          : {
              platform_counts: {},
              queue_items: [],
              offers_summary: { total_offers: 0, active_offers: 0, total_clicks: 0 },
              monetization_auto_inject: res.monetization_auto_inject,
            },
      )
      toast.success(
        res.monetization_auto_inject
          ? 'Đã bật Auto-Inject CTA cho Pha D'
          : 'Đã tắt Auto-Inject CTA',
      )
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setTogglingCommerce(false)
    }
  }

  useEffect(() => {
    void loadTracker(false)
  }, [loadTracker])

  const categories = useMemo(() => {
    const list = data?.category_performance ?? []
    return list.map((c) => c.category)
  }, [data])

  const maxCategoryAvg = useMemo(() => {
    const list = data?.category_performance ?? []
    return Math.max(1, ...list.map((c) => c.avg_views))
  }, [data])

  const filteredVideos = useMemo(() => {
    const rows = [...(data?.videos ?? [])]
    const filtered = rows.filter((v) => {
      if (regionFilter !== 'all' && v.market_region !== regionFilter) return false
      if (categoryFilter !== 'all' && v.category !== categoryFilter) return false
      return true
    })
    filtered.sort((a, b) => {
      if (sortBy === 'likes') return b.likes - a.likes || b.views - a.views
      if (sortBy === 'newest') return b.published_at.localeCompare(a.published_at)
      return b.views - a.views || b.likes - a.likes
    })
    return filtered
  }, [data, regionFilter, categoryFilter, sortBy])

  const summary = data?.summary
  const pipeline = data?.pipeline_progress
  const activeAlerts: SystemAlertItem[] = data?.active_alerts ?? []
  const jobSummary = data?.job_summary
  const ypp = data?.ypp_2027 ?? {
    fan_funding_subs_target: 500,
    full_subs_target: 1000,
    watch_hours_target: 8000,
    shorts_views_90d_target: 20_000_000,
    current_subs: summary?.total_subscribers ?? 0,
    current_watch_hours: 0,
    current_shorts_views_90d: summary?.total_views ?? 0,
    decision_gate_6w: {
      shorts_retention_target: 70,
      long_retention_target: 35,
      subs_per_1k_views_target: 5,
    },
  }
  const currentSubs = Number(ypp.current_subs ?? summary?.total_subscribers ?? 0) || 0
  const currentWatchHours = Number(ypp.current_watch_hours ?? 0) || 0
  const currentShortsViews = Number(ypp.current_shorts_views_90d ?? summary?.total_views ?? 0) || 0
  const fanFundingPct =
    Number(
      ypp.fan_funding_subs_pct ??
        Math.min(100, (currentSubs / (ypp.fan_funding_subs_target || 500)) * 100),
    ) || 0
  const fullSubsPct =
    Number(
      ypp.full_subs_pct ??
        Math.min(100, (currentSubs / (ypp.full_subs_target || 1000)) * 100),
    ) || 0
  const watchHoursPct =
    Number(
      ypp.watch_hours_pct ??
        Math.min(100, (currentWatchHours / (ypp.watch_hours_target || 8000)) * 100),
    ) || 0
  const shortsViewsPct =
    Number(
      ypp.shorts_views_90d_pct ??
        Math.min(100, (currentShortsViews / (ypp.shorts_views_90d_target || 20_000_000)) * 100),
    ) || 0
  const currentShortsRetention =
    ypp.decision_gate_6w?.current_shorts_retention ??
    ypp.decision_gate_6w?.current_avg_view_percentage
  const currentLongRetention = ypp.decision_gate_6w?.current_long_retention
  const currentSubsPer1k = ypp.decision_gate_6w?.current_subs_per_1k_views

  return (
    <PageShell
      title="Tổng quan & YPP 2027"
      subtitle={
        data?.synced_at
          ? `Số liệu thực từ YouTube Data API · Đồng bộ lúc ${formatDateTime(data.synced_at)}`
          : 'Theo dõi tiến độ YPP 2027, cảnh báo hệ thống, retention v2 và hàng đợi DB'
      }
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => void handleReconcile()}
            disabled={reconciling}
          >
            <IconRadar size={14} className={reconciling ? 'animate-spin' : ''} />
            <span>{reconciling ? 'Đang đối soát...' : 'Đối soát YouTube (Read-Only)'}</span>
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => void loadTracker(true)}
            disabled={refreshing}
          >
            <IconRefresh size={14} className={refreshing ? 'animate-spin' : ''} />
            <span>{refreshing ? 'Đang đồng bộ...' : 'Làm mới từ YouTube'}</span>
          </Button>
        </div>
      }
    >
      {loading ? (
        <div className="grid gap-4 md:grid-cols-3">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : (
        <div className="space-y-6">
          {/* Active System Alerts Banner */}
          {activeAlerts.length > 0 ? (
            <div className="space-y-2 rounded-xl border border-neg/50 bg-neg/10 p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold tracking-wide text-neg uppercase">
                  Cảnh báo hệ thống ({activeAlerts.length})
                </span>
              </div>
              <div className="space-y-2">
                {activeAlerts.map((alert) => (
                  <div
                    key={alert.id}
                    className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-neg/30 bg-panel/80 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <Badge tone={alert.severity === 'critical' || alert.severity === 'error' ? 'red' : 'amber'}>
                          {alert.severity}
                        </Badge>
                        <Badge tone="neutral">{alert.category}</Badge>
                        <span className="font-medium text-ink">{alert.title}</span>
                      </div>
                      {alert.detail ? (
                        <p className="mt-0.5 text-[11px] text-ink-dim">{alert.detail}</p>
                      ) : null}
                    </div>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={resolvingAlertId === alert.id}
                      onClick={() => void handleResolveAlert(alert.id)}
                    >
                      {resolvingAlertId === alert.id ? 'Đang xử lý…' : 'Resolve'}
                    </Button>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
          {/* KPI Strip */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <Card className="p-3.5">
              <div className="text-[11px] font-medium text-ink-mute uppercase">Tổng Lượt xem</div>
              <div className="mt-1 font-mono text-2xl font-semibold text-ink tabular-nums">
                {fmtNum(summary?.total_views ?? 0)}
              </div>
              <div className="mt-0.5 text-[11px] text-ink-dim">Toàn bộ kênh live</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[11px] font-medium text-ink-mute uppercase">Tổng Lượt tim</div>
              <div className="mt-1 font-mono text-2xl font-semibold text-amber-300 tabular-nums">
                {fmtNum(summary?.total_likes ?? 0)}
              </div>
              <div className="mt-0.5 text-[11px] text-ink-dim">Likes trên Shorts</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[11px] font-medium text-ink-mute uppercase">Bình luận</div>
              <div className="mt-1 font-mono text-2xl font-semibold text-ink tabular-nums">
                {fmtNum(summary?.total_comments ?? 0)}
              </div>
              <div className="mt-0.5 text-[11px] text-ink-dim">Tương tác người xem</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[11px] font-medium text-ink-mute uppercase">Subscribers</div>
              <div className="mt-1 font-mono text-2xl font-semibold text-emerald-300 tabular-nums">
                {fmtNum(summary?.total_subscribers ?? 0)}
              </div>
              <div className="mt-0.5 text-[11px] text-ink-dim">
                {summary?.connected_channels ?? 0} kênh kết nối
              </div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[11px] font-medium text-ink-mute uppercase">Video đã đăng</div>
              <div className="mt-1 font-mono text-2xl font-semibold text-ink tabular-nums">
                {fmtNum(summary?.total_videos ?? 0)}
              </div>
              <div className="mt-0.5 text-[11px] text-ink-dim">Public trên YouTube</div>
            </Card>
            <Card className="p-3.5">
              <div className="text-[11px] font-medium text-ink-mute uppercase">Tỉ lệ tương tác</div>
              <div className="mt-1 font-mono text-2xl font-semibold text-violet-300 tabular-nums">
                {(summary?.avg_engagement_rate ?? 0).toFixed(2)}%
              </div>
              <div className="mt-0.5 text-[11px] text-ink-dim">(Likes + Cmt) / Views</div>
            </Card>
          </div>

          {/* Pipeline Progress & Real DB Job/Review-Queue Counts */}
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <IconRadar size={16} className="text-accent" />
                <h2 className="text-sm font-semibold text-ink">Tiến độ dây chuyền &amp; Hàng chờ DB</h2>
              </div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
                <Badge tone="amber">Chờ duyệt: {jobSummary?.awaiting_review ?? 0}</Badge>
                <Badge tone="emerald">Hoàn thành: {jobSummary?.done ?? pipeline?.done ?? 0}</Badge>
                <Badge tone="violet">Đang chạy: {jobSummary?.running ?? pipeline?.running ?? 0}</Badge>
                <Badge tone="neutral">Đang chờ: {jobSummary?.queued ?? pipeline?.queued ?? 0}</Badge>
                <Badge tone="red">Lỗi: {jobSummary?.failed ?? pipeline?.failed ?? 0}</Badge>
                <Badge tone="neutral">Tổng thành phẩm: {pipeline?.total_outputs ?? 0}</Badge>
              </div>
            </div>
          </Card>

          {/* YPP 2027 Progress & 6-Week Decision-Gate KPIs */}
          <Card className="p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <IconChart size={16} className="text-emerald-400" />
                <h2 className="text-sm font-semibold text-ink">
                  Lộ trình YPP 2027 &amp; Decision-Gate 6 tuần
                </h2>
              </div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                <Badge tone="violet">
                  Shorts Retention &gt; {ypp.decision_gate_6w?.shorts_retention_target ?? 70}%
                  {typeof currentShortsRetention === 'number' && !Number.isNaN(currentShortsRetention)
                    ? ` (Hiện tại: ${currentShortsRetention.toFixed(1)}%)`
                    : ''}
                </Badge>
                <Badge tone="amber">
                  Long Retention &gt; {ypp.decision_gate_6w?.long_retention_target ?? 35}%
                  {typeof currentLongRetention === 'number' && !Number.isNaN(currentLongRetention)
                    ? ` (Hiện tại: ${currentLongRetention.toFixed(1)}%)`
                    : ''}
                </Badge>
                <Badge tone="emerald">
                  &gt; {ypp.decision_gate_6w?.subs_per_1k_views_target ?? 5} sub / 1k views
                  {typeof currentSubsPer1k === 'number' && !Number.isNaN(currentSubsPer1k)
                    ? ` (Hiện tại: ${currentSubsPer1k.toFixed(1)})`
                    : ''}
                </Badge>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-lg border border-edge bg-deep/50 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-ink-dim">Fan Funding (500 sub)</span>
                  <span className="font-mono text-emerald-300 tabular-nums">{fanFundingPct.toFixed(1)}%</span>
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-ink tabular-nums">
                  {fmtNum(currentSubs)} / {fmtNum(ypp.fan_funding_subs_target)}
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-panel">
                  <div className="h-full rounded-full bg-emerald-400" style={{ width: `${Math.min(100, fanFundingPct)}%` }} />
                </div>
              </div>

              <div className="rounded-lg border border-edge bg-deep/50 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-ink-dim">Full YPP (1,000 sub)</span>
                  <span className="font-mono text-violet-300 tabular-nums">{fullSubsPct.toFixed(1)}%</span>
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-ink tabular-nums">
                  {fmtNum(currentSubs)} / {fmtNum(ypp.full_subs_target)}
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-panel">
                  <div className="h-full rounded-full bg-violet-400" style={{ width: `${Math.min(100, fullSubsPct)}%` }} />
                </div>
              </div>

              <div className="rounded-lg border border-edge bg-deep/50 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-ink-dim">Watch Hours (8,000h)</span>
                  <span className="font-mono text-amber-300 tabular-nums">{watchHoursPct.toFixed(1)}%</span>
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-ink tabular-nums">
                  {fmtNum(Math.round(currentWatchHours))} / {fmtNum(ypp.watch_hours_target)}h
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-panel">
                  <div className="h-full rounded-full bg-amber-400" style={{ width: `${Math.min(100, watchHoursPct)}%` }} />
                </div>
              </div>

              <div className="rounded-lg border border-edge bg-deep/50 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-ink-dim">Shorts 90d (20M views)</span>
                  <span className="font-mono text-accent tabular-nums">{shortsViewsPct.toFixed(2)}%</span>
                </div>
                <div className="mt-1 font-mono text-sm font-semibold text-ink tabular-nums">
                  {fmtNum(currentShortsViews)} / {fmtNum(ypp.shorts_views_90d_target)}
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-panel">
                  <div className="h-full rounded-full bg-accent" style={{ width: `${Math.min(100, shortsViewsPct)}%` }} />
                </div>
              </div>
            </div>
          </Card>

          {autopilot ? (
            <Card className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <IconBolt size={16} className="text-emerald-400" />
                    <h2 className="text-sm font-semibold text-ink">
                      Autopilot 12h (2 video/ngày · 08:00 & 20:00 VN + Catch-up khi mở máy)
                    </h2>
                    <Badge tone={autopilot.enabled ? 'emerald' : 'neutral'}>
                      {autopilot.enabled ? 'Đang bật' : 'Đang tắt'}
                    </Badge>
                  </div>
                  <div className="text-xs text-ink-dim">
                    ASMR kế tiếp: <span className="font-mono text-ink">{autopilot.next_asmr_item.key}</span> ·
                    Flow credit dư: <span className="font-mono text-ink">{autopilot.next_flow_topic.theme}</span> ·
                    Lần chạy gần nhất:{' '}
                    <span className="font-mono text-ink">
                      {autopilot.last_asmr_run_at ? formatDateTime(autopilot.last_asmr_run_at) : 'Chưa chạy'}
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => void handleToggleAutopilot()}
                    disabled={togglingAp}
                  >
                    {autopilot.enabled ? 'Tạm dừng' : 'Bật Autopilot'}
                  </Button>
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={() => void handleRunAutopilotNow()}
                    disabled={runningAp}
                  >
                    {runningAp ? 'Đang kích hoạt...' : 'Chạy ngay 1 đợt ASMR'}
                  </Button>
                </div>
              </div>
            </Card>
          ) : null}

          {/* 4-Platform Distribution Matrix & Phase D Monetization */}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="p-4 lg:col-span-2">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <IconRadar size={16} className="text-accent" />
                  <h2 className="text-sm font-semibold text-ink">
                    Ma trận Phân phối 4 Nền tảng (YouTube · Facebook · Instagram · X)
                  </h2>
                </div>
                <span className="font-mono text-[11px] text-ink-mute">
                  Hàng đợi: {distribution?.queue_items.length ?? 0} mục
                </span>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {[
                  { key: 'youtube', label: 'YouTube' },
                  { key: 'facebook', label: 'Facebook' },
                  { key: 'instagram', label: 'Instagram' },
                  { key: 'x', label: 'X' },
                ].map((plat) => {
                  const counts = distribution?.platform_counts?.[plat.key] ??
                    distribution?.platform_counts?.[plat.label] ?? {
                      queued: 0,
                      scheduled: 0,
                      published: 0,
                    }
                  return (
                    <div
                      key={plat.key}
                      className="rounded-lg border border-edge bg-deep/60 p-3 text-xs"
                    >
                      <div className="font-semibold text-ink">{plat.label}</div>
                      <div className="mt-2 space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Chờ đăng</span>
                          <span className="font-mono font-semibold text-amber-300 tabular-nums">
                            {fmtNum(counts.queued)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã lên lịch</span>
                          <span className="font-mono font-semibold text-violet-300 tabular-nums">
                            {fmtNum(counts.scheduled)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã đăng</span>
                          <span className="font-mono font-semibold text-emerald-300 tabular-nums">
                            {fmtNum(counts.published)}
                          </span>
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>

              {(distribution?.queue_items.length ?? 0) > 0 ? (
                <div className="mt-3 space-y-1.5 border-t border-edge/70 pt-3">
                  <div className="text-[11px] font-medium text-ink-mute uppercase">
                    Hàng đợi phân phối gần đây
                  </div>
                  <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                    {distribution!.queue_items.map((item) => (
                      <div
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge/70 bg-panel/50 px-3 py-2 text-xs"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <Badge tone="neutral" className="font-mono text-[10px] uppercase">
                              {item.platform}
                            </Badge>
                            <Badge
                              tone={
                                item.status === 'published'
                                  ? 'emerald'
                                  : item.status === 'scheduled'
                                    ? 'violet'
                                    : 'amber'
                              }
                              className="text-[10px]"
                            >
                              {item.status}
                            </Badge>
                            <span className="truncate font-medium text-ink">{item.title}</span>
                          </div>
                          {item.copy_preview ? (
                            <div className="mt-0.5 truncate text-[11px] text-ink-mute">
                              {item.copy_preview}
                            </div>
                          ) : null}
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px] text-ink-dim">
                          <span>
                            {item.scheduled_at
                              ? formatDateTime(item.scheduled_at)
                              : formatDateTime(item.created_at)}
                          </span>
                          {item.remote_url ? (
                            <a
                              href={item.remote_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 rounded border border-edge px-1.5 py-0.5 text-[10px] text-ink-dim hover:border-accent hover:text-ink"
                            >
                              <IconExternal size={10} />
                            </a>
                          ) : null}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </Card>

            <Card className="flex flex-col justify-between p-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <IconSparkles size={16} className="text-amber-300" />
                    <h2 className="text-sm font-semibold text-ink">
                      Tầng Kiếm tiền & Offer (Pha D — Mặc định TẮT)
                    </h2>
                  </div>
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-edge bg-deep/60 p-2.5 text-center">
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Tổng Offer</div>
                    <div className="font-mono text-base font-semibold text-ink tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Đang bật</div>
                    <div className="font-mono text-base font-semibold text-emerald-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.active_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Lượt click</div>
                    <div className="font-mono text-base font-semibold text-amber-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_clicks ?? 0)}
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between gap-2 border-t border-edge/70 pt-3">
                <Badge tone={distribution?.monetization_auto_inject ? 'emerald' : 'neutral'}>
                  {distribution?.monetization_auto_inject ? 'ĐANG BẬT' : 'ĐANG TẮT'}
                </Badge>
                <Button
                  variant={distribution?.monetization_auto_inject ? 'primary' : 'ghost'}
                  size="sm"
                  onClick={() => void handleToggleCommerce()}
                  disabled={togglingCommerce}
                >
                  {distribution?.monetization_auto_inject
                    ? 'Auto-Inject CTA: ĐANG BẬT'
                    : 'Auto-Inject CTA: ĐANG TẮT'}
                </Button>
              </div>
            </Card>
          </div>

          {/* Channel Comparison Grid */}
          <div className="grid gap-4 md:grid-cols-2">
            {(data?.channels ?? []).map((ch, idx) => (
              <Card key={ch.channel_id} className="p-4">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      {ch.fleet_code ? (
                        <Badge tone="neutral" className="font-mono text-[10px]">
                          {ch.fleet_code}
                        </Badge>
                      ) : null}

          {/* 4-Platform Distribution Matrix & Phase D Monetization */}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="p-4 lg:col-span-2">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <IconRadar size={16} className="text-accent" />
                  <h2 className="text-sm font-semibold text-ink">
                    Ma trận Phân phối 4 Nền tảng (YouTube · Facebook · Instagram · X)
                  </h2>
                </div>
                <span className="font-mono text-[11px] text-ink-mute">
                  Hàng đợi: {distribution?.queue_items.length ?? 0} mục
                </span>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {[
                  { key: 'youtube', label: 'YouTube' },
                  { key: 'facebook', label: 'Facebook' },
                  { key: 'instagram', label: 'Instagram' },
                  { key: 'x', label: 'X' },
                ].map((plat) => {
                  const counts = distribution?.platform_counts?.[plat.key] ??
                    distribution?.platform_counts?.[plat.label] ?? {
                      queued: 0,
                      scheduled: 0,
                      published: 0,
                    }
                  return (
                    <div
                      key={plat.key}
                      className="rounded-lg border border-edge bg-deep/60 p-3 text-xs"
                    >
                      <div className="font-semibold text-ink">{plat.label}</div>
                      <div className="mt-2 space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Chờ đăng</span>
                          <span className="font-mono font-semibold text-amber-300 tabular-nums">
                            {fmtNum(counts.queued)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã lên lịch</span>
                          <span className="font-mono font-semibold text-violet-300 tabular-nums">
                            {fmtNum(counts.scheduled)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã đăng</span>
                          <span className="font-mono font-semibold text-emerald-300 tabular-nums">
                            {fmtNum(counts.published)}
                          </span>
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>

              {(distribution?.queue_items.length ?? 0) > 0 ? (
                <div className="mt-3 space-y-1.5 border-t border-edge/70 pt-3">
                  <div className="text-[11px] font-medium text-ink-mute uppercase">
                    Hàng đợi phân phối gần đây
                  </div>
                  <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                    {distribution!.queue_items.map((item) => (
                      <div
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge/70 bg-panel/50 px-3 py-2 text-xs"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <Badge tone="neutral" className="font-mono text-[10px] uppercase">
                              {item.platform}
                            </Badge>
                            <Badge
                              tone={
                                item.status === 'published'
                                  ? 'emerald'
                                  : item.status === 'scheduled'
                                    ? 'violet'
                                    : 'amber'
                              }
                              className="text-[10px]"
                            >
                              {item.status}
                            </Badge>
                            <span className="truncate font-medium text-ink">{item.title}</span>
                          </div>
                          {item.copy_preview ? (
                            <div className="mt-0.5 truncate text-[11px] text-ink-mute">
                              {item.copy_preview}
                            </div>
                          ) : null}
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px] text-ink-dim">
                          <span>
                            {item.scheduled_at
                              ? formatDateTime(item.scheduled_at)
                              : formatDateTime(item.created_at)}
                          </span>
                          {item.remote_url ? (
                            <a
                              href={item.remote_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 rounded border border-edge px-1.5 py-0.5 text-[10px] text-ink-dim hover:border-accent hover:text-ink"
                            >
                              <IconExternal size={10} />
                            </a>
                          ) : null}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </Card>

            <Card className="flex flex-col justify-between p-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <IconSparkles size={16} className="text-amber-300" />
                    <h2 className="text-sm font-semibold text-ink">
                      Tầng Kiếm tiền & Offer (Pha D — Mặc định TẮT)
                    </h2>
                  </div>
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-edge bg-deep/60 p-2.5 text-center">
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Tổng Offer</div>
                    <div className="font-mono text-base font-semibold text-ink tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Đang bật</div>
                    <div className="font-mono text-base font-semibold text-emerald-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.active_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Lượt click</div>
                    <div className="font-mono text-base font-semibold text-amber-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_clicks ?? 0)}
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between gap-2 border-t border-edge/70 pt-3">
                <Badge tone={distribution?.monetization_auto_inject ? 'emerald' : 'neutral'}>
                  {distribution?.monetization_auto_inject ? 'ĐANG BẬT' : 'ĐANG TẮT'}
                </Badge>
                <Button
                  variant={distribution?.monetization_auto_inject ? 'primary' : 'ghost'}
                  size="sm"
                  onClick={() => void handleToggleCommerce()}
                  disabled={togglingCommerce}
                >
                  {distribution?.monetization_auto_inject
                    ? 'Auto-Inject CTA: ĐANG BẬT'
                    : 'Auto-Inject CTA: ĐANG TẮT'}
                </Button>
              </div>
            </Card>
          </div>
                      <Badge tone={regionTone(ch.market_region)} className="font-mono text-[10px]">
                        {ch.market_region}
                      </Badge>
                      <h3 className="text-sm font-semibold text-ink">
                        {maskChannel(ch.name, ch.fleet_code || undefined, idx)}
                      </h3>
                    </div>
                    <div className="mt-0.5 font-mono text-xs text-ink-mute">
                      {maskHandle(ch.youtube_handle)}
                    </div>
                  </div>
                  <div className="text-right font-mono text-xs text-ink-dim">
                    <div>{fmtNum(ch.subscribers)} subs</div>
                    <div className="text-ink-mute">{ch.video_count} videos</div>
                  </div>
                </div>

                <div className="mt-4 grid grid-cols-3 gap-2 rounded-lg border border-edge bg-deep/60 p-2.5 text-center">
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Lượt xem</div>
                    <div className="font-mono text-base font-semibold text-ink tabular-nums">
                      {fmtNum(ch.total_views)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Lượt tim</div>
                    <div className="font-mono text-base font-semibold text-amber-300 tabular-nums">
                      {fmtNum(ch.total_likes)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">TB / Video</div>
                    <div className="font-mono text-base font-semibold text-emerald-300 tabular-nums">
                      {fmtNum(Math.round(ch.avg_views_per_video))}
                    </div>
                  </div>
                </div>

                <div className="mt-3 rounded-lg border border-edge/70 bg-panel/50 px-3 py-2 text-xs">
                  <div className="flex items-center justify-between gap-2 text-ink-mute">
                    <span className="flex items-center gap-1 font-medium text-emerald-300">
                      <IconFlame size={13} />
                      <span>Video #1 kênh</span>
                    </span>
                    <span className="font-mono text-ink tabular-nums">
                      {fmtNum(ch.top_video_views)} views
                    </span>
                  </div>
                  <div className="mt-1 truncate font-medium text-ink">{ch.top_video_title}</div>
                </div>

                {/* Analytics v2 Retention (Average View Duration & Percentage) */}
                <div className="mt-3 grid grid-cols-2 gap-2 rounded-lg border border-edge/70 bg-deep/40 px-3 py-2 text-xs">
                  <div>
                    <div className="text-[11px] text-ink-mute">Avg View Duration</div>
                    <div className="font-mono text-sm font-semibold text-ink tabular-nums">
                      {(ch.retention?.average_view_duration_s ?? ch.average_view_duration_s ?? 0).toFixed(1)}s
                    </div>
                  </div>
                  <div>
                    <div className="text-[11px] text-ink-mute">Avg View Percentage</div>
                    <div className="font-mono text-sm font-semibold text-emerald-300 tabular-nums">
                      {(ch.retention?.average_view_percentage ?? ch.average_view_percentage ?? 0).toFixed(1)}%
                    </div>
                  </div>
                </div>

                {Array.isArray(ch.top_geographies) && ch.top_geographies.length > 0 ? (
                  <div className="mt-3 rounded-lg border border-edge/70 bg-deep/40 px-3 py-2.5 text-xs">
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <span className="font-medium text-ink-dim">Top Geographies (90 ngày)</span>
                      <Badge
                        tone={(ch.target_market_share_pct ?? 0) >= 35 ? 'emerald' : 'amber'}
                        className="font-mono text-[10px]"
                      >
                        Đúng tệp {ch.market_region}: {(ch.target_market_share_pct ?? 0).toFixed(1)}%
                      </Badge>
                    </div>
                    <div className="space-y-1.5">
                      {ch.top_geographies.slice(0, 5).map((geo) => {
                        const isTarget = geo.country === ch.market_region
                        return (
                          <div key={geo.country} className="space-y-0.5">
                            <div className="flex items-center justify-between font-mono text-[11px]">
                              <span className={isTarget ? 'font-semibold text-emerald-300' : 'text-ink-dim'}>
                                {geo.country}
                              </span>
                              <span className="text-ink-mute tabular-nums">
                                {fmtNum(geo.views)} ({geo.share_pct.toFixed(1)}%)
                              </span>
                            </div>
                            <div className="h-1.5 w-full overflow-hidden rounded-full bg-panel">
                              <div
                                className={`h-full rounded-full ${isTarget ? 'bg-emerald-400' : 'bg-accent/60'}`}
                                style={{ width: `${Math.max(3, Math.min(100, geo.share_pct))}%` }}
                              />
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                ) : null}

          {/* 4-Platform Distribution Matrix & Phase D Monetization */}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="p-4 lg:col-span-2">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <IconRadar size={16} className="text-accent" />
                  <h2 className="text-sm font-semibold text-ink">
                    Ma trận Phân phối 4 Nền tảng (YouTube · Facebook · Instagram · X)
                  </h2>
                </div>
                <span className="font-mono text-[11px] text-ink-mute">
                  Hàng đợi: {distribution?.queue_items.length ?? 0} mục
                </span>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {[
                  { key: 'youtube', label: 'YouTube' },
                  { key: 'facebook', label: 'Facebook' },
                  { key: 'instagram', label: 'Instagram' },
                  { key: 'x', label: 'X' },
                ].map((plat) => {
                  const counts = distribution?.platform_counts?.[plat.key] ??
                    distribution?.platform_counts?.[plat.label] ?? {
                      queued: 0,
                      scheduled: 0,
                      published: 0,
                    }
                  return (
                    <div
                      key={plat.key}
                      className="rounded-lg border border-edge bg-deep/60 p-3 text-xs"
                    >
                      <div className="font-semibold text-ink">{plat.label}</div>
                      <div className="mt-2 space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Chờ đăng</span>
                          <span className="font-mono font-semibold text-amber-300 tabular-nums">
                            {fmtNum(counts.queued)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã lên lịch</span>
                          <span className="font-mono font-semibold text-violet-300 tabular-nums">
                            {fmtNum(counts.scheduled)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã đăng</span>
                          <span className="font-mono font-semibold text-emerald-300 tabular-nums">
                            {fmtNum(counts.published)}
                          </span>
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>

              {(distribution?.queue_items.length ?? 0) > 0 ? (
                <div className="mt-3 space-y-1.5 border-t border-edge/70 pt-3">
                  <div className="text-[11px] font-medium text-ink-mute uppercase">
                    Hàng đợi phân phối gần đây
                  </div>
                  <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                    {distribution!.queue_items.map((item) => (
                      <div
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge/70 bg-panel/50 px-3 py-2 text-xs"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <Badge tone="neutral" className="font-mono text-[10px] uppercase">
                              {item.platform}
                            </Badge>
                            <Badge
                              tone={
                                item.status === 'published'
                                  ? 'emerald'
                                  : item.status === 'scheduled'
                                    ? 'violet'
                                    : 'amber'
                              }
                              className="text-[10px]"
                            >
                              {item.status}
                            </Badge>
                            <span className="truncate font-medium text-ink">{item.title}</span>
                          </div>
                          {item.copy_preview ? (
                            <div className="mt-0.5 truncate text-[11px] text-ink-mute">
                              {item.copy_preview}
                            </div>
                          ) : null}
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px] text-ink-dim">
                          <span>
                            {item.scheduled_at
                              ? formatDateTime(item.scheduled_at)
                              : formatDateTime(item.created_at)}
                          </span>
                          {item.remote_url ? (
                            <a
                              href={item.remote_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 rounded border border-edge px-1.5 py-0.5 text-[10px] text-ink-dim hover:border-accent hover:text-ink"
                            >
                              <IconExternal size={10} />
                            </a>
                          ) : null}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </Card>

            <Card className="flex flex-col justify-between p-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <IconSparkles size={16} className="text-amber-300" />
                    <h2 className="text-sm font-semibold text-ink">
                      Tầng Kiếm tiền & Offer (Pha D — Mặc định TẮT)
                    </h2>
                  </div>
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-edge bg-deep/60 p-2.5 text-center">
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Tổng Offer</div>
                    <div className="font-mono text-base font-semibold text-ink tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Đang bật</div>
                    <div className="font-mono text-base font-semibold text-emerald-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.active_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Lượt click</div>
                    <div className="font-mono text-base font-semibold text-amber-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_clicks ?? 0)}
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between gap-2 border-t border-edge/70 pt-3">
                <Badge tone={distribution?.monetization_auto_inject ? 'emerald' : 'neutral'}>
                  {distribution?.monetization_auto_inject ? 'ĐANG BẬT' : 'ĐANG TẮT'}
                </Badge>
                <Button
                  variant={distribution?.monetization_auto_inject ? 'primary' : 'ghost'}
                  size="sm"
                  onClick={() => void handleToggleCommerce()}
                  disabled={togglingCommerce}
                >
                  {distribution?.monetization_auto_inject
                    ? 'Auto-Inject CTA: ĐANG BẬT'
                    : 'Auto-Inject CTA: ĐANG TẮT'}
                </Button>
              </div>
            </Card>
          </div>
              </Card>
            ))}
          </div>

          {/* Winning Category & Recommendations */}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card className="p-4">
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <IconChart size={16} className="text-emerald-400" />
                  <h2 className="text-sm font-semibold text-ink">Hiệu suất theo chủ đề</h2>
                </div>
                <span className="text-[11px] text-ink-mute">Xếp theo Views TB / Video</span>
              </div>

              <div className="space-y-3">
                {(data?.category_performance ?? []).map((cat) => {
                  const pct = Math.max(4, Math.round((cat.avg_views / maxCategoryAvg) * 100))
                  return (
                    <div key={cat.category} className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2 text-xs">
                        <div className="flex items-center gap-2">
                          <Badge tone={categoryTone(cat.category)}>{cat.category}</Badge>
                          {cat.is_winner ? (
                            <Badge tone="emerald">Đang dẫn đầu</Badge>
                          ) : null}

          {/* 4-Platform Distribution Matrix & Phase D Monetization */}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="p-4 lg:col-span-2">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <IconRadar size={16} className="text-accent" />
                  <h2 className="text-sm font-semibold text-ink">
                    Ma trận Phân phối 4 Nền tảng (YouTube · Facebook · Instagram · X)
                  </h2>
                </div>
                <span className="font-mono text-[11px] text-ink-mute">
                  Hàng đợi: {distribution?.queue_items.length ?? 0} mục
                </span>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {[
                  { key: 'youtube', label: 'YouTube' },
                  { key: 'facebook', label: 'Facebook' },
                  { key: 'instagram', label: 'Instagram' },
                  { key: 'x', label: 'X' },
                ].map((plat) => {
                  const counts = distribution?.platform_counts?.[plat.key] ??
                    distribution?.platform_counts?.[plat.label] ?? {
                      queued: 0,
                      scheduled: 0,
                      published: 0,
                    }
                  return (
                    <div
                      key={plat.key}
                      className="rounded-lg border border-edge bg-deep/60 p-3 text-xs"
                    >
                      <div className="font-semibold text-ink">{plat.label}</div>
                      <div className="mt-2 space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Chờ đăng</span>
                          <span className="font-mono font-semibold text-amber-300 tabular-nums">
                            {fmtNum(counts.queued)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã lên lịch</span>
                          <span className="font-mono font-semibold text-violet-300 tabular-nums">
                            {fmtNum(counts.scheduled)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã đăng</span>
                          <span className="font-mono font-semibold text-emerald-300 tabular-nums">
                            {fmtNum(counts.published)}
                          </span>
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>

              {(distribution?.queue_items.length ?? 0) > 0 ? (
                <div className="mt-3 space-y-1.5 border-t border-edge/70 pt-3">
                  <div className="text-[11px] font-medium text-ink-mute uppercase">
                    Hàng đợi phân phối gần đây
                  </div>
                  <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                    {distribution!.queue_items.map((item) => (
                      <div
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge/70 bg-panel/50 px-3 py-2 text-xs"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <Badge tone="neutral" className="font-mono text-[10px] uppercase">
                              {item.platform}
                            </Badge>
                            <Badge
                              tone={
                                item.status === 'published'
                                  ? 'emerald'
                                  : item.status === 'scheduled'
                                    ? 'violet'
                                    : 'amber'
                              }
                              className="text-[10px]"
                            >
                              {item.status}
                            </Badge>
                            <span className="truncate font-medium text-ink">{item.title}</span>
                          </div>
                          {item.copy_preview ? (
                            <div className="mt-0.5 truncate text-[11px] text-ink-mute">
                              {item.copy_preview}
                            </div>
                          ) : null}
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px] text-ink-dim">
                          <span>
                            {item.scheduled_at
                              ? formatDateTime(item.scheduled_at)
                              : formatDateTime(item.created_at)}
                          </span>
                          {item.remote_url ? (
                            <a
                              href={item.remote_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 rounded border border-edge px-1.5 py-0.5 text-[10px] text-ink-dim hover:border-accent hover:text-ink"
                            >
                              <IconExternal size={10} />
                            </a>
                          ) : null}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </Card>

            <Card className="flex flex-col justify-between p-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <IconSparkles size={16} className="text-amber-300" />
                    <h2 className="text-sm font-semibold text-ink">
                      Tầng Kiếm tiền & Offer (Pha D — Mặc định TẮT)
                    </h2>
                  </div>
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-edge bg-deep/60 p-2.5 text-center">
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Tổng Offer</div>
                    <div className="font-mono text-base font-semibold text-ink tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Đang bật</div>
                    <div className="font-mono text-base font-semibold text-emerald-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.active_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Lượt click</div>
                    <div className="font-mono text-base font-semibold text-amber-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_clicks ?? 0)}
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between gap-2 border-t border-edge/70 pt-3">
                <Badge tone={distribution?.monetization_auto_inject ? 'emerald' : 'neutral'}>
                  {distribution?.monetization_auto_inject ? 'ĐANG BẬT' : 'ĐANG TẮT'}
                </Badge>
                <Button
                  variant={distribution?.monetization_auto_inject ? 'primary' : 'ghost'}
                  size="sm"
                  onClick={() => void handleToggleCommerce()}
                  disabled={togglingCommerce}
                >
                  {distribution?.monetization_auto_inject
                    ? 'Auto-Inject CTA: ĐANG BẬT'
                    : 'Auto-Inject CTA: ĐANG TẮT'}
                </Button>
              </div>
            </Card>
          </div>
                          <span className="text-ink-mute">({cat.video_count} video)</span>
                        </div>
                        <div className="font-mono text-ink tabular-nums">
                          {fmtNum(Math.round(cat.avg_views))} TB · {fmtNum(cat.total_likes)} tim
                        </div>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-deep">
                        <div
                          className={`h-full rounded-full transition-all ${
                            cat.is_winner ? 'bg-emerald-400' : 'bg-accent/70'
                          }`}
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  )
                })}
              </div>
            </Card>

            <Card className="p-4">
              <div className="mb-3 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <IconSparkles size={16} className="text-amber-300" />
                  <h2 className="text-sm font-semibold text-ink">Khai thác nội dung thắng cuộc (ASMR)</h2>
                </div>
                <Badge tone="emerald">Ưu tiên nhân bản</Badge>
              </div>

              <div className="space-y-2.5">
                {(data?.recommendations ?? []).map((rec) => (
                  <div
                    key={rec.mode}
                    className="rounded-lg border border-edge/80 bg-deep/50 p-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-medium text-accent">
                        {rec.mode}
                      </span>
                      <span className="flex items-center gap-1 text-[10px] text-ink-mute">
                        <IconBolt size={11} />
                        <span>{rec.expected_hook}</span>
                      </span>
                    </div>
                    <div className="mt-1 font-medium text-ink">US: {rec.title_en}</div>
                    <div className="text-ink-dim">JP: {rec.title_ja}</div>
                    <div className="mt-1 text-[11px] text-ink-mute">{rec.reason}</div>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          {/* Video Leaderboard */}
          <Card className="p-4">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-semibold text-ink">
                  Bảng xếp hạng Video Live ({filteredVideos.length})
                </h2>
                <p className="text-xs text-ink-mute">
                  Dữ liệu thực tế từng video đang hiển thị trên các kênh YouTube đã kết nối
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Select
                  value={regionFilter}
                  onChange={(e) => setRegionFilter(e.target.value)}
                  className="h-8 text-xs"
                >
                  <option value="all">Tất cả kênh</option>
                  <option value="US">Kênh US</option>
                  <option value="JP">Kênh JP</option>
                </Select>

                <Select
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  className="h-8 text-xs"
                >
                  <option value="all">Tất cả chủ đề</option>
                  {categories.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </Select>

                <Select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as 'views' | 'likes' | 'newest')}
                  className="h-8 text-xs"
                >
                  <option value="views">Nhiều Views nhất</option>
                  <option value="likes">Nhiều Tim nhất</option>
                  <option value="newest">Mới đăng nhất</option>
                </Select>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-edge text-[11px] text-ink-mute uppercase">
                    <th className="py-2 pr-3 font-medium">Video</th>
                    <th className="px-2 py-2 font-medium">Kênh</th>
                    <th className="px-2 py-2 font-medium">Chủ đề</th>
                    <th className="px-2 py-2 text-right font-medium">Views</th>
                    <th className="px-2 py-2 text-right font-medium">Tim</th>
                    <th className="px-2 py-2 text-right font-medium">Cmt</th>
                    <th className="px-2 py-2 text-right font-medium">Tương tác</th>
                    <th className="px-2 py-2 font-medium">Ngày đăng</th>
                    <th className="py-2 pl-2 text-right font-medium">Link</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-edge/50">
                  {filteredVideos.map((v) => (
                    <tr key={v.video_id} className="hover:bg-panel/40">
                      <td className="py-2.5 pr-3">
                        <div className="flex items-center gap-2.5">
                          {v.thumbnail_url ? (
                            <img
                              src={v.thumbnail_url}
                              alt={v.title}
                              className="h-12 w-8 shrink-0 rounded border border-edge object-cover"
                            />
                          ) : (
                            <div className="h-12 w-8 shrink-0 rounded border border-edge bg-deep" />
                          )}
                          <div className="max-w-xs font-medium text-ink line-clamp-2">
                            {v.title}
                          </div>
                        </div>
                      </td>
                      <td className="px-2 py-2.5 whitespace-nowrap">
                        <Badge tone={regionTone(v.market_region)} className="font-mono text-[10px]">
                          {v.fleet_code || v.market_region} · {v.market_region}
                        </Badge>
                      </td>
                      <td className="px-2 py-2.5 whitespace-nowrap">
                        <Badge tone={categoryTone(v.category)} className="text-[10px]">
                          {v.category}
                        </Badge>
                      </td>
                      <td className="px-2 py-2.5 text-right font-mono font-semibold text-ink tabular-nums">
                        {fmtNum(v.views)}
                      </td>
                      <td className="px-2 py-2.5 text-right font-mono text-amber-300 tabular-nums">
                        {fmtNum(v.likes)}
                      </td>
                      <td className="px-2 py-2.5 text-right font-mono text-ink-dim tabular-nums">
                        {fmtNum(v.comments)}
                      </td>
                      <td className="px-2 py-2.5 text-right font-mono text-violet-300 tabular-nums">
                        {v.engagement_rate.toFixed(2)}%
                      </td>
                      <td className="px-2 py-2.5 whitespace-nowrap font-mono text-[11px] text-ink-mute">
                        {v.published_at ? v.published_at.slice(0, 10) : '—'}
                      </td>
                      <td className="py-2.5 pl-2 text-right">
                        <a
                          href={v.youtube_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center gap-1 rounded border border-edge px-2 py-1 text-[11px] text-ink-dim transition-colors hover:border-accent hover:text-ink"
                        >
                          <span>Mở</span>
                          <IconExternal size={11} />
                        </a>
                      </td>
                    </tr>
                  ))}
                  {filteredVideos.length === 0 ? (
                    <tr>
                      <td colSpan={9} className="py-8 text-center text-ink-mute">
                        Không có video phù hợp bộ lọc hiện tại.
                      </td>
                    </tr>
                  ) : null}

          {/* 4-Platform Distribution Matrix & Phase D Monetization */}
          <div className="grid gap-4 lg:grid-cols-3">
            <Card className="p-4 lg:col-span-2">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <IconRadar size={16} className="text-accent" />
                  <h2 className="text-sm font-semibold text-ink">
                    Ma trận Phân phối 4 Nền tảng (YouTube · Facebook · Instagram · X)
                  </h2>
                </div>
                <span className="font-mono text-[11px] text-ink-mute">
                  Hàng đợi: {distribution?.queue_items.length ?? 0} mục
                </span>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {[
                  { key: 'youtube', label: 'YouTube' },
                  { key: 'facebook', label: 'Facebook' },
                  { key: 'instagram', label: 'Instagram' },
                  { key: 'x', label: 'X' },
                ].map((plat) => {
                  const counts = distribution?.platform_counts?.[plat.key] ??
                    distribution?.platform_counts?.[plat.label] ?? {
                      queued: 0,
                      scheduled: 0,
                      published: 0,
                    }
                  return (
                    <div
                      key={plat.key}
                      className="rounded-lg border border-edge bg-deep/60 p-3 text-xs"
                    >
                      <div className="font-semibold text-ink">{plat.label}</div>
                      <div className="mt-2 space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Chờ đăng</span>
                          <span className="font-mono font-semibold text-amber-300 tabular-nums">
                            {fmtNum(counts.queued)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã lên lịch</span>
                          <span className="font-mono font-semibold text-violet-300 tabular-nums">
                            {fmtNum(counts.scheduled)}
                          </span>
                        </div>
                        <div className="flex items-center justify-between">
                          <span className="text-ink-mute">Đã đăng</span>
                          <span className="font-mono font-semibold text-emerald-300 tabular-nums">
                            {fmtNum(counts.published)}
                          </span>
                        </div>
                      </div>
                    </div>
                  )
                })}
              </div>

              {(distribution?.queue_items.length ?? 0) > 0 ? (
                <div className="mt-3 space-y-1.5 border-t border-edge/70 pt-3">
                  <div className="text-[11px] font-medium text-ink-mute uppercase">
                    Hàng đợi phân phối gần đây
                  </div>
                  <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                    {distribution!.queue_items.map((item) => (
                      <div
                        key={item.id}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-edge/70 bg-panel/50 px-3 py-2 text-xs"
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-1.5">
                            <Badge tone="neutral" className="font-mono text-[10px] uppercase">
                              {item.platform}
                            </Badge>
                            <Badge
                              tone={
                                item.status === 'published'
                                  ? 'emerald'
                                  : item.status === 'scheduled'
                                    ? 'violet'
                                    : 'amber'
                              }
                              className="text-[10px]"
                            >
                              {item.status}
                            </Badge>
                            <span className="truncate font-medium text-ink">{item.title}</span>
                          </div>
                          {item.copy_preview ? (
                            <div className="mt-0.5 truncate text-[11px] text-ink-mute">
                              {item.copy_preview}
                            </div>
                          ) : null}
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px] text-ink-dim">
                          <span>
                            {item.scheduled_at
                              ? formatDateTime(item.scheduled_at)
                              : formatDateTime(item.created_at)}
                          </span>
                          {item.remote_url ? (
                            <a
                              href={item.remote_url}
                              target="_blank"
                              rel="noreferrer"
                              className="inline-flex items-center gap-1 rounded border border-edge px-1.5 py-0.5 text-[10px] text-ink-dim hover:border-accent hover:text-ink"
                            >
                              <IconExternal size={10} />
                            </a>
                          ) : null}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ) : null}
            </Card>

            <Card className="flex flex-col justify-between p-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <IconSparkles size={16} className="text-amber-300" />
                    <h2 className="text-sm font-semibold text-ink">
                      Tầng Kiếm tiền & Offer (Pha D — Mặc định TẮT)
                    </h2>
                  </div>
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-edge bg-deep/60 p-2.5 text-center">
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Tổng Offer</div>
                    <div className="font-mono text-base font-semibold text-ink tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Đang bật</div>
                    <div className="font-mono text-base font-semibold text-emerald-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.active_offers ?? 0)}
                    </div>
                  </div>
                  <div>
                    <div className="text-[10px] text-ink-mute uppercase">Lượt click</div>
                    <div className="font-mono text-base font-semibold text-amber-300 tabular-nums">
                      {fmtNum(distribution?.offers_summary.total_clicks ?? 0)}
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between gap-2 border-t border-edge/70 pt-3">
                <Badge tone={distribution?.monetization_auto_inject ? 'emerald' : 'neutral'}>
                  {distribution?.monetization_auto_inject ? 'ĐANG BẬT' : 'ĐANG TẮT'}
                </Badge>
                <Button
                  variant={distribution?.monetization_auto_inject ? 'primary' : 'ghost'}
                  size="sm"
                  onClick={() => void handleToggleCommerce()}
                  disabled={togglingCommerce}
                >
                  {distribution?.monetization_auto_inject
                    ? 'Auto-Inject CTA: ĐANG BẬT'
                    : 'Auto-Inject CTA: ĐANG TẮT'}
                </Button>
              </div>
            </Card>
          </div>
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </PageShell>
  )
}
