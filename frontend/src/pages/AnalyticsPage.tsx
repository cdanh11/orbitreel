import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  IconBolt,
  IconChart,
  IconCheck,
  IconCopy,
  IconExternal,
  IconGlobe,
  IconRefresh,
  IconShield,
  IconTrash,
} from '../components/Icons'
import { PageShell } from '../components/PageShell'
import { useStealth } from '../components/StealthContext'
import { useToast } from '../components/ToastProvider'
import {
  Badge,
  Button,
  Card,
  Field,
  Select,
  SkeletonCard,
  TextInput,
  Toggle,
  type BadgeTone,
} from '../components/ui'
import {
  createOffer,
  deleteOffer,
  getMcnOverview,
  listEditorialAudits,
  listOffers,
  listPublishQueue,
  listPublishersStatus,
  updateChannelMonetization,
  updateOffer,
  type EditorialAuditItem,
  type McnFleetChannel,
  type McnOverview,
  type MonetizationMode,
  type MonetizationOffer,
  type OfferNetwork,
  type PublishQueueItem,
  type PublisherStatus,
} from '../lib/api'
import { formatDateTime } from '../lib/format'

const MONETIZATION_LABELS: Record<string, { label: string; tone: BadgeTone }> = {
  adsense_ypp: { label: 'YPP AdSense', tone: 'emerald' },
  affiliate_cta: { label: 'Affiliate CTA', tone: 'amber' },
  dropship_cta: { label: 'Dropship CTA', tone: 'violet' },
}

const DECISION_META: Record<string, { label: string; tone: BadgeTone }> = {
  passed: { label: 'Đạt', tone: 'emerald' },
  auto_approved: { label: 'Tự động duyệt', tone: 'emerald' },
  needs_admin_review: { label: 'Chờ Admin duyệt', tone: 'amber' },
  needs_revision: { label: 'Cần sửa', tone: 'amber' },
  rejected: { label: 'Từ chối', tone: 'red' },
}

interface MonetizationDraft {
  mode: MonetizationMode | string
  cta_text: string
  cta_url: string
}

export function AnalyticsPage() {
  const toast = useToast()
  const { maskChannel, maskHandle } = useStealth()

  const [overview, setOverview] = useState<McnOverview | null>(null)
  const [audits, setAudits] = useState<EditorialAuditItem[]>([])
  const [publishQueue, setPublishQueue] = useState<PublishQueueItem[]>([])
  const [offers, setOffers] = useState<MonetizationOffer[]>([])
  const [publishers, setPublishers] = useState<PublisherStatus[]>([])
  const [loading, setLoading] = useState(true)

  const [stageFilter, setStageFilter] = useState('all')
  const [decisionFilter, setDecisionFilter] = useState('all')

  const [drafts, setDrafts] = useState<Record<number, MonetizationDraft>>({})
  const [savingChannelId, setSavingChannelId] = useState<number | null>(null)

  // Offer creation form
  const [offerName, setOfferName] = useState('')
  const [offerNetwork, setOfferNetwork] = useState<OfferNetwork>('amazon')
  const [offerChannelId, setOfferChannelId] = useState<string>('')
  const [offerRegion, setOfferRegion] = useState('US')
  const [offerUrl, setOfferUrl] = useState('')
  const [offerCta, setOfferCta] = useState('')
  const [offerSlug, setOfferSlug] = useState('')
  const [creatingOffer, setCreatingOffer] = useState(false)

  const loadData = useCallback(async () => {
    try {
      const [ov, au, pq, ofRes, pubRes] = await Promise.all([
        getMcnOverview(),
        listEditorialAudits({ limit: 60 }),
        listPublishQueue(),
        listOffers().catch(() => [] as MonetizationOffer[]),
        listPublishersStatus().catch(() => [] as PublisherStatus[]),
      ])
      setOverview(ov)
      setAudits(au)
      setPublishQueue(pq)
      setOffers(ofRes)
      setPublishers(pubRes)

      setDrafts((prev) => {
        const next = { ...prev }
        for (const ch of ov.fleet ?? []) {
          const cid = ch.id ?? ch.channel_id ?? 0
          if (!cid) continue
          if (!next[cid]) {
            const cfg = (ch.monetization_config ?? {}) as Record<string, unknown>
            next[cid] = {
              mode: ch.monetization_mode || 'adsense_ypp',
              cta_text: typeof cfg.cta_text === 'string' ? cfg.cta_text : '',
              cta_url: typeof cfg.cta_url === 'string' ? cfg.cta_url : '',
            }
          }
        }
        return next
      })
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setLoading(false)
    }
  }, [toast])

  useEffect(() => {
    void loadData()
  }, [loadData])

  const marketSummary = useMemo(() => {
    const fleet = overview?.fleet ?? []
    const regions: Array<{ region: string; label: string; baselineRpm: string }> = [
      { region: 'US', label: 'Hoa Kỳ (US)', baselineRpm: '$4.50 – $12.00' },
      { region: 'JP', label: 'Nhật Bản (JP)', baselineRpm: '$3.20 – $8.50' },
      { region: 'VN', label: 'Việt Nam (VN)', baselineRpm: '$0.40 – $1.20' },
    ]
    return regions.map((r) => {
      const items = fleet.filter((c) => (c.market_region || 'VN').toUpperCase() === r.region)
      const totalViews = items.reduce((acc, c) => acc + (c.total_views || 0), 0)
      const totalSubs = items.reduce((acc, c) => acc + (c.subscribers || 0), 0)
      const watchHours = items.reduce((acc, c) => acc + (c.watch_hours_365d || 0), 0)
      const avgRpm =
        items.length > 0
          ? items.reduce((acc, c) => acc + (c.estimated_rpm_usd || 0), 0) / items.length
          : 0
      const estRevenue = (totalViews / 1000) * avgRpm
      return {
        ...r,
        channelCount: items.length,
        totalViews,
        totalSubs,
        watchHours,
        avgRpm,
        estRevenue,
      }
    })
  }, [overview])

  const filteredAudits = useMemo(() => {
    return audits.filter((a) => {
      if (stageFilter !== 'all' && a.stage !== stageFilter) return false
      if (decisionFilter !== 'all' && a.decision !== decisionFilter) return false
      return true
    })
  }, [audits, stageFilter, decisionFilter])

  const handleSaveMonetization = async (ch: McnFleetChannel) => {
    const cid = ch.id ?? ch.channel_id ?? 0
    if (!cid) return
    const draft = drafts[cid]
    if (!draft) return
    setSavingChannelId(cid)
    try {
      await updateChannelMonetization(cid, {
        monetization_mode: draft.mode,
        monetization_config: {
          cta_text: draft.cta_text.trim(),
          cta_url: draft.cta_url.trim(),
        },
      })
      toast.success(`Đã cập nhật chế độ kiếm tiền cho ${maskChannel(ch.name, ch.fleet_code)}`)
      await loadData()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setSavingChannelId(null)
    }
  }

  const handleCreateOffer = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!offerName.trim() || !offerUrl.trim()) {
      toast.error('Vui lòng nhập tên Offer và Link đích.')
      return
    }
    setCreatingOffer(true)
    try {
      const created = await createOffer({
        name: offerName.trim(),
        network: offerNetwork,
        channel_id: offerChannelId ? Number(offerChannelId) : null,
        market_region: offerRegion,
        destination_url: offerUrl.trim(),
        cta_text: offerCta.trim(),
        slug: offerSlug.trim() || undefined,
        active: true,
      })
      setOffers((prev) => [created, ...prev])
      setOfferName('')
      setOfferUrl('')
      setOfferCta('')
      setOfferSlug('')
      toast.success(`Đã tạo Offer "${created.name}" (/r/${created.slug})`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setCreatingOffer(false)
    }
  }

  const handleToggleOffer = async (offer: MonetizationOffer, active: boolean) => {
    try {
      const updated = await updateOffer(offer.id, { active })
      setOffers((prev) => prev.map((o) => (o.id === offer.id ? updated : o)))
      toast.info(active ? `Đã bật "${offer.name}"` : `Đã tắt "${offer.name}"`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleDeleteOffer = async (offer: MonetizationOffer) => {
    if (!window.confirm(`Xoá Offer "${offer.name}"?`)) return
    try {
      await deleteOffer(offer.id)
      setOffers((prev) => prev.filter((o) => o.id !== offer.id))
      toast.info(`Đã xoá Offer "${offer.name}"`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const handleCopyTrackedLink = async (offer: MonetizationOffer) => {
    const link = offer.tracked_url || `${window.location.origin}/r/${offer.slug}`
    try {
      await navigator.clipboard.writeText(link)
      toast.success(`Đã copy link theo dõi /r/${offer.slug}`)
    } catch {
      toast.error('Không thể copy link')
    }
  }

  const disclosureLabel = (offer: MonetizationOffer) => {
    if (offer.disclosure_text) return offer.disclosure_text
    const reg = (offer.market_region || 'ALL').toUpperCase()
    if (reg === 'US') return 'FTC US: Affiliate disclosure'
    if (reg === 'JP') return 'PR表記 JP: プロモーションを含む'
    if (reg === 'VN') return 'Affiliate VN: Liên kết tiếp thị'
    return 'Disclosure tự động theo khu vực'
  }

  return (
    <PageShell
      title="Phân tích & RPM"
      badge={<Badge tone="emerald">Multi-Market Analytics</Badge>}
      subtitle="So sánh RPM giữa US/JP/VN, quản trị nâng cấp kiếm tiền (YPP / Affiliate / Dropship) và nhật ký kiểm duyệt 3 lớp"
      actions={
        <Button variant="quiet" size="sm" onClick={() => void loadData()}>
          <IconRefresh size={14} />
          <span>Làm mới</span>
        </Button>
      }
    >
      {/* 1. Market RPM Comparison */}
      <section className="mb-7">
        <div className="mb-3 flex items-center gap-2">
          <IconGlobe size={16} className="text-accent" />
          <h2 className="text-base font-medium text-ink">So sánh RPM Đa Thị Trường</h2>
        </div>

        {loading ? (
          <div className="grid gap-4 md:grid-cols-3">
            <SkeletonCard />
            <SkeletonCard />
            <SkeletonCard />
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-3">
            {marketSummary.map((m) => (
              <Card key={m.region} className="p-4">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Badge tone={m.region === 'US' ? 'emerald' : m.region === 'JP' ? 'violet' : 'amber'}>
                      {m.region}
                    </Badge>
                    <span className="text-sm font-medium text-ink">{m.label}</span>
                  </div>
                  <span className="text-xs text-ink-mute">{m.channelCount} kênh</span>
                </div>

                <div className="mt-4 grid grid-cols-2 gap-3 text-xs">
                  <div>
                    <div className="text-ink-mute">RPM ước tính</div>
                    <div className="mt-0.5 font-mono text-lg font-medium text-accent tabular-nums">
                      ${m.avgRpm.toFixed(2)}
                    </div>
                    <div className="text-[11px] text-ink-mute">Chuẩn {m.baselineRpm}</div>
                  </div>
                  <div>
                    <div className="text-ink-mute">Tổng View</div>
                    <div className="mt-0.5 font-mono text-lg font-medium text-ink tabular-nums">
                      {m.totalViews.toLocaleString('en-US')}
                    </div>
                    <div className="text-[11px] text-ink-mute">
                      {m.totalSubs.toLocaleString('en-US')} subs
                    </div>
                  </div>
                </div>

                <div className="mt-3 flex items-center justify-between border-t border-edge/60 pt-2.5 text-xs text-ink-dim">
                  <span>Giờ xem 365d: {m.watchHours.toFixed(1)}h</span>
                  <span className="font-mono text-pos">
                    ~${m.estRevenue.toFixed(2)} ước tính
                  </span>
                </div>
              </Card>
            ))}
          </div>
        )}
      </section>

      {/* 1.5 Trạng thái 5 Nền tảng Xuất bản */}
      <section className="mb-7">
        <Card className="p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <IconBolt size={15} className="text-accent" />
              <h2 className="text-sm font-medium text-ink">Trạng thái 5 Nền tảng Xuất bản</h2>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {(publishers.length > 0
                ? publishers
                : [
                    { platform: 'youtube', configured: Boolean(overview?.oauth_configured) },
                    { platform: 'tiktok', configured: false },
                    { platform: 'facebook', configured: false },
                    { platform: 'instagram', configured: false },
                    { platform: 'x', configured: false },
                  ]
              ).map((pub) => {
                const ready = Boolean(pub.configured || pub.authenticated || pub.connected)
                const label =
                  pub.platform === 'youtube'
                    ? 'YouTube'
                    : pub.platform === 'tiktok'
                      ? 'TikTok'
                      : pub.platform === 'facebook'
                        ? 'Facebook'
                        : pub.platform === 'instagram'
                          ? 'Instagram'
                          : 'X'
                return (
                  <Badge key={pub.platform} tone={ready ? 'emerald' : 'neutral'}>
                    {label}: {ready ? 'Sẵn sàng API' : 'Chưa token / Copy'}
                  </Badge>
                )
              })}
            </div>
          </div>
        </Card>
      </section>

      {/* 2. Monetization Upgrade Manager */}
      <section className="mb-7">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <IconChart size={16} className="text-pos" />
            <h2 className="text-base font-medium text-ink">
              Nâng cấp Kiếm tiền theo Kênh (YPP / Affiliate / Dropship)
            </h2>
          </div>
          <span className="text-xs text-ink-mute">
            Giai đoạn đầu chạy sạch YPP AdSense, khi đủ traffic bật Affiliate / Dropship CTA
          </span>
        </div>

        {(overview?.fleet ?? []).length === 0 ? (
          <Card className="py-8 text-center text-sm text-ink-mute">
            Chưa có kênh trong đội hình. Hãy khởi tạo 4 kênh mẫu ở Tổng quan Fleet.
          </Card>
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            {(overview?.fleet ?? []).map((ch, idx) => {
              const cid = ch.id ?? ch.channel_id ?? 0
              const draft = drafts[cid] ?? {
                mode: ch.monetization_mode || 'adsense_ypp',
                cta_text: '',
                cta_url: '',
              }
              const badge = MONETIZATION_LABELS[ch.monetization_mode] ?? {
                label: ch.monetization_mode,
                tone: 'neutral' as BadgeTone,
              }

              return (
                <Card key={cid || idx} className="p-4">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <Badge tone="neutral">{ch.market_region || 'VN'}</Badge>
                        {ch.fleet_code ? (
                          <Badge tone="amber">{ch.fleet_code}</Badge>
                        ) : null}
                        <span className="truncate text-sm font-medium text-ink">
                          {maskChannel(ch.name, ch.fleet_code, idx)}
                        </span>
                      </div>
                      <div className="mt-0.5 text-xs text-ink-mute">
                        {maskHandle(ch.youtube_handle, ch.market_region, idx)} · {ch.niche || 'Đa chủ đề'}
                      </div>
                    </div>
                    <Badge tone={badge.tone}>{badge.label}</Badge>
                  </div>

                  <div className="space-y-3">
                    <Field label="Chế độ kiếm tiền">
                      <Select
                        value={draft.mode}
                        className="whitespace-nowrap"
                        onChange={(e) =>
                          setDrafts((prev) => ({
                            ...prev,
                            [cid]: { ...draft, mode: e.target.value },
                          }))
                        }
                      >
                        <option value="adsense_ypp">YPP AdSense (Thuần sạch)</option>
                        <option value="affiliate_cta">Affiliate CTA</option>
                        <option value="dropship_cta">Dropship / Store CTA</option>
                      </Select>
                    </Field>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <Field label="Nội dung CTA">
                        <TextInput
                          value={draft.cta_text}
                          onChange={(e) =>
                            setDrafts((prev) => ({
                              ...prev,
                              [cid]: { ...draft, cta_text: e.target.value },
                            }))
                          }
                          placeholder="VD: Link sản phẩm ở mô tả"
                        />
                      </Field>
                      <Field label="Link đích (tuỳ chọn)">
                        <TextInput
                          value={draft.cta_url}
                          onChange={(e) =>
                            setDrafts((prev) => ({
                              ...prev,
                              [cid]: { ...draft, cta_url: e.target.value },
                            }))
                          }
                          placeholder="https://..."
                        />
                      </Field>
                    </div>
                  </div>

                  <div className="mt-3 flex justify-end">
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={savingChannelId === cid}
                      onClick={() => void handleSaveMonetization(ch)}
                    >
                      <IconCheck size={13} />
                      <span>{savingChannelId === cid ? 'Đang lưu…' : 'Lưu cấu hình'}</span>
                    </Button>
                  </div>
                </Card>
              )
            })}
          </div>
        )}
      </section>

      {/* 2.5 Kho Offer Affiliate & Dropship */}
      <section className="mb-7 grid gap-6 lg:grid-cols-12">
        <Card className="lg:col-span-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-base font-medium text-ink">Kho Offer Affiliate &amp; Dropship</h2>
            <Badge tone="amber">{offers.length} offer</Badge>
          </div>
          <form onSubmit={(e) => void handleCreateOffer(e)} className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Tên Offer *">
                <TextInput
                  value={offerName}
                  onChange={(e) => setOfferName(e.target.value)}
                  placeholder="VD: Anker MagGo Power Bank"
                />
              </Field>
              <Field label="Mạng lưới">
                <Select
                  value={offerNetwork}
                  onChange={(e) => setOfferNetwork(e.target.value as OfferNetwork)}
                  className="whitespace-nowrap"
                >
                  <option value="amazon">Amazon Associates</option>
                  <option value="shopee">Shopee Affiliate</option>
                  <option value="tiktok_shop">TikTok Shop</option>
                  <option value="dropship">Dropship Store</option>
                  <option value="saas">SaaS / AI Tool</option>
                  <option value="custom">Custom Link</option>
                </Select>
              </Field>
            </div>

            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Thị trường">
                <Select
                  value={offerRegion}
                  onChange={(e) => setOfferRegion(e.target.value)}
                >
                  <option value="US">US (FTC)</option>
                  <option value="JP">JP (PR表記)</option>
                  <option value="VN">VN (Affiliate)</option>
                  <option value="ALL">Tất cả</option>
                </Select>
              </Field>
              <Field label="Gắn kênh (tuỳ chọn)">
                <Select
                  value={offerChannelId}
                  onChange={(e) => setOfferChannelId(e.target.value)}
                >
                  <option value="">Toàn thị trường</option>
                  {(overview?.fleet ?? []).map((ch, idx) => {
                    const cid = ch.id ?? ch.channel_id ?? 0
                    return (
                      <option key={cid} value={String(cid)}>
                        {maskChannel(ch.name, ch.fleet_code, idx)}
                      </option>
                    )
                  })}
                </Select>
              </Field>
              <Field label="Slug rút gọn">
                <TextInput
                  value={offerSlug}
                  onChange={(e) => setOfferSlug(e.target.value)}
                  placeholder="tự động"
                  className="font-mono"
                />
              </Field>
            </div>

            <Field label="Link đích (Destination URL) *">
              <TextInput
                value={offerUrl}
                onChange={(e) => setOfferUrl(e.target.value)}
                placeholder="https://amzn.to/... hoặc https://shope.ee/..."
              />
            </Field>

            <Field label="Lời kêu gọi (CTA)">
              <TextInput
                value={offerCta}
                onChange={(e) => setOfferCta(e.target.value)}
                placeholder="VD: Xem giá ưu đãi tại đây"
              />
            </Field>

            <div className="flex justify-end pt-1">
              <Button type="submit" variant="primary" size="sm" disabled={creatingOffer}>
                {creatingOffer ? 'Đang tạo…' : '+ Thêm Offer theo dõi'}
              </Button>
            </div>
          </form>
        </Card>

        <Card className="lg:col-span-7">
          <div className="mb-4 flex items-center justify-between">
            <h3 className="text-sm font-medium text-ink">
              Danh sách Link theo dõi <span className="font-mono text-accent">/r/&lt;slug&gt;</span>
            </h3>
            <span className="text-xs text-ink-mute">
              Tự động chèn vào mô tả &amp; ghim bình luận khi kênh bật Affiliate/Dropship
            </span>
          </div>

          {offers.length === 0 ? (
            <p className="py-12 text-center text-sm text-ink-mute">
              Chưa có Offer nào. Tạo link bên trái để đếm click thật qua /r/&lt;slug&gt; và chèn disclosure hợp pháp.
            </p>
          ) : (
            <div className="max-h-[380px] space-y-2.5 overflow-y-auto pr-1">
              {offers.map((offer) => (
                <div
                  key={offer.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-edge bg-deep p-3.5"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-medium text-ink">{offer.name}</span>
                      <Badge tone="amber">{offer.network}</Badge>
                      <Badge tone="neutral">{offer.market_region}</Badge>
                      <Badge tone="emerald">{offer.click_count} clicks</Badge>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <code className="rounded bg-panel px-1.5 py-0.5 font-mono text-accent">
                        /r/{offer.slug}
                      </code>
                      <span className="truncate text-ink-mute">{offer.destination_url}</span>
                    </div>
                    <div className="text-[11px] text-ink-dim">
                      {disclosureLabel(offer)}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <Toggle
                      checked={offer.active}
                      onChange={(checked) => void handleToggleOffer(offer, checked)}
                      label={offer.active ? 'Bật' : 'Tắt'}
                    />
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => void handleCopyTrackedLink(offer)}
                      title="Copy link /r/slug"
                    >
                      <IconCopy size={13} />
                      <span>Copy</span>
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => void handleDeleteOffer(offer)}
                      title="Xoá Offer"
                    >
                      <IconTrash size={13} />
                    </Button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </section>

      {/* 3. Editorial & Safety Audit Log + Scheduled Publish Queue */}
      <div className="grid gap-6 lg:grid-cols-12">
        <section className="overflow-hidden rounded-xl border border-edge bg-panel lg:col-span-8">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-edge px-5 py-3.5">
            <div className="flex items-center gap-2">
              <IconShield size={16} className="text-accent" />
              <h2 className="text-sm font-medium text-ink">
                Nhật ký Kiểm duyệt 3 Lớp &amp; An toàn Chính sách
              </h2>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <div className="w-36">
                <Select
                  value={stageFilter}
                  onChange={(e) => setStageFilter(e.target.value)}
                  aria-label="Lọc theo tầng"
                >
                  <option value="all">Tất cả tầng</option>
                  <option value="topic">Lớp 1 · Topic</option>
                  <option value="script">Lớp 2 · Script</option>
                  <option value="final_gate">Lớp 3 · Auto Gate</option>
                </Select>
              </div>
              <div className="w-40">
                <Select
                  value={decisionFilter}
                  onChange={(e) => setDecisionFilter(e.target.value)}
                  aria-label="Lọc theo quyết định"
                >
                  <option value="all">Tất cả kết quả</option>
                  <option value="auto_approved">Tự động duyệt</option>
                  <option value="passed">Đạt</option>
                  <option value="needs_admin_review">Chờ Admin duyệt</option>
                  <option value="rejected">Từ chối</option>
                </Select>
              </div>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-edge text-left text-ink-mute">
                  <th className="px-4 py-2.5 font-medium">Tầng</th>
                  <th className="px-4 py-2.5 font-medium">Chủ đề / Dự án</th>
                  <th className="px-4 py-2.5 font-medium">Điểm (T/R/S)</th>
                  <th className="px-4 py-2.5 font-medium">Quyết định</th>
                  <th className="px-4 py-2.5 font-medium">Lý do &amp; Cờ</th>
                </tr>
              </thead>
              <tbody>
                {filteredAudits.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-4 py-8 text-center text-ink-mute">
                      Chưa có bản ghi kiểm duyệt nào.
                    </td>
                  </tr>
                ) : (
                  filteredAudits.map((a) => {
                    const dec = DECISION_META[a.decision] ?? {
                      label: a.decision,
                      tone: 'neutral' as BadgeTone,
                    }
                    return (
                      <tr
                        key={a.id}
                        className="border-b border-edge/60 align-top last:border-b-0 hover:bg-raised/40"
                      >
                        <td className="px-4 py-2.5 font-mono text-ink-dim">{a.stage}</td>
                        <td className="px-4 py-2.5">
                          {a.project_id ? (
                            <Link
                              to={`/studio?id=${a.project_id}`}
                              className="font-medium text-accent hover:underline"
                            >
                              {a.project_title || `Dự án #${a.project_id}`}
                            </Link>
                          ) : (
                            <span className="text-ink">
                              {a.trend_title || `Trend #${a.trend_topic_id ?? a.id}`}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-2.5 font-mono tabular-nums text-ink-dim">
                          {a.topic_score}/{a.rpm_score}/{a.safety_score}
                        </td>
                        <td className="px-4 py-2.5">
                          <Badge tone={dec.tone}>{dec.label}</Badge>
                        </td>
                        <td className="px-4 py-2.5 text-ink-dim">
                          <div>{a.reasoning || '—'}</div>
                          {a.policy_flags.length > 0 ? (
                            <div className="mt-1 flex flex-wrap gap-1">
                              {a.policy_flags.map((f) => (
                                <Badge key={f} tone="red">
                                  {f}
                                </Badge>
                              ))}
                            </div>
                          ) : null}
                        </td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </table>
          </div>
        </section>

        {/* Scheduled Publish Queue */}
        <section className="rounded-xl border border-edge bg-panel p-4 lg:col-span-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-medium text-ink">
              Hàng đợi Đăng YouTube ({publishQueue.length})
            </h2>
          </div>
          {publishQueue.length === 0 ? (
            <p className="py-8 text-center text-xs text-ink-mute">
              Chưa có video nào được lên lịch đăng tự động.
            </p>
          ) : (
            <div className="max-h-[420px] space-y-2 overflow-y-auto pr-1">
              {publishQueue.map((item) => (
                <div
                  key={item.id}
                  className="rounded-lg border border-edge bg-deep p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <Badge
                      tone={
                        item.status === 'published'
                          ? 'emerald'
                          : item.status === 'failed'
                            ? 'red'
                            : 'amber'
                      }
                    >
                      {item.status}
                    </Badge>
                    <span className="font-mono text-ink-mute">{item.visibility}</span>
                  </div>
                  <div className="mt-1.5 font-medium text-ink line-clamp-1">
                    {item.title || `Output #${item.output_id}`}
                  </div>
                  <div className="mt-1 text-[11px] text-ink-mute">
                    {item.scheduled_publish_at
                      ? `Lịch đăng: ${formatDateTime(item.scheduled_publish_at)}`
                      : item.published_at
                        ? `Đã đăng: ${formatDateTime(item.published_at)}`
                        : 'Chờ xử lý'}
                  </div>
                  {item.remote_url ? (
                    <a
                      href={item.remote_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-1 inline-flex items-center gap-1 text-accent hover:underline"
                    >
                      <span>Xem trên YouTube</span>
                      <IconExternal size={11} />
                    </a>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </PageShell>
  )
}
