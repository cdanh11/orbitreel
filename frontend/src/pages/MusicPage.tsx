import { useCallback, useEffect, useState } from 'react'
import { EmptyState, PageShell } from '../components/PageShell'
import { Button, SkeletonTableRow } from '../components/ui'
import { deleteMusic, fetchMusic, listMusic, scanMusic, type MusicTrack } from '../lib/api'
import { formatDuration, libraryMediaUrl } from '../lib/format'

const headCell = 'h-9 px-4 text-xs font-normal text-ink-mute'
const bodyCell = 'h-11 px-4'

export function MusicPage() {
  const [tracks, setTracks] = useState<MusicTrack[]>([])
  const [previewId, setPreviewId] = useState<number | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [fetching, setFetching] = useState(false)
  const [fetchQuery, setFetchQuery] = useState('flowing stream nature')
  const [fetchMood, setFetchMood] = useState('healing')
  const [loading, setLoading] = useState(true)

  const reload = useCallback(async () => {
    setTracks(await listMusic())
  }, [])

  useEffect(() => {
    let alive = true
    listMusic()
      .then((rows) => {
        if (alive) setTracks(rows)
      })
      .catch((exc: unknown) => {
        if (alive) setError(exc instanceof Error ? exc.message : String(exc))
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [])

  const scan = async () => {
    setBusy(true)
    setMessage(null)
    setError(null)
    try {
      const result = await scanMusic()
      setMessage(`Thêm ${result.added} · bỏ ${result.removed} · tổng ${result.total} bài`)
      await reload()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setBusy(false)
    }
  }

  const handleFetchMusic = async () => {
    if (!fetchQuery.trim()) return
    setFetching(true)
    setMessage(null)
    setError(null)
    try {
      const res = await fetchMusic({ query: fetchQuery.trim(), mood: fetchMood, limit: 2 })
      setMessage(
        res.added > 0
          ? `Đã tải thêm ${res.added} bản âm thanh/nhạc (${fetchMood}) từ nguồn sạch bản quyền`
          : 'Không tìm thêm được bản nhạc mới phù hợp — hãy thử từ khoá tiếng Anh khác (vd: gentle rain, calm piano, ocean waves).',
      )
      await reload()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setFetching(false)
    }
  }

  const remove = async (track: MusicTrack) => {
    if (!window.confirm(`Bỏ "${track.title}" khỏi kho? File trên đĩa không bị xoá.`)) return
    await deleteMusic(track.id)
    await reload()
  }

  return (
    <PageShell
      title="Kho nhạc"
      subtitle="Nhạc nền trong assets/music, mỗi thư mục con là một mood"
      actions={
        <Button variant="primary" onClick={() => void scan()} disabled={busy}>
          {busy ? 'Đang quét…' : 'Quét thư mục nhạc'}
        </Button>
      }
    >
      {message ? <p className="mb-4 font-mono text-xs text-ink-mute">{message}</p> : null}
      {error ? <p className="mb-4 text-sm text-neg">{error}</p> : null}

      <div className="mb-5 flex flex-wrap items-end gap-3 rounded-xl border border-edge bg-panel p-4">
        <div className="min-w-[240px] flex-1">
          <label className="mb-1.5 block text-xs text-ink-mute">
            Tải thêm nhạc / tiếng thiên nhiên sạch bản quyền (Wikimedia · Openverse · Freesound)
          </label>
          <input
            type="text"
            value={fetchQuery}
            onChange={(e) => setFetchQuery(e.target.value)}
            placeholder="vd: flowing stream nature, gentle rain, calm piano..."
            className="h-9 w-full rounded-lg border border-edge bg-deep px-3 text-sm text-ink outline-none focus:border-accent"
          />
        </div>
        <div className="w-36">
          <label className="mb-1.5 block text-xs text-ink-mute">Mood</label>
          <select
            value={fetchMood}
            onChange={(e) => setFetchMood(e.target.value)}
            className="h-9 w-full rounded-lg border border-edge bg-deep px-2.5 text-sm text-ink outline-none focus:border-accent"
          >
            <option value="healing">healing</option>
            <option value="chill">chill</option>
            <option value="upbeat">upbeat</option>
            <option value="cinematic">cinematic</option>
          </select>
        </div>
        <Button variant="quiet" onClick={() => void handleFetchMusic()} disabled={fetching}>
          {fetching ? 'Đang tìm & tải…' : 'Tải âm thanh'}
        </Button>
      </div>

      {loading ? (
        <div className="overflow-x-auto rounded-xl border border-edge bg-panel">
          <table className="w-full border-collapse text-sm">
            <tbody>
              {Array.from({ length: 4 }).map((_, i) => (
                <SkeletonTableRow key={i} columns={5} />
              ))}
            </tbody>
          </table>
        </div>
      ) : tracks.length === 0 && !error ? (
        <EmptyState
          lead="Kho nhạc đang trống"
          detail="Bỏ file mp3 vào assets/music, mỗi thư mục con là một mood như calm hay lofi, rồi bấm Quét thư mục nhạc."
          frameLabel="assets/music/"
        />
      ) : (
        <div className="overflow-x-auto rounded-xl border border-edge bg-panel">
          <table className="w-full border-collapse text-sm">
            <thead>
              <tr className="border-b border-edge text-left">
                <th className={headCell}>Bài</th>
                <th className={headCell}>Mood</th>
                <th className={`${headCell} text-right`}>Thời lượng</th>
                <th className={`${headCell} text-right`}>Đã dùng</th>
                <th className={`${headCell} w-16`} />
              </tr>
            </thead>
            <tbody>
              {tracks.map((track) => (
                <tr key={track.id} className="border-b border-edge/60 last:border-b-0 hover:bg-raised/60">
                  <td className={bodyCell}>{track.title}</td>
                  <td className={`${bodyCell} font-mono text-xs text-ink-dim`}>{track.mood}</td>
                  <td className={`${bodyCell} text-right font-mono text-xs tabular-nums text-ink-dim`}>
                    {formatDuration(track.duration_s)}
                  </td>
                  <td className={`${bodyCell} text-right font-mono text-xs tabular-nums text-ink-dim`}>
                    {track.used_count}
                  </td>
                  <td className={`${bodyCell} text-right`}>
                    {libraryMediaUrl(track.path, 'audio') ? (
                      <div className="space-y-2">
                        <Button variant="quiet" onClick={() => { setError(null); setPreviewId(previewId === track.id ? null : track.id) }}>
                          {previewId === track.id ? 'Đóng nghe thử' : 'Nghe thử'}
                        </Button>
                        <a className="inline-block px-3 py-2 text-amber-400 underline" href={libraryMediaUrl(track.path, 'audio')!} download>Tải mẫu</a>
                        {previewId === track.id && (
                          <audio aria-label={`Nghe thử ${track.title}`} src={libraryMediaUrl(track.path, 'audio')!} controls preload="metadata" onError={() => setError('Không phát được âm thanh. File có thể đã bị di chuyển hoặc định dạng không được trình duyệt hỗ trợ.')} />
                        )}
                      </div>
                    ) : <span className="text-ink-mute">Chưa có file nghe thử</span>}
                    <Button variant="quiet" onClick={() => void remove(track)}>
                      Bỏ
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </PageShell>
  )
}
