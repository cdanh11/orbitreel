import { useCallback, useEffect, useState } from 'react'
import { PageShell } from '../components/PageShell'
import { Button, Field, Select, SkeletonCard, TextInput, Toggle } from '../components/ui'
import {
  createCaption,
  deleteCaption,
  listCaptions,
  listChannels,
  updateCaption,
  type Caption,
  type Channel,
} from '../lib/api'

interface Draft {
  hook: string
  text: string
  hashtags: string
  active: boolean
}

const EMPTY_DRAFT: Draft = { hook: '', text: '', hashtags: '', active: true }

export function CaptionsPage() {
  const [channels, setChannels] = useState<Channel[]>([])
  const [channelId, setChannelId] = useState<number | null>(null)
  const [captions, setCaptions] = useState<Caption[]>([])
  const [draft, setDraft] = useState<Draft | null>(null)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)

  const reloadCaptions = useCallback(async (id: number) => {
    setLoading(true)
    try {
      setCaptions(await listCaptions(id))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let alive = true
    listChannels()
      .then((rows) => {
        if (!alive) return
        setChannels(rows)
        if (rows.length > 0) {
          setChannelId(rows[0].id)
          void reloadCaptions(rows[0].id)
        }
      })
      .catch(() => {})
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [reloadCaptions])

  const switchChannel = (id: number) => {
    setChannelId(id)
    setDraft(null)
    setEditingId(null)
    void reloadCaptions(id)
  }

  const openNew = () => {
    setEditingId(null)
    setDraft({ ...EMPTY_DRAFT })
  }

  const openEdit = (caption: Caption) => {
    setEditingId(caption.id)
    setDraft({
      hook: caption.hook,
      text: caption.text,
      hashtags: caption.hashtags.join(' '),
      active: caption.active,
    })
  }

  const save = async () => {
    if (!draft || !draft.text.trim() || channelId === null) return
    const payload = {
      hook: draft.hook,
      text: draft.text,
      hashtags: draft.hashtags.split(/\s+/).filter(Boolean),
      active: draft.active,
    }
    if (editingId === null) await createCaption(channelId, payload)
    else await updateCaption(editingId, payload)
    setDraft(null)
    await reloadCaptions(channelId)
  }

  const remove = async (caption: Caption) => {
    if (channelId === null) return
    if (!window.confirm('Xoá caption này?')) return
    await deleteCaption(caption.id)
    await reloadCaptions(channelId)
  }

  return (
    <PageShell
      title="Kho caption"
      subtitle="Caption và hashtag cho từng kênh, tool tự tránh dùng lại gần đây"
      actions={
        <Button variant="primary" onClick={openNew} disabled={channelId === null}>
          Thêm caption
        </Button>
      }
    >
      <div className="mb-6 w-64">
        <Field label="Kênh">
          <Select value={channelId ?? ''} onChange={(e) => switchChannel(Number(e.target.value))}>
            {channels.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
      </div>

      {draft ? (
        <div className="mb-6 rounded-xl border border-edge bg-panel p-5">
          <div className="grid grid-cols-1 gap-4">
            <Field label="Hook (dòng chữ lớn đầu video, để trống nếu không dùng)">
              <TextInput value={draft.hook} onChange={(e) => setDraft({ ...draft, hook: e.target.value })} />
            </Field>
            <Field label="Caption chính">
              <TextInput value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} />
            </Field>
            <Field label="Hashtag (cách nhau bằng khoảng trắng)">
              <TextInput value={draft.hashtags} onChange={(e) => setDraft({ ...draft, hashtags: e.target.value })} />
            </Field>
            <Toggle checked={draft.active} onChange={(v) => setDraft({ ...draft, active: v })} label="Đang bật" />
          </div>
          <div className="mt-4 flex justify-end gap-2">
            <Button onClick={() => setDraft(null)}>Huỷ</Button>
            <Button variant="primary" onClick={() => void save()}>
              Lưu
            </Button>
          </div>
        </div>
      ) : null}

      {loading ? (
        <div className="space-y-2">
          {Array.from({ length: 3 }).map((_, i) => (
            <SkeletonCard key={i} />
          ))}
        </div>
      ) : (
      <ul className="space-y-2">
        {captions.map((caption) => (
          <li
            key={caption.id}
            className={`rounded-xl border border-edge bg-panel px-5 py-4 ${caption.active ? '' : 'opacity-50'}`}
          >
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0">
                {caption.hook ? <div className="font-medium">{caption.hook}</div> : null}
                <p className="mt-1 text-sm text-ink-dim">{caption.text}</p>
                <p className="mt-2 text-xs text-ink-mute">{caption.hashtags.join(' ')}</p>
              </div>
              <div className="flex shrink-0 items-center gap-3">
                <span className="font-mono text-xs tabular-nums text-ink-mute">đã dùng {caption.used_count} lần</span>
                <Button variant="quiet" onClick={() => openEdit(caption)}>
                  Sửa
                </Button>
                <Button variant="quiet" onClick={() => void remove(caption)}>
                  Xoá
                </Button>
              </div>
            </div>
          </li>
        ))}
      </ul>
      )}
    </PageShell>
  )
}
