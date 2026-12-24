import { useCallback, useEffect, useState } from 'react'
import { PageShell } from '../components/PageShell'
import { Button, Field, Select, SkeletonCard, TextInput, Toggle } from '../components/ui'
import {
  createChannel,
  deleteChannel,
  listChannels,
  listTemplates,
  updateChannel,
  type Channel,
  type ChannelInput,
  type TemplateOption,
} from '../lib/api'

const EMPTY: ChannelInput = {
  name: '',
  description: '',
  template: 'title_card',
  voice_enabled: false,
  voice: null,
  music_mood: 'calm',
  source_query: '',
  duration_s: 30,
  accent_color: '#3fb950',
  watermark: false,
  active: true,
}

export function ChannelsPage() {
  const [channels, setChannels] = useState<Channel[]>([])
  const [templates, setTemplates] = useState<TemplateOption[]>([])
  const [form, setForm] = useState<ChannelInput | null>(null)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const reload = useCallback(async () => {
    setChannels(await listChannels())
  }, [])

  useEffect(() => {
    let alive = true
    const fail = (exc: unknown) => {
      if (alive) setError(exc instanceof Error ? exc.message : String(exc))
    }
    listChannels()
      .then((rows) => {
        if (alive) setChannels(rows)
      })
      .catch(fail)
      .finally(() => {
        if (alive) setLoading(false)
      })
    listTemplates()
      .then((rows) => {
        if (alive) setTemplates(rows)
      })
      .catch(fail)
    return () => {
      alive = false
    }
  }, [])

  const templateLabel = (id: string) => templates.find((t) => t.id === id)?.label ?? id

  const openNew = () => {
    setEditingId(null)
    setForm({ ...EMPTY })
  }

  const openEdit = (channel: Channel) => {
    setEditingId(channel.id)
    setForm({
      name: channel.name,
      description: channel.description,
      template: channel.template,
      voice_enabled: channel.voice_enabled,
      voice: channel.voice,
      music_mood: channel.music_mood,
      source_query: channel.source_query,
      duration_s: channel.duration_s,
      accent_color: channel.accent_color,
      watermark: channel.watermark,
      active: channel.active,
    })
  }

  const save = async () => {
    if (!form || !form.name.trim()) return
    setError(null)
    try {
      if (editingId === null) await createChannel(form)
      else await updateChannel(editingId, form)
      setForm(null)
      await reload()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    }
  }

  const remove = async (channel: Channel) => {
    if (!window.confirm(`Xoá kênh "${channel.name}" và toàn bộ caption của nó?`)) return
    await deleteChannel(channel.id)
    await reload()
  }

  return (
    <PageShell
      title="Kênh"
      subtitle="Mỗi kênh một phong cách chữ, giọng đọc, mood nhạc và từ khoá nguồn clip"
      actions={
        <Button variant="primary" onClick={openNew}>
          Thêm kênh
        </Button>
      }
    >
      {error ? <p className="mb-4 text-sm text-neg">{error}</p> : null}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        {loading
          ? Array.from({ length: 3 }).map((_, i) => <SkeletonCard key={i} />)
          : channels.map((channel) => (
          <div key={channel.id} className="rounded-xl border border-edge bg-panel p-5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="font-medium">{channel.name}</div>
                <div className="mt-1 text-xs text-ink-mute">{templateLabel(channel.template)}</div>
              </div>
              <span
                className="mt-1 size-3 shrink-0 rounded-full"
                style={{ backgroundColor: channel.accent_color }}
                title={channel.accent_color}
              />
            </div>
            <p className="mt-3 min-h-10 text-sm text-ink-dim">{channel.description}</p>
            <dl className="mt-4 space-y-1 text-xs text-ink-mute">
              <div className="flex justify-between">
                <dt>Caption</dt>
                <dd className="tabular-nums text-ink-dim">{channel.caption_count}</dd>
              </div>
              <div className="flex justify-between">
                <dt>Thời lượng</dt>
                <dd className="tabular-nums text-ink-dim">{channel.duration_s}s</dd>
              </div>
              <div className="flex justify-between">
                <dt>Giọng đọc</dt>
                <dd className="text-ink-dim">{channel.voice_enabled ? 'bật' : 'tắt'}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="shrink-0">Từ khoá</dt>
                <dd className="truncate text-ink-dim">{channel.source_query || '—'}</dd>
              </div>
            </dl>
            <div className="mt-4 flex justify-end gap-1 border-t border-edge/60 pt-3">
              <Button variant="quiet" onClick={() => openEdit(channel)}>
                Sửa
              </Button>
              <Button variant="quiet" onClick={() => void remove(channel)}>
                Xoá
              </Button>
            </div>
          </div>
        ))}
      </div>

      {form ? (
        <div className="fixed inset-0 z-10 flex items-center justify-center bg-black/60 p-4">
          <div className="w-full max-w-lg rounded-2xl border border-edge bg-panel p-6">
            <h2 className="mb-4 text-base font-medium">{editingId === null ? 'Thêm kênh' : 'Sửa kênh'}</h2>
            <div className="grid grid-cols-2 gap-4">
              <div className="col-span-2">
                <Field label="Tên kênh">
                  <TextInput value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                </Field>
              </div>
              <div className="col-span-2">
                <Field label="Mô tả">
                  <TextInput
                    value={form.description ?? ''}
                    onChange={(e) => setForm({ ...form, description: e.target.value })}
                  />
                </Field>
              </div>
              <Field label="Phong cách chữ">
                <Select value={form.template} onChange={(e) => setForm({ ...form, template: e.target.value })}>
                  {templates.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.label}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Mood nhạc">
                <Select
                  value={form.music_mood ?? 'calm'}
                  onChange={(e) => setForm({ ...form, music_mood: e.target.value })}
                >
                  {['calm', 'lofi', 'upbeat', 'cinematic'].map((m) => (
                    <option key={m} value={m}>
                      {m}
                    </option>
                  ))}
                </Select>
              </Field>
              <div className="col-span-2">
                <Field label="Từ khoá tìm clip">
                  <TextInput
                    value={form.source_query ?? ''}
                    onChange={(e) => setForm({ ...form, source_query: e.target.value })}
                  />
                </Field>
              </div>
              <Field label="Thời lượng (giây)">
                <TextInput
                  type="number"
                  min={5}
                  max={180}
                  value={form.duration_s ?? 30}
                  onChange={(e) => setForm({ ...form, duration_s: Number(e.target.value) })}
                />
              </Field>
              <Field label="Màu nhấn">
                <TextInput
                  value={form.accent_color ?? '#3fb950'}
                  onChange={(e) => setForm({ ...form, accent_color: e.target.value })}
                />
              </Field>
              <div className="col-span-2 flex gap-6">
                <Toggle
                  checked={form.voice_enabled ?? false}
                  onChange={(v) => setForm({ ...form, voice_enabled: v })}
                  label="Giọng đọc tiếng Việt"
                />
                <Toggle checked={form.active ?? true} onChange={(v) => setForm({ ...form, active: v })} label="Đang bật" />
              </div>
            </div>
            <div className="mt-6 flex justify-end gap-2">
              <Button onClick={() => setForm(null)}>Huỷ</Button>
              <Button variant="primary" onClick={() => void save()}>
                Lưu
              </Button>
            </div>
          </div>
        </div>
      ) : null}
    </PageShell>
  )
}
