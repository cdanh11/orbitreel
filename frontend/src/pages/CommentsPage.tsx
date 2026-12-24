import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  IconCheck,
  IconMessage,
  IconRefresh,
  IconSparkles,
  IconX,
} from '../components/Icons'
import { PageShell } from '../components/PageShell'
import { useStealth } from '../components/StealthContext'
import { useToast } from '../components/ToastProvider'
import { Badge, Button, Card, Select, SkeletonCard, type BadgeTone } from '../components/ui'
import {
  ignoreComment,
  listChannelComments,
  listChannels,
  replyToComment,
  suggestCommentReply,
  syncChannelComments,
  type Channel,
  type ChannelCommentItem,
} from '../lib/api'
import { formatDateTime } from '../lib/format'

type StatusFilter = 'new' | 'replied' | 'ignored' | 'all'

const STATUS_META: Record<string, { label: string; tone: BadgeTone }> = {
  new: { label: 'Chờ trả lời', tone: 'amber' },
  replied: { label: 'Đã trả lời', tone: 'emerald' },
  ignored: { label: 'Đã bỏ qua', tone: 'neutral' },
}

export function CommentsPage() {
  const toast = useToast()
  const { maskChannel } = useStealth()

  const [channels, setChannels] = useState<Channel[]>([])
  const [comments, setComments] = useState<ChannelCommentItem[]>([])
  const [loading, setLoading] = useState(true)
  const [syncing, setSyncing] = useState(false)
  const [channelFilter, setChannelFilter] = useState<number>(0)
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('new')

  const [draftReplies, setDraftReplies] = useState<Record<number, string>>({})
  const [busyId, setBusyId] = useState<number | null>(null)

  const loadData = useCallback(async () => {
    try {
      const [ch, cm] = await Promise.all([listChannels(), listChannelComments()])
      setChannels(ch)
      setComments(cm)
      setDraftReplies((prev) => {
        const next = { ...prev }
        for (const item of cm) {
          if (next[item.id] === undefined) {
            next[item.id] = item.ai_suggested_reply || ''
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

  const handleSync = async () => {
    setSyncing(true)
    try {
      const res = await syncChannelComments(channelFilter || undefined)
      toast.success(
        res.detail || `Đã đồng bộ ${res.synced ?? 0} bình luận mới từ YouTube`,
      )
      await loadData()
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setSyncing(false)
    }
  }

  const handleSuggest = async (comment: ChannelCommentItem) => {
    setBusyId(comment.id)
    try {
      const updated = await suggestCommentReply(comment.id)
      setComments((prev) => prev.map((c) => (c.id === comment.id ? updated : c)))
      setDraftReplies((prev) => ({
        ...prev,
        [comment.id]: updated.ai_suggested_reply || '',
      }))
      toast.success('AI đã soạn câu trả lời bản địa hoá')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBusyId(null)
    }
  }

  const handleReply = async (comment: ChannelCommentItem) => {
    const text = (draftReplies[comment.id] ?? comment.ai_suggested_reply ?? '').trim()
    if (!text) {
      toast.error('Vui lòng nhập nội dung trả lời hoặc bấm AI Soạn lại.')
      return
    }
    setBusyId(comment.id)
    try {
      const updated = await replyToComment(comment.id, text)
      setComments((prev) => prev.map((c) => (c.id === comment.id ? updated : c)))
      toast.success(`Đã gửi trả lời cho ${comment.author_name || 'khán giả'}`)
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBusyId(null)
    }
  }

  const handleIgnore = async (comment: ChannelCommentItem) => {
    setBusyId(comment.id)
    try {
      const updated = await ignoreComment(comment.id)
      setComments((prev) => prev.map((c) => (c.id === comment.id ? updated : c)))
      toast.info('Đã đánh dấu bỏ qua bình luận')
    } catch (exc) {
      toast.error(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBusyId(null)
    }
  }

  const filtered = useMemo(() => {
    return comments.filter((c) => {
      if (channelFilter && c.channel_id !== channelFilter) return false
      if (statusFilter !== 'all' && c.reply_status !== statusFilter) return false
      return true
    })
  }, [comments, channelFilter, statusFilter])

  const counts = useMemo(() => {
    let n = 0
    let r = 0
    let ig = 0
    for (const c of comments) {
      if (channelFilter && c.channel_id !== channelFilter) continue
      if (c.reply_status === 'new') n += 1
      else if (c.reply_status === 'replied') r += 1
      else if (c.reply_status === 'ignored') ig += 1
    }
    return { new: n, replied: r, ignored: ig, all: n + r + ig }
  }, [comments, channelFilter])

  const channelLookup = useMemo(() => {
    const map = new Map<number, { channel: Channel; index: number }>()
    channels.forEach((c, idx) => map.set(c.id, { channel: c, index: idx }))
    return map
  }, [channels])

  return (
    <PageShell
      title="Bình luận AI"
      badge={<Badge tone="violet">{counts.new} chờ trả lời</Badge>}
      subtitle="Quản lý bình luận khán giả trên các kênh YouTube US/JP/VN và trả lời tự động bằng ngôn ngữ bản địa"
      actions={
        <div className="flex items-center gap-2">
          <Button
            variant="primary"
            size="sm"
            disabled={syncing}
            onClick={() => void handleSync()}
          >
            <IconRefresh size={14} />
            <span>{syncing ? 'Đang đồng bộ…' : 'Đồng bộ Bình luận YouTube'}</span>
          </Button>
          <Button variant="quiet" size="sm" onClick={() => void loadData()}>
            <span>Làm mới</span>
          </Button>
        </div>
      }
    >
      {/* Filters */}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              { key: 'new', label: 'Chờ trả lời', count: counts.new },
              { key: 'replied', label: 'Đã trả lời', count: counts.replied },
              { key: 'ignored', label: 'Đã bỏ qua', count: counts.ignored },
              { key: 'all', label: 'Tất cả', count: counts.all },
            ] as const
          ).map((t) => (
            <button
              key={t.key}
              type="button"
              onClick={() => setStatusFilter(t.key)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs transition-colors ${
                statusFilter === t.key
                  ? 'bg-accent font-medium text-deep'
                  : 'border border-edge bg-panel text-ink-dim hover:text-ink'
              }`}
            >
              <span>{t.label}</span>
              <span className="font-mono text-[11px] opacity-80">{t.count}</span>
            </button>
          ))}
        </div>

        <div className="w-60">
          <Select
            value={String(channelFilter)}
            onChange={(e) => setChannelFilter(Number(e.target.value))}
            aria-label="Lọc theo kênh"
          >
            <option value="0">Tất cả kênh</option>
            {channels.map((c, idx) => (
              <option key={c.id} value={String(c.id)}>
                {maskChannel(c.name, c.fleet_code, idx)}{' '}
                {c.market_region ? `(${c.market_region})` : ''}
              </option>
            ))}
          </Select>
        </div>
      </div>

      {/* Comment list */}
      {loading ? (
        <div className="space-y-3">
          <SkeletonCard />
          <SkeletonCard />
        </div>
      ) : filtered.length === 0 ? (
        <Card className="py-14 text-center">
          <IconMessage size={24} className="mx-auto mb-2 text-ink-mute" />
          <p className="text-sm text-ink-dim">Chưa có bình luận nào trong bộ lọc này.</p>
          <p className="mt-1 text-xs text-ink-mute">
            Kết nối YouTube OAuth trong Cài đặt hoặc bấm “Đồng bộ Bình luận YouTube”.
          </p>
        </Card>
      ) : (
        <div className="space-y-3">
          {filtered.map((c) => {
            const entry = channelLookup.get(c.channel_id)
            const displayChannel = entry
              ? maskChannel(entry.channel.name, entry.channel.fleet_code, entry.index)
              : c.channel_name || `Kênh #${c.channel_id}`
            const region = c.market_region || entry?.channel.market_region || 'VN'
            const statusMeta = STATUS_META[c.reply_status] ?? {
              label: c.reply_status,
              tone: 'neutral' as BadgeTone,
            }
            const isBusy = busyId === c.id

            return (
              <Card key={c.id} className="p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone="neutral">{region}</Badge>
                      <span className="text-xs font-medium text-accent">{displayChannel}</span>
                      {c.video_title ? (
                        <span className="truncate text-xs text-ink-mute">
                          · {c.video_title}
                        </span>
                      ) : null}
                    </div>
                    <div className="flex items-center gap-2 text-xs text-ink-mute">
                      <span className="font-medium text-ink">{c.author_name || 'Viewer'}</span>
                      {c.published_at ? (
                        <span>· {formatDateTime(c.published_at)}</span>
                      ) : null}
                    </div>
                  </div>
                  <Badge tone={statusMeta.tone}>{statusMeta.label}</Badge>
                </div>

                <p className="mt-3 rounded-lg border border-edge/70 bg-deep px-3.5 py-2.5 text-sm text-ink">
                  {c.text}
                </p>

                <div className="mt-3 space-y-2">
                  <label className="block text-[11px] uppercase tracking-wide text-ink-mute">
                    Gợi ý trả lời AI ({region === 'JP' ? 'JA' : region === 'US' ? 'EN' : 'VI'})
                  </label>
                  <textarea
                    rows={2}
                    value={draftReplies[c.id] ?? c.ai_suggested_reply ?? ''}
                    onChange={(e) =>
                      setDraftReplies((prev) => ({ ...prev, [c.id]: e.target.value }))
                    }
                    placeholder="Bấm 'AI Soạn lại' hoặc nhập câu trả lời..."
                    className="w-full rounded-lg border border-edge bg-raised px-3 py-2 text-sm text-ink outline-none focus:border-accent"
                  />
                </div>

                <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
                  <Button
                    variant="ai"
                    size="sm"
                    disabled={isBusy}
                    onClick={() => void handleSuggest(c)}
                  >
                    <IconSparkles size={13} />
                    <span>{isBusy ? 'Đang xử lý…' : 'AI Soạn lại'}</span>
                  </Button>
                  <Button
                    variant="success"
                    size="sm"
                    disabled={isBusy || c.reply_status === 'replied'}
                    onClick={() => void handleReply(c)}
                  >
                    <IconCheck size={13} />
                    <span>{c.reply_status === 'replied' ? 'Đã gửi' : 'Gửi trả lời'}</span>
                  </Button>
                  {c.reply_status === 'new' ? (
                    <Button
                      variant="quiet"
                      size="sm"
                      disabled={isBusy}
                      onClick={() => void handleIgnore(c)}
                    >
                      <IconX size={13} />
                      <span>Bỏ qua</span>
                    </Button>
                  ) : null}
                </div>
              </Card>
            )
          })}
        </div>
      )}
    </PageShell>
  )
}
