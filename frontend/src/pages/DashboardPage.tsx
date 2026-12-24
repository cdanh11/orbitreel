import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  IconBolt,
  IconCalendar,
  IconCloud,
  IconExternal,
  IconEye,
  IconEyeOff,
  IconFlame,
  IconGlobe,
  IconInbox,
  IconRefresh,
  IconShield,
  IconSparkles,
  IconYoutube,
} from '../components/Icons'
import { PageShell } from '../components/PageShell'
import { StatusDot } from '../components/StatusDot'
import { useStealth } from '../components/StealthContext'
import { useToast } from '../components/ToastProvider'
import { ReviewWorkbench } from '../components/studio/ReviewWorkbench'
import {
  Badge,
  Button,
  Card,
  ProgressBar,
  SkeletonCard,
  type BadgeTone,
} from '../components/ui'
import {
  createRandomHealingProject,
  discoverTrends,
  getAdminSummary,
  getDailyDigest,
  getMcnOverview,
  scanInboxProjects,
  seedFleetChannels,
  syncYouTubeMetrics,
  type AdminSummary,
  type DailyDigest,
  type McnFleetChannel,
  type McnOverview,
} from '../lib/api'
import { useDoctor } from '../lib/useDoctor'

const MILESTONES = [
  { key: '0h', label: '0h Video #1', minSeconds: 0 },
  { key: '24h', label: '24h Seed', minSeconds: 86400 },
  { key: '7d', label: '7d Tuần 1', minSeconds: 7 * 86400 },
  { key: '30d', label: '30d Tháng 1', minSeconds: 30 * 86400 },
  { key: '90d', label: '90d YPP', minSeconds: 90 * 86400 },
]

function formatElapsedParts(totalSeconds: number) {
  const s = Math.max(0, Math.floor(totalSeconds))
  const days = Math.floor(s / 86400)
  const hours = Math.floor((s % 86400) / 3600)
  const minutes = Math.floor((s % 3600) / 60)
  const seconds = s % 60
  return {
    days: String(days).padStart(2, '0'),
    hours: String(hours).padStart(2, '0'),
    minutes: String(minutes).padStart(2, '0'),
    seconds: String(seconds).padStart(2, '0'),
  }
}

function monetizationPill(mode: string): { label: string; tone: BadgeTone } {
  if (mode === 'affiliate_cta') return { label: 'Affiliate', tone: 'amber' }
  if (mode === 'dropship_cta') return { label: 'Dropship', tone: 'violet' }
  return { label: 'YPP AdSense', tone: 'emerald' }
}

function marketTone(region: string): BadgeTone {
  const r = region.toUpperCase()
  if (r === 'US') return 'emerald'
  if (r === 'JP') return 'violet'
  return 'amber'
}

function greetingByHour(): string {
  const hour = new Date().getHours()
  if (hour < 12) return 'Chào buổi sáng, Admin'
  if (hour < 18) return 'Chào buổi chiều, Admin'
  return 'Chào buổi tối, Admin'
}

export function DashboardPage() {
  const toast = useToast()
  const { stealth, toggleStealth, maskChannel, maskHandle } = useStealth()
  const { report, loading: doctorLoading, reload: reloadDoctor } = useDoctor()

  const [mcn, setMcn] = useState<McnOverview | null>(null)
  const [summary, setSummary] = useState<AdminSummary | null>(null)
  const [digest, setDigest] = useState<DailyDigest | null>(null)
  const [loading, setLoading] = useState(true)

  const [yppTab, setYppTab] = useState<string>('lead')
  const [nowMs, setNowMs] = useState(() => Date.now())

  const [seeding, setSeeding] = useState(false)
  const [syncingYt, setSyncingYt] = useState(false)
  const [healingBusy, setHealingBusy] = useState(false)
  const [trendsBusy, setTrendsBusy] = useState(false)
  const [inboxBusy, setInboxBusy] = useState(false)
  const [workbenchTick, setWorkbenchTick] = useState(0)

  const loadCommandData = useCallback(async () => {
    try {
      const [mcnRes, sumRes, digRes] = await Promise.allSettled([
        getMcnOverview(),
        getAdminSummary(),
        getDailyDigest(),
      ])
      if (mcnRes.status === 'fulfilled') setMcn(mcnRes.value)
      if (sumRes.status === 'fulfilled') setSummary(sumRes.value)
      if (digRes.status === 'fulfilled') setDigest(digRes.value)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadCommandData()
  }, [loadCommandData])

  // Live 1s ticking for Journey Clock
  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])

  const liveElapsedSeconds = useMemo(() => {
    const firstAt = mcn?.journey?.first_video_at
    if (firstAt) {
      const parsed = Date.parse(firstAt)
      if (!Number.isNaN(parsed)) {
        return Math.max(0, Math.floor((nowMs - parsed) / 1000))
      }
    }
    return mcn?.journey?.elapsed_seconds ?? 0
  }, [mcn?.journey?.first_video_at, mcn?.journey?.elapsed_seconds, nowMs])

  const clock = formatElapsedParts(liveElapsedSeconds)
  const fleet = useMemo(() => mcn?.fleet ?? [], [mcn?.fleet])

  const leadChannel = useMemo<McnFleetChannel | null>(() => {
    if (fleet.length === 0) return null
    return [...fleet].sort(
      (a, b) =>
        b.subscribers + b.watch_hours_365d * 0.25 - (a.subscribers + a.watch_hours_365d * 0.25),
    )[0]
  }, [fleet])

  const activeYppMetrics = useMemo(() => {
    const targets = mcn?.ypp_targets ?? {
      subscribers: 1000,
      watch_hours: 4000,
      shorts_views: 10_000_000,
    }
    if (yppTab === 'aggregate') {
      const agg = mcn?.aggregate
      return {
        label: 'Tổng đội hình',
        subs: agg?.subscribers ?? 0,
        watchHours: agg?.watch_hours_365d ?? 0,
        shortsViews: agg?.shorts_views_90d ?? 0,
        targets,
      }
    }
    if (yppTab === 'lead') {
      return {
        label: leadChannel
          ? maskChannel(leadChannel.name, leadChannel.fleet_code, 0)
          : 'Kênh dẫn đầu',
        subs: leadChannel?.subscribers ?? 0,
        watchHours: leadChannel?.watch_hours_365d ?? 0,
        shortsViews: leadChannel?.shorts_views_90d ?? 0,
        targets,
      }
    }
    const idx = fleet.findIndex((c) => String(c.id ?? c.channel_id) === yppTab)
    const ch = idx >= 0 ? fleet[idx] : leadChannel
    return {
      label: ch ? maskChannel(ch.name, ch.fleet_code, idx >= 0 ? idx : 0) : 'Kênh',
      subs: ch?.subscribers ?? 0,
      watchHours: ch?.watch_hours_365d ?? 0,
      shortsViews: ch?.shorts_views_90d ?? 0,
      targets,
    }
  }, [mcn, yppTab, leadChannel, fleet, maskChannel])

  const handleSeedFleet = async () => {
    setSeeding(true)
    try {
      await seedFleetChannels()
      toast.success('Đã khởi tạo 4 kênh mẫu cân bằng (2 US · 1 JP · 1 VN)')
      await loadCommandData()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setSeeding(false)
    }
  }

  const handleSyncYouTube = async () => {
    setSyncingYt(true)
    try {
      const res = await syncYouTubeMetrics()
      toast.success(res.detail || `Đã đồng bộ số liệu YouTube cho ${res.synced ?? 0} kênh`)
      await loadCommandData()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setSyncingYt(false)
    }
  }

  const handleQuickHealing = async () => {
    setHealingBusy(true)
    try {
      const created = await createRandomHealingProject({ auto_run: true })
      toast.success(`Đã tạo video Healing #${created.id} và đưa vào hàng đợi render`)
      setWorkbenchTick((t) => t + 1)
      void loadCommandData()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setHealingBusy(false)
    }
  }

  const handleDiscoverTrends = async () => {
    setTrendsBusy(true)
    try {
      const res = await discoverTrends({ regions: ['US', 'JP', 'VN'], include_rss: true })
      const blocked = res.blocked_count ?? 0
      toast.success(
        `Săn Trend sạch: +${res.added} chủ đề mới${blocked > 0 ? ` (chặn ${blocked} tin rác/cấm)` : ''}`,
      )
      void loadCommandData()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setTrendsBusy(false)
    }
  }

  const handleScanInbox = async () => {
    setInboxBusy(true)
    try {
      const res = await scanInboxProjects({ auto_run: true })
      toast.success(`Quét inbox/: nhập ${res.imported} dự án, bỏ qua ${res.skipped}`)
      setWorkbenchTick((t) => t + 1)
      void loadCommandData()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setInboxBusy(false)
    }
  }

  const pendingCount = summary?.pending_review_count ?? digest?.pending_review_count ?? 0
  const estimatedMinutes =
    digest?.estimated_review_minutes ?? Math.max(1, Math.ceil(pendingCount * 1.5))
  const attention = report?.checks.filter((c) => c.status !== 'ok') ?? []

  return (
    <PageShell
      title="Tổng quan Đội hình Đa Thị Trường"
      badge={<Badge tone="amber">OrbitReel MCN · 30 phút/ngày</Badge>}
      subtitle="Theo dõi hành trình 90 ngày bật kiếm tiền YPP, đội hình US/JP/VN và duyệt nhanh video hoàn thiện"
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant={stealth ? 'primary' : 'ghost'}
            size="sm"
            onClick={toggleStealth}
            title="Ẩn tên kênh và handle nhạy cảm khi quay màn hình"
          >
            {stealth ? <IconEyeOff size={14} /> : <IconEye size={14} />}
            <span>{stealth ? 'Stealth: BẬT' : 'Stealth: TẮT'}</span>
          </Button>
          <Button
            variant="ai"
            size="sm"
            onClick={() => void handleDiscoverTrends()}
            disabled={trendsBusy}
          >
            <IconFlame size={14} />
            <span>{trendsBusy ? 'Đang săn…' : 'Săn Trend Sạch'}</span>
          </Button>
          <Button
            variant="subtle"
            size="sm"
            onClick={() => void handleSyncYouTube()}
            disabled={syncingYt}
          >
            <IconYoutube size={14} className="text-neg" />
            <span>{syncingYt ? 'Đang sync…' : 'Sync Live YouTube'}</span>
          </Button>
          {fleet.length < 4 ? (
            <Button
              variant="primary"
              size="sm"
              onClick={() => void handleSeedFleet()}
              disabled={seeding}
            >
              <IconGlobe size={14} />
              <span>
                {seeding ? 'Đang khởi tạo…' : 'Khởi tạo 4 Kênh Mẫu (2 US · 1 JP · 1 VN)'}
              </span>
            </Button>
          ) : null}
          <Button
            variant="quiet"
            size="sm"
            onClick={() => {
              void loadCommandData()
              void reloadDoctor()
            }}
            disabled={doctorLoading}
          >
            <IconRefresh size={14} />
          </Button>
        </div>
      }
    >
      {/* Row 1: Project Journey Clock + YPP Monetization KPI Tracker */}
      <div className="mb-6 grid gap-5 lg:grid-cols-12">
        {/* Project Journey Clock */}
        <Card className="flex flex-col justify-between lg:col-span-5">
          <div>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <IconBolt size={16} className="text-accent" />
                <h2 className="text-sm font-medium text-ink">Đồng hồ Hành trình 90 Ngày</h2>
              </div>
              <Badge tone="amber">{mcn?.journey?.milestone_label || 'Khởi động'}</Badge>
            </div>

            <div className="mt-4 grid grid-cols-4 gap-2 text-center">
              {[
                { val: clock.days, unit: 'NGÀY' },
                { val: clock.hours, unit: 'GIỜ' },
                { val: clock.minutes, unit: 'PHÚT' },
                { val: clock.seconds, unit: 'GIÂY' },
              ].map((cell) => (
                <div
                  key={cell.unit}
                  className="rounded-xl border border-edge bg-deep px-2 py-3"
                >
                  <div className="font-mono text-2xl font-medium text-accent tabular-nums">
                    {cell.val}
                  </div>
                  <div className="mt-1 text-[10px] tracking-wider text-ink-mute">
                    {cell.unit}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="mt-4 space-y-2 border-t border-edge/60 pt-3">
            <div className="flex flex-wrap items-center justify-between gap-1.5 text-[11px]">
              {MILESTONES.map((ms) => {
                const reached = liveElapsedSeconds >= ms.minSeconds && Boolean(mcn?.journey?.first_video_at)
                return (
                  <span
                    key={ms.key}
                    className={`rounded px-1.5 py-0.5 ${
                      reached
                        ? 'bg-accent/15 font-medium text-accent'
                        : 'text-ink-mute'
                    }`}
                  >
                    {ms.label}
                  </span>
                )
              })}
            </div>
            <p className="text-xs text-ink-mute">
              {mcn?.journey?.first_video_at
                ? `Mốc video đầu tiên: ${new Date(mcn.journey.first_video_at).toLocaleString('vi-VN')}`
                : 'Chưa có video đầu tiên — tạo 1 video để kích hoạt đồng hồ hành trình YPP.'}
            </p>
          </div>
        </Card>

        {/* YPP Monetization KPI Tracker */}
        <Card className="lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <IconShield size={16} className="text-pos" />
              <h2 className="text-sm font-medium text-ink">Theo dõi Điều kiện Bật Kiếm Tiền (YPP)</h2>
            </div>

            <div className="flex flex-wrap gap-1">
              <button
                type="button"
                onClick={() => setYppTab('lead')}
                className={`rounded-md px-2.5 py-1 text-xs transition-colors ${
                  yppTab === 'lead'
                    ? 'bg-accent font-medium text-deep'
                    : 'bg-raised text-ink-dim hover:text-ink'
                }`}
              >
                Kênh dẫn đầu
              </button>
              {fleet.map((ch, idx) => {
                const cid = String(ch.id ?? ch.channel_id ?? idx)
                const label = ch.fleet_code || maskChannel(ch.name, ch.fleet_code, idx)
                return (
                  <button
                    key={cid}
                    type="button"
                    onClick={() => setYppTab(cid)}
                    className={`rounded-md px-2.5 py-1 text-xs transition-colors ${
                      yppTab === cid
                        ? 'bg-accent font-medium text-deep'
                        : 'bg-raised text-ink-dim hover:text-ink'
                    }`}
                  >
                    {stealth ? `#${idx + 1}` : label}
                  </button>
                )
              })}
              <button
                type="button"
                onClick={() => setYppTab('aggregate')}
                className={`rounded-md px-2.5 py-1 text-xs transition-colors ${
                  yppTab === 'aggregate'
                    ? 'bg-accent font-medium text-deep'
                    : 'bg-raised text-ink-dim hover:text-ink'
                }`}
              >
                Tổng đội hình
              </button>
            </div>
          </div>

          <div className="mt-4 space-y-3.5">
            <div>
              <div className="mb-1 flex items-center justify-between text-xs">
                <span className="text-ink-dim">
                  1. Subscribers ({activeYppMetrics.label})
                </span>
                <span className="font-mono text-ink tabular-nums">
                  {activeYppMetrics.subs.toLocaleString('en-US')} /{' '}
                  {activeYppMetrics.targets.subscribers.toLocaleString('en-US')}
                </span>
              </div>
              <ProgressBar
                value={(activeYppMetrics.subs / Math.max(1, activeYppMetrics.targets.subscribers)) * 100}
                tone="ok"
              />
            </div>

            <div>
              <div className="mb-1 flex items-center justify-between text-xs">
                <span className="text-ink-dim">2A. Giờ xem Long (365 ngày)</span>
                <span className="font-mono text-ink tabular-nums">
                  {activeYppMetrics.watchHours.toFixed(1)}h /{' '}
                  {activeYppMetrics.targets.watch_hours.toLocaleString('en-US')}h
                </span>
              </div>
              <ProgressBar
                value={(activeYppMetrics.watchHours / Math.max(1, activeYppMetrics.targets.watch_hours)) * 100}
                tone="accent"
              />
            </div>

            <div>
              <div className="mb-1 flex items-center justify-between text-xs">
                <span className="text-ink-dim">2B. View Shorts (90 ngày)</span>
                <span className="font-mono text-ink tabular-nums">
                  {activeYppMetrics.shortsViews.toLocaleString('en-US')} / 10,000,000
                </span>
              </div>
              <ProgressBar
                value={(activeYppMetrics.shortsViews / Math.max(1, activeYppMetrics.targets.shorts_views)) * 100}
                tone="accent"
              />
            </div>
          </div>

          {mcn?.editorial ? (
            <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-edge/60 pt-3 text-xs text-ink-mute">
              <span>
                Kiểm duyệt 3 lớp: <strong className="text-pos">{mcn.editorial.auto_approved}</strong> tự duyệt ·{' '}
                <strong className="text-accent">{mcn.editorial.needs_review}</strong> chờ duyệt ·{' '}
                <strong className="text-neg">{mcn.editorial.rejected}</strong> chặn
              </span>
              <Link to="/analytics" className="text-accent hover:underline">
                Xem chi tiết RPM &amp; Audit →
              </Link>
            </div>
          ) : null}
        </Card>
      </div>

      {/* Row 2: Fleet Health Cards (Sức khỏe Đội hình) */}
      <section className="mb-6">
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-medium text-ink">
            Sức khỏe Đội hình ({fleet.length} kênh)
          </h2>
          <Link to="/channels" className="text-xs text-accent hover:underline">
            Cấu hình Kênh →
          </Link>
        </div>

        {loading && !mcn ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <SkeletonCard />
            <SkeletonCard />
            <SkeletonCard />
            <SkeletonCard />
          </div>
        ) : fleet.length === 0 ? (
          <Card className="flex flex-wrap items-center justify-between gap-4 py-6">
            <div>
              <p className="text-sm font-medium text-ink">Chưa có đội hình đa thị trường</p>
              <p className="mt-1 text-xs text-ink-dim">
                Bấm “Khởi tạo 4 Kênh Mẫu (2 US · 1 JP · 1 VN)” để tạo bộ kênh B1–B4 chuẩn YPP.
              </p>
            </div>
            <Button
              variant="primary"
              size="sm"
              onClick={() => void handleSeedFleet()}
              disabled={seeding}
            >
              Khởi tạo 4 Kênh Mẫu
            </Button>
          </Card>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {fleet.map((ch, idx) => {
              const mon = monetizationPill(ch.monetization_mode)
              const displayName = maskChannel(ch.name, ch.fleet_code, idx)
              const displayHandle = maskHandle(ch.youtube_handle, ch.market_region, idx)
              return (
                <Card key={ch.id ?? idx} className="flex flex-col justify-between p-4">
                  <div>
                    <div className="flex items-center justify-between gap-1.5">
                      <div className="flex items-center gap-1.5">
                        <Badge tone={marketTone(ch.market_region || 'VN')}>
                          {ch.market_region || 'VN'}
                        </Badge>
                        {ch.fleet_code ? <Badge tone="neutral">{ch.fleet_code}</Badge> : null}
                      </div>
                      <Badge tone={ch.oauth_connected ? 'emerald' : 'neutral'}>
                        {ch.oauth_connected ? 'OAuth Live' : 'Chưa OAuth'}
                      </Badge>
                    </div>

                    <div className="mt-2.5 truncate text-sm font-medium text-ink">
                      {displayName}
                    </div>
                    <div className="truncate font-mono text-xs text-ink-mute">
                      {displayHandle}
                    </div>
                    {ch.niche ? (
                      <p className="mt-1 line-clamp-1 text-[11px] text-ink-dim">{ch.niche}</p>
                    ) : null}

                    <div className="mt-3 grid grid-cols-3 gap-2 rounded-lg border border-edge/70 bg-deep p-2.5 text-center text-xs">
                      <div>
                        <div className="text-[10px] text-ink-mute">Views</div>
                        <div className="font-mono font-medium text-ink tabular-nums">
                          {ch.total_views.toLocaleString('en-US')}
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-ink-mute">Subs</div>
                        <div className="font-mono font-medium text-accent tabular-nums">
                          {ch.subscribers.toLocaleString('en-US')}
                        </div>
                      </div>
                      <div>
                        <div className="text-[10px] text-ink-mute">Live / Lịch</div>
                        <div className="font-mono font-medium text-pos tabular-nums">
                          {ch.live_video_count}/{ch.scheduled_video_count}
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="mt-3 space-y-2 border-t border-edge/60 pt-2.5 text-[11px]">
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-ink-mute">
                        {ch.posting_schedule_label || ch.timezone}
                      </span>
                      <Badge tone={mon.tone}>{mon.label}</Badge>
                    </div>

                    <div className="flex items-center justify-between">
                      <span className="font-mono text-ink-dim">
                        RPM ~${(ch.estimated_rpm_usd || 0).toFixed(2)}
                      </span>
                      {ch.youtube_channel_id && !stealth ? (
                        <a
                          href={`https://studio.youtube.com/channel/${ch.youtube_channel_id}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-accent hover:underline"
                        >
                          <span>YT Studio</span>
                          <IconExternal size={11} />
                        </a>
                      ) : (
                        <Link to="/settings" className="text-ink-dim hover:text-accent">
                          Kết nối OAuth →
                        </Link>
                      )}
                    </div>
                  </div>
                </Card>
              )
            })}
          </div>
        )}
      </section>

      {/* Row 3: Main Centerpiece ReviewWorkbench */}
      <ReviewWorkbench
        refreshTrigger={workbenchTick}
        onReviewed={() => void loadCommandData()}
      />

      {/* Row 4: Daily Digest Quick Action Bar & 4 KPI Pills */}
      <section className="mt-6 rounded-xl border border-edge bg-panel p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-medium text-ink">{greetingByHour()}</h2>
              {digest?.digest_date ? <Badge tone="neutral">{digest.digest_date}</Badge> : null}
              {(summary?.running_count ?? 0) > 0 ? (
                <Badge tone="violet">{summary?.running_count} đang render</Badge>
              ) : null}
            </div>
            <p className="mt-1 text-xs text-ink-dim">
              Có <strong className="text-accent">{pendingCount}</strong> video chờ duyệt (~
              {pendingCount === 0 ? 0 : estimatedMinutes} phút) ·{' '}
              {summary?.active_rules_count ?? 0} quy tắc tự chạy ·{' '}
              {summary?.pending_archival_count ?? 0} video chờ đẩy Drive
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              size="sm"
              onClick={() => void handleQuickHealing()}
              disabled={healingBusy}
            >
              <IconSparkles size={14} />
              <span>{healingBusy ? 'Đang tạo…' : 'Tạo Healing ngẫu nhiên'}</span>
            </Button>
            <Button
              variant="subtle"
              size="sm"
              onClick={() => void handleScanInbox()}
              disabled={inboxBusy}
            >
              <IconInbox size={14} />
              <span>{inboxBusy ? 'Đang quét…' : 'Quét Inbox'}</span>
            </Button>
            <Link
              to="/studio"
              className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-edge bg-panel px-2.5 text-xs text-ink transition-colors hover:border-ink-mute hover:bg-raised"
            >
              <IconBolt size={13} className="text-accent" />
              <span>Mở AI Studio</span>
            </Link>
            <Link
              to="/automation"
              className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-edge bg-panel px-2.5 text-xs text-ink-dim transition-colors hover:text-ink"
            >
              <IconCalendar size={13} />
              <span>Lịch &amp; Hàng đợi</span>
            </Link>
            <Link
              to="/outputs"
              className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-edge bg-panel px-2.5 text-xs text-ink-dim transition-colors hover:text-ink"
            >
              <IconCloud size={13} />
              <span>Thành phẩm</span>
            </Link>
          </div>
        </div>

        {attention.length > 0 ? (
          <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-edge/60 pt-3 text-xs">
            <span className="text-ink-mute">Cảnh báo môi trường:</span>
            {attention.slice(0, 3).map((chk) => (
              <span key={chk.key} className="inline-flex items-center gap-1.5 text-ink-dim">
                <StatusDot status={chk.status} label={false} />
                <span>{chk.label}</span>
              </span>
            ))}
            <Link to="/settings" className="text-accent hover:underline">
              Kiểm tra chi tiết →
            </Link>
          </div>
        ) : null}
      </section>
    </PageShell>
  )
}
