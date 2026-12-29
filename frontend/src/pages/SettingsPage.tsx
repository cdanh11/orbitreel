import { useCallback, useEffect, useState } from 'react'
import {
  IconBolt,
  IconCloud,
  IconCopy,
  IconExternal,
  IconRefresh,
  IconSliders,
  IconYoutube,
} from '../components/Icons'
import { PageShell } from '../components/PageShell'
import { StatusDot } from '../components/StatusDot'
import { useStealth } from '../components/StealthContext'
import { useToast } from '../components/ToastProvider'
import { Badge, Button, Card, Field, TextInput } from '../components/ui'
import {
  getDailyDigest,
  getMaintenanceStatus,
  getOrbitReelApiKey,
  getSchedulerApiKey,
  getYouTubeAuthUrl,
  getYouTubeStatus,
  listPublishersStatus,
  notifyDailyDigest,
  runMaintenanceNow,
  setOrbitReelApiKey,
  setSchedulerApiKey,
  type DailyDigest,
  type MaintenanceStatus,
  type PublisherStatus,
  type YouTubeOAuthStatus,
} from '../lib/api'
import { formatDateTime } from '../lib/format'
import { useDoctor } from '../lib/useDoctor'

export function SettingsPage() {
  const toast = useToast()
  const { maskChannel, maskHandle } = useStealth()
  const { report, error, loading, reload } = useDoctor()
  const [orbitKey, setOrbitKeyState] = useState(getOrbitReelApiKey())
  const [schedulerKey, setSchedulerKeyState] = useState(getSchedulerApiKey())
  const [digest, setDigest] = useState<DailyDigest | null>(null)
  const [ytStatus, setYtStatus] = useState<YouTubeOAuthStatus | null>(null)
  const [maintenance, setMaintenance] = useState<MaintenanceStatus | null>(null)
  const [publishers, setPublishers] = useState<PublisherStatus[]>([])
  const [sendingDigest, setSendingDigest] = useState(false)
  const [runningMaintenance, setRunningMaintenance] = useState(false)
  const [connectingChannelId, setConnectingChannelId] = useState<number | null>(null)

  const loadExtra = useCallback(async () => {
    const [digRes, ytRes, maintRes, pubRes] = await Promise.allSettled([
      getDailyDigest(),
      getYouTubeStatus(),
      getMaintenanceStatus(),
      listPublishersStatus(),
    ])
    if (digRes.status === 'fulfilled') setDigest(digRes.value)
    if (ytRes.status === 'fulfilled') setYtStatus(ytRes.value)
    if (maintRes.status === 'fulfilled') setMaintenance(maintRes.value)
    if (pubRes.status === 'fulfilled') setPublishers(pubRes.value)
  }, [])

  useEffect(() => {
    void loadExtra()
  }, [loadExtra])

  const handleOrbitKeyChange = (value: string) => {
    setOrbitKeyState(value)
    setOrbitReelApiKey(value)
  }

  const handleSchedulerKeyChange = (value: string) => {
    setSchedulerKeyState(value)
    setSchedulerApiKey(value)
  }

  const handleNotifyDigest = async () => {
    setSendingDigest(true)
    try {
      const res = await notifyDailyDigest()
      if (res.sent) {
        toast.success(`Đã gửi báo cáo ngày (${res.channels.join(', ')})`)
      } else {
        toast.info(res.detail || 'Chưa cấu hình Telegram/Discord webhook trong .env')
      }
      await loadExtra()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setSendingDigest(false)
    }
  }

  const handleCopyRedirectUri = async () => {
    const uri = ytStatus?.redirect_uri || 'http://127.0.0.1:8000/api/youtube/oauth-callback'
    try {
      await navigator.clipboard.writeText(uri)
      toast.success('Đã copy Redirect URI')
    } catch {
      toast.error('Không thể copy Redirect URI')
    }
  }

  const handleConnectOAuth = async (channelId: number) => {
    setConnectingChannelId(channelId)
    try {
      const res = await getYouTubeAuthUrl(channelId)
      const url = res.auth_url || res.url
      if (url) {
        window.open(url, '_blank', 'noopener,noreferrer')
        toast.info('Đã mở trang đăng nhập Google OAuth ở tab mới')
      } else {
        toast.error('Backend không trả về URL OAuth')
      }
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setConnectingChannelId(null)
    }
  }

  const handleRunMaintenance = async () => {
    setRunningMaintenance(true)
    try {
      const res = await runMaintenanceNow()
      const removed = res.cleanup?.removed_files ?? res.removed_files ?? 0
      toast.success(`Đã sao lưu SQLite DB và dọn ${removed} tệp cache cũ`)
      await loadExtra()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setRunningMaintenance(false)
    }
  }

  const handleCopyAutoStart = async () => {
    const cmd = 'powershell -ExecutionPolicy Bypass -File scripts\\install-autostart.ps1'
    try {
      await navigator.clipboard.writeText(cmd)
      toast.success('Đã copy lệnh cài Auto-Start Windows')
    } catch {
      toast.error('Không thể copy lệnh')
    }
  }

  const telegramCheck = report?.checks.find((c) => c.key.toLowerCase().includes('telegram'))
  const discordCheck = report?.checks.find((c) => c.key.toLowerCase().includes('discord'))
  const telegramReady =
    digest?.telegram_configured ?? (telegramCheck ? telegramCheck.status === 'ok' : false)
  const discordReady =
    digest?.discord_configured ?? (discordCheck ? discordCheck.status === 'ok' : false)

  const overallBadge = report ? (
    report.overall === 'ok' ? (
      <Badge tone="emerald">Môi trường sẵn sàng</Badge>
    ) : report.overall === 'warn' ? (
      <Badge tone="amber">{report.counts.warn} cảnh báo</Badge>
    ) : (
      <Badge tone="red">{report.counts.fail} lỗi</Badge>
    )
  ) : undefined

  return (
    <PageShell
      title="Cài đặt & OAuth"
      badge={overallBadge}
      subtitle="Kết nối YouTube Data API v3 (OAuth 2.0), Daily Digest Webhook và kiểm tra môi trường render"
      actions={
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            void reload()
            void loadExtra()
          }}
          disabled={loading}
        >
          <IconRefresh size={14} />
          <span>{loading ? 'Đang kiểm tra…' : 'Kiểm tra lại'}</span>
        </Button>
      }
    >
      {error ? (
        <p className="mb-4 rounded-xl border border-neg/40 bg-neg/10 px-4 py-3 text-sm text-neg">
          {error}
        </p>
      ) : null}

      {/* YouTube Data API v3 (OAuth 2.0) & 4-Channel Connect Panel */}
      <Card className="mb-6">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-edge pb-4">
          <div>
            <div className="flex items-center gap-2">
              <IconYoutube size={18} className="text-neg" />
              <h2 className="text-base font-medium text-ink">
                YouTube Data API v3 (OAuth 2.0) &amp; Kết nối Kênh
              </h2>
              <Badge tone={ytStatus?.oauth_configured ? 'emerald' : 'amber'}>
                {ytStatus?.oauth_configured
                  ? 'client_secrets.json sẵn sàng'
                  : 'Chưa có client_secrets.json'}
              </Badge>
            </div>
            <p className="mt-1 text-xs text-ink-dim">
              Đặt file OAuth Desktop/Web từ Google Cloud Console tại{' '}
              <code className="rounded bg-deep px-1.5 py-0.5 font-mono text-accent">
                {ytStatus?.client_secrets_path || 'data/oauth/client_secrets.json'}
              </code>{' '}
              để đồng bộ số liệu thật, đọc bình luận và hẹn giờ đăng video tự động.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <code className="hidden rounded-lg border border-edge bg-deep px-2.5 py-1.5 font-mono text-[11px] text-ink-dim sm:inline">
              {ytStatus?.redirect_uri || 'http://127.0.0.1:8000/api/youtube/oauth-callback'}
            </code>
            <Button variant="ghost" size="sm" onClick={() => void handleCopyRedirectUri()}>
              <IconCopy size={13} />
              <span>Copy Redirect URI</span>
            </Button>
          </div>
        </div>

        <div className="mt-4">
          {(ytStatus?.channels ?? []).length === 0 ? (
            <p className="py-4 text-xs text-ink-mute">
              Chưa có kênh nào. Hãy khởi tạo 4 kênh mẫu ở Tổng quan Fleet hoặc tạo kênh ở trang Kênh.
            </p>
          ) : (
            <div className="grid gap-3 md:grid-cols-2">
              {(ytStatus?.channels ?? []).map((ch, idx) => (
                <div
                  key={ch.channel_id}
                  className="flex items-center justify-between gap-3 rounded-xl border border-edge bg-deep px-4 py-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      {ch.market_region ? (
                        <Badge tone="neutral">{ch.market_region}</Badge>
                      ) : null}
                      {ch.fleet_code ? (
                        <Badge tone="amber">{ch.fleet_code}</Badge>
                      ) : null}
                      <span className="truncate text-sm font-medium text-ink">
                        {maskChannel(ch.name, ch.fleet_code, idx)}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center gap-2 text-xs text-ink-mute">
                      <span className="font-mono">
                        {maskHandle(ch.youtube_handle, ch.market_region, idx)}
                      </span>
                      <span>·</span>
                      <Badge tone={ch.oauth_connected ? 'emerald' : 'neutral'}>
                        {ch.oauth_connected ? 'Đã kết nối OAuth' : 'Chưa kết nối'}
                      </Badge>
                    </div>
                  </div>

                  <Button
                    variant={ch.oauth_connected ? 'ghost' : 'primary'}
                    size="sm"
                    disabled={connectingChannelId === ch.channel_id}
                    onClick={() => void handleConnectOAuth(ch.channel_id)}
                  >
                    <IconExternal size={13} />
                    <span>
                      {connectingChannelId === ch.channel_id
                        ? 'Đang mở…'
                        : ch.oauth_connected
                          ? 'Kết nối lại'
                          : 'Kết nối Google OAuth'}
                    </span>
                  </Button>
                </div>
              ))}
            </div>
          )}
        </div>
      </Card>

      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        {/* Daily Digest & Webhook Card */}
        <Card>
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <IconBolt size={16} className="text-accent" />
                <h2 className="text-base font-medium text-ink">
                  Daily Digest &amp; Webhook
                </h2>
              </div>
              <p className="mt-1 text-xs text-ink-dim">
                Tự động tổng hợp báo cáo hằng ngày lúc 07:00 và gửi qua Telegram / Discord nếu
                đã cấu hình trong <code className="font-mono text-ink">.env</code>.
              </p>
            </div>
            <Button
              variant="primary"
              size="sm"
              disabled={sendingDigest}
              onClick={() => void handleNotifyDigest()}
            >
              {sendingDigest ? 'Đang gửi…' : 'Gửi thử báo cáo ngày'}
            </Button>
          </div>

          <div className="mt-4 flex flex-wrap items-center gap-2">
            <Badge tone={telegramReady ? 'emerald' : 'neutral'}>
              Telegram: {telegramReady ? 'Đã cấu hình' : 'Chưa bật'}
            </Badge>
            <Badge tone={discordReady ? 'emerald' : 'neutral'}>
              Discord: {discordReady ? 'Đã cấu hình' : 'Chưa bật'}
            </Badge>
            {digest?.notified_at ? (
              <Badge tone="amber">
                Đã gửi gần nhất: {formatDateTime(digest.notified_at)}
              </Badge>
            ) : null}
          </div>

          {digest ? (
            <div className="mt-4 grid grid-cols-3 gap-3 rounded-xl border border-edge bg-deep p-3 text-xs">
              <div>
                <div className="text-ink-mute">Chờ duyệt</div>
                <div className="mt-0.5 font-mono text-sm font-medium text-accent tabular-nums">
                  {digest.pending_review_count}
                </div>
              </div>
              <div>
                <div className="text-ink-mute">Tạo 24h</div>
                <div className="mt-0.5 font-mono text-sm font-medium text-ink tabular-nums">
                  {digest.projects_created_24h}
                </div>
              </div>
              <div>
                <div className="text-ink-mute">Chờ Drive</div>
                <div className="mt-0.5 font-mono text-sm font-medium text-ink tabular-nums">
                  {digest.pending_archival_count}
                </div>
              </div>
            </div>
          ) : null}
        </Card>

        {/* API Keys Card */}
        <Card>
          <div className="flex items-center gap-2">
            <IconSliders size={16} className="text-ai" />
            <h2 className="text-base font-medium text-ink">Khóa API (ORBITREEL_API_KEY &amp; Scheduler)</h2>
          </div>
          <p className="mt-1 mb-4 text-xs text-ink-dim">
            <code className="font-mono text-ink">ORBITREEL_API_KEY</code> tự động gắn vào header{' '}
            <code className="font-mono text-accent">X-API-Key</code> cho các lệnh ghi (duyệt, đối soát, dọn đĩa, tạo ý tưởng).
          </p>
          <div className="space-y-3">
            <Field label="ORBITREEL_API_KEY (X-API-Key)" hint="Lưu tại localStorage.orbitreel_api_key">
              <TextInput
                type="password"
                value={orbitKey}
                onChange={(e) => handleOrbitKeyChange(e.target.value)}
                placeholder="Nhập ORBITREEL_API_KEY..."
              />
            </Field>
            <Field label="X-Scheduler-Key" hint="Khóa lịch chạy cổ điển (tuỳ chọn)">
              <TextInput
                type="password"
                value={schedulerKey}
                onChange={(e) => handleSchedulerKeyChange(e.target.value)}
                placeholder="Nhập khóa Scheduler..."
              />
            </Field>
          </div>
        </Card>
      </div>

      {/* Frozen Feature Flags */}
      <Card className="mb-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-medium text-ink">Feature Flags · Phạm vi Cockpit YouTube JP/US</h2>
            <p className="mt-0.5 text-xs text-ink-dim">
              Các kênh phân phối phụ trợ đang được đóng băng để tập trung 100% vào mục tiêu YPP 2027.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="neutral">Meta (FB / IG): Đang đóng băng</Badge>
            <Badge tone="neutral">X (Twitter): Đang đóng băng</Badge>
            <Badge tone="neutral">Commerce / Affiliate: Đang đóng băng</Badge>
            <Badge tone="emerald">YouTube JP + US: Đang hoạt động</Badge>
          </div>
        </div>
      </Card>

      {/* Vận hành 24/7 & Bảo trì Tự động */}
      <Card className="mb-6">
        <div className="flex flex-wrap items-start justify-between gap-4 border-b border-edge pb-4">
          <div>
            <div className="flex items-center gap-2">
              <IconCloud size={16} className="text-pos" />
              <h2 className="text-base font-medium text-ink">
                Vận hành 24/7 &amp; Bảo trì Tự động
              </h2>
            </div>
            <p className="mt-1 text-xs text-ink-dim">
              Sao lưu SQLite hằng ngày vào <code className="font-mono text-ink">data/backups/</code>,
              dọn cache tạm quá hạn và kiểm tra trạng thái adapter 5 nền tảng.
            </p>
          </div>
          <Button
            variant="primary"
            size="sm"
            disabled={runningMaintenance}
            onClick={() => void handleRunMaintenance()}
          >
            <IconRefresh size={13} />
            <span>
              {runningMaintenance ? 'Đang bảo trì…' : 'Sao lưu DB & Dọn Cache ngay'}
            </span>
          </Button>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-5 text-xs">
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Bản sao lưu DB</div>
            <div className="mt-0.5 font-mono text-base font-medium text-accent tabular-nums">
              {maintenance?.backup_count ?? 0}
            </div>
          </div>
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Backup gần nhất</div>
            <div className="mt-0.5 font-mono text-xs text-ink">
              {maintenance?.latest_backup_at
                ? formatDateTime(maintenance.latest_backup_at)
                : 'Chưa có'}
            </div>
          </div>
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Dung lượng cache/</div>
            <div className="mt-0.5 font-mono text-base font-medium text-ink tabular-nums">
              {(maintenance?.cache_mb ?? 0).toFixed(1)} MB
            </div>
          </div>
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Dung lượng out/</div>
            <div className="mt-0.5 font-mono text-base font-medium text-ink tabular-nums">
              {(maintenance?.out_mb ?? 0).toFixed(1)} MB
            </div>
          </div>
          <div className="rounded-xl border border-edge bg-deep p-3">
            <div className="text-ink-mute">Ổ đĩa trống</div>
            <div className="mt-0.5 font-mono text-base font-medium text-pos tabular-nums">
              {(maintenance?.free_disk_gb ?? 0).toFixed(1)} GB
            </div>
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-edge/70 bg-deep px-4 py-3 text-xs">
          <div className="min-w-0">
            <div className="text-ink-mute">Lệnh tự khởi động cùng Windows (Task Scheduler):</div>
            <code className="mt-1 block truncate font-mono text-accent">
              powershell -ExecutionPolicy Bypass -File scripts\install-autostart.ps1
            </code>
          </div>
          <Button variant="ghost" size="sm" onClick={() => void handleCopyAutoStart()}>
            <IconCopy size={13} />
            <span>Copy lệnh</span>
          </Button>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-xs text-ink-mute mr-1">Publisher 5 nền tảng:</span>
          {(publishers.length > 0
            ? publishers
            : [
                { platform: 'youtube', configured: Boolean(ytStatus?.oauth_configured) },
                { platform: 'tiktok', configured: false },
                { platform: 'facebook', configured: false },
                { platform: 'instagram', configured: false },
                { platform: 'x', configured: false },
              ]
          ).map((pub) => {
            const ready = Boolean(pub.configured || pub.authenticated || pub.connected)
            return (
              <Badge key={pub.platform} tone={ready ? 'emerald' : 'neutral'}>
                {pub.platform}: {ready ? 'Sẵn sàng' : 'Chưa cấu hình'}
              </Badge>
            )
          })}
        </div>
      </Card>

      {/* Doctor Environment Checks */}
      {report ? (
        <section className="overflow-hidden rounded-xl border border-edge bg-panel">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-edge px-5 py-3.5">
            <div className="flex items-center gap-2">
              <IconCloud size={15} className="text-ink-dim" />
              <h2 className="text-sm font-medium text-ink">Kiểm tra hệ thống (Doctor)</h2>
            </div>
            <span className="font-mono text-xs text-ink-mute">{report.project_root}</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-sm">
              <thead>
                <tr className="border-b border-edge text-left">
                  <th className="px-5 py-3 text-xs font-normal text-ink-mute">Hạng mục</th>
                  <th className="px-5 py-3 text-xs font-normal text-ink-mute">Trạng thái</th>
                  <th className="px-5 py-3 text-xs font-normal text-ink-mute">Chi tiết</th>
                </tr>
              </thead>
              <tbody>
                {report.checks.map((check) => (
                  <tr
                    key={check.key}
                    className="border-b border-edge/60 align-top last:border-b-0 hover:bg-raised/60"
                  >
                    <td className="px-5 py-3 font-medium whitespace-nowrap text-ink">
                      {check.label}
                    </td>
                    <td className="px-5 py-3">
                      <StatusDot status={check.status} />
                    </td>
                    <td className="px-5 py-3 break-words text-ink-dim">{check.detail}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </PageShell>
  )
}
