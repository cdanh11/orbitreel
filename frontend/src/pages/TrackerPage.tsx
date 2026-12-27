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
  getYoutubeLiveTracker,
  toggleAutopilot12h,
  triggerAutopilot12hNow,
  type Autopilot12hStatus,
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
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [togglingAp, setTogglingAp] = useState(false)
  const [runningAp, setRunningAp] = useState(false)

  const [regionFilter, setRegionFilter] = useState<string>('all')
  const [categoryFilter, setCategoryFilter] = useState<string>('all')
  const [sortBy, setSortBy] = useState<'views' | 'likes' | 'newest'>('views')

  const loadTracker = useCallback(
    async (refresh = false) => {
      if (refresh) setRefreshing(true)
      try {
        const [res, ap] = await Promise.all([
          getYoutubeLiveTracker(refresh),
          getAutopilot12hStatus().catch(() => null),
        ])
        setData(res)
        if (ap) setAutopilot(ap)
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

  return (
    <PageShell
      title="Theo dõi Kênh & Hiệu suất"
      subtitle={
        data?.synced_at
          ? `Số liệu thực từ YouTube Data API · Đồng bộ lúc ${formatDateTime(data.synced_at)}`
          : 'Theo dõi tiến độ sản xuất, lượt xem, lượt tim (likes) và chủ đề thắng cuộc'
      }
      actions={
        <Button
          variant="primary"
          size="sm"
          onClick={() => void loadTracker(true)}
          disabled={refreshing}
        >
          <IconRefresh size={14} className={refreshing ? 'animate-spin' : ''} />
          <span>{refreshing ? 'Đang đồng bộ...' : 'Làm mới từ YouTube'}</span>
        </Button>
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

          {/* Pipeline Progress & Autopilot 12h Strip */}
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <IconRadar size={16} className="text-accent" />
                <h2 className="text-sm font-semibold text-ink">Tiến độ dây chuyền sản xuất (Local)</h2>
              </div>
              <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
                <Badge tone="emerald">Hoàn thành: {pipeline?.done ?? 0}</Badge>
                <Badge tone="violet">Đang chạy: {pipeline?.running ?? 0}</Badge>
                <Badge tone="amber">Đang chờ: {pipeline?.queued ?? 0}</Badge>
                <Badge tone="red">Lỗi: {pipeline?.failed ?? 0}</Badge>
                <Badge tone="neutral">Tổng thành phẩm: {pipeline?.total_outputs ?? 0}</Badge>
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
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </PageShell>
  )
}
