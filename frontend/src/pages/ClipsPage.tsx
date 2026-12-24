import { useCallback, useEffect, useState } from 'react'
import { PageShell } from '../components/PageShell'
import { Button, Field, Select, SkeletonTableRow, TextInput } from '../components/ui'
import { StatusDot } from '../components/StatusDot'
import {
  deleteClip,
  fetchClips,
  listChannels,
  listClips,
  type Channel,
  type Clip,
  type FetchRequest,
  type FetchResult,
} from '../lib/api'
import { formatDuration, libraryMediaUrl } from '../lib/format'

export function ClipsPage() {
  const [clips, setClips] = useState<Clip[]>([])
  const [previewId, setPreviewId] = useState<number | null>(null)
  const [channels, setChannels] = useState<Channel[]>([])
  const [usage, setUsage] = useState('all')
  const visibleClips = clips.filter((clip) => usage === 'all' || (usage === 'used' ? clip.used_count > 0 : clip.used_count === 0))
  const [fetchForm, setFetchForm] = useState<FetchRequest>({ channel_id: 0, orientation: 'vertical', per_page: 10, download_count: 1 })
  const validQuantity = Number.isInteger(fetchForm.download_count) && fetchForm.download_count! >= 1 && fetchForm.download_count! <= 50
  const [fetching, setFetching] = useState(false)
  const [fetchResult, setFetchResult] = useState<FetchResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const reload = useCallback(async () => {
    setClips(await listClips())
  }, [])

  useEffect(() => {
    let alive = true
    const fail = (exc: unknown) => {
      if (alive) setError(exc instanceof Error ? exc.message : String(exc))
    }
    listClips()
      .then((rows) => {
        if (alive) setClips(rows)
      })
      .catch(fail)
      .finally(() => {
        if (alive) setLoading(false)
      })
    listChannels()
      .then((rows) => {
        if (alive) setChannels(rows)
      })
      .catch(fail)
    return () => {
      alive = false
    }
  }, [])

  const handleFetch = async () => {
    if (fetching || !fetchForm.channel_id || !validQuantity) return
    setFetching(true)
    setError(null)
    setFetchResult(null)
    try {
      const result = await fetchClips(fetchForm)
      setFetchResult(result)
      await reload()
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc))
    } finally {
      setFetching(false)
    }
  }

  const handleDelete = async (clip: Clip) => {
    if (!window.confirm(`Xoá clip "${clip.provider}/${clip.source_id}"?`)) return
    await deleteClip(clip.id)
    await reload()
  }

  return (
    <PageShell
      title="Kho clip"
      subtitle="Footage dọc từ Pixabay và Coverr, tải về cache rồi gán vào kênh"
      actions={
        <>
          <Button variant="primary" onClick={handleFetch} disabled={fetching || !fetchForm.channel_id || !validQuantity}>
            {fetching ? 'Đang tải...' : 'Tải clip cho kênh đã chọn'}
          </Button>
        </>
      }
    >
      {error ? <p className="mb-4 text-sm text-neg">{error}</p> : null}

      <div className="mb-6 rounded-xl border border-edge bg-panel p-5">
        <h3 className="mb-4 font-medium">Tìm và tải clip</h3>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
          <Field label="Kênh">
            <Select
              value={String(fetchForm.channel_id)}
              onChange={(e) => setFetchForm({ ...fetchForm, channel_id: Number(e.target.value) })}
            >
              <option value="0">— Chọn kênh —</option>
              {channels.map((c) => (
                <option key={c.id} value={String(c.id)}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Từ khoá (ghi đè source_query)">
            <TextInput
              value={fetchForm.query ?? ''}
              onChange={(e) => setFetchForm({ ...fetchForm, query: e.target.value })}
              placeholder="Để trống dùng source_query của kênh"
            />
          </Field>
          <Field label="Định dạng">
            <Select
              value={fetchForm.orientation}
              onChange={(e) => setFetchForm({ ...fetchForm, orientation: e.target.value })}
            >
              <option value="vertical">Dọc (vertical)</option>
              <option value="horizontal">Ngang (horizontal)</option>
            </Select>
          </Field>
          <Field label="Số clip cần tải (1–50)">
            <TextInput
              type="number"
              min={1}
              max={50}
              step={1}
              value={fetchForm.download_count ?? 1}
              onChange={(e) => setFetchForm({ ...fetchForm, download_count: Number(e.target.value) })}
            />
          </Field>
          <Field label="Kết quả tìm kiếm mỗi trang">
            <TextInput
              type="number"
              min={1}
              max={50}
              value={fetchForm.per_page ?? 10}
              onChange={(e) => setFetchForm({ ...fetchForm, per_page: Number(e.target.value) })}
            />
          </Field>
        </div>

        {fetchResult && (
          <div className="mt-4 rounded-lg border border-edge bg-raised p-3 text-sm">
            <div className="flex flex-wrap gap-4 text-ink-dim">
              <span>Nguồn: <span className="font-mono">{fetchResult.provider}</span></span>
              <span>Tìm thấy: <span className="tabular-nums">{fetchResult.searched}</span></span>
              <span>Đã tải: <span className="tabular-nums text-pos">{fetchResult.downloaded}/{fetchResult.requested}</span></span>
              <span>{fetchResult.complete ? 'Đủ số lượng' : 'Chưa đủ số lượng'}</span>
              <span>Bỏ qua: <span className="tabular-nums">{fetchResult.skipped}</span></span>
              {Object.entries(fetchResult.skipped_reasons ?? {}).map(([reason, count]) => (
                <span key={reason}>{({ duplicate: 'Trùng', orientation: 'Sai định dạng', duration: 'Sai thời lượng' } as Record<string, string>)[reason] ?? reason}: {count}</span>
              ))}
              {!fetchResult.complete && <span>Lý do dừng: {fetchResult.stop_reason || 'Không rõ'}</span>}
              {fetchResult.errors.length > 0 && (
                <span className="text-neg">Lỗi: {fetchResult.errors.join('; ')}</span>
              )}
            </div>
          </div>
        )}
      </div>

      <div className="mb-4">
        <Field label={`Sử dụng clip (${visibleClips.length}/${clips.length})`}>
          <Select value={usage} onChange={(e) => setUsage(e.target.value)}>
            <option value="all">Tất cả</option>
            <option value="unused">Chưa dùng</option>
            <option value="used">Đã dùng</option>
          </Select>
        </Field>
      </div>
      <div className="rounded-xl border border-edge bg-panel overflow-hidden">
        <table className="w-full border-collapse text-sm">
          <thead>
            <tr className="border-b border-edge text-left">
              <th className="px-5 py-3 text-xs font-normal text-ink-mute">Provider / ID</th>
              <th className="px-5 py-3 text-xs font-normal text-ink-mute">Truy vấn</th>
              <th className="px-5 py-3 text-xs font-normal text-ink-mute">Kích thước</th>
              <th className="px-5 py-3 text-xs font-normal text-ink-mute">Thời lượng</th>
              <th className="px-5 py-3 text-xs font-normal text-ink-mute">Trạng thái</th>
              <th className="px-5 py-3 text-xs font-normal text-ink-mute">Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              Array.from({ length: 4 }).map((_, i) => <SkeletonTableRow key={i} columns={6} />)
            ) : visibleClips.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-5 py-12 text-center text-ink-mute">
                  Không có clip phù hợp. Đổi bộ lọc hoặc tải thêm clip.
                </td>
              </tr>
            ) : (
              visibleClips.map((clip) => (
                <tr key={clip.id} className="border-b border-edge/60 hover:bg-raised/60">
                  <td className="px-5 py-3 font-mono text-xs">
                    {clip.provider} / {clip.source_id}
                    {clip.provider === 'local' && ['test_lifestyle', 'test_nature', 'test_tech'].includes(clip.source_id) && (
                      <p className="mt-2 text-amber-400">Mẫu sọc màu — không dùng tự động</p>
                    )}
                  </td>
                  <td className="px-5 py-3 text-ink-dim truncate max-w-xs">{clip.query}</td>
                  <td className="px-5 py-3 text-ink-dim font-mono">
                    {clip.width} × {clip.height}
                  </td>
                  <td className="px-5 py-3 text-ink-dim font-mono">{formatDuration(clip.duration_s)}</td>
                  <td className="px-5 py-3">
                    <StatusDot status={clip.path ? 'ok' : 'warn'} />
                    <p className="mt-1 text-xs text-ink-dim">{clip.used_count > 0 ? `Đã dùng · ${clip.used_count} thành phẩm` : 'Chưa dùng · 0 thành phẩm'}</p>
                  </td>
                  <td className="px-5 py-3">
                    {libraryMediaUrl(clip.path, 'video') ? (
                      <div className="space-y-2">
                        <Button variant="quiet" onClick={() => { setError(null); setPreviewId(previewId === clip.id ? null : clip.id) }}>
                          {previewId === clip.id ? 'Đóng xem trước' : 'Xem trước'}
                        </Button>
                        <a className="inline-block px-3 py-2 text-amber-400 underline" href={libraryMediaUrl(clip.path, 'video')!} download>Tải mẫu</a>
                        {previewId === clip.id && (
                          <video aria-label={`Xem trước ${clip.source_id}`} className="max-h-80 w-48 rounded-lg bg-black" src={libraryMediaUrl(clip.path, 'video')!} controls preload="metadata" onError={() => setError('Không phát được clip. File có thể đã bị di chuyển hoặc định dạng không được trình duyệt hỗ trợ.')} />
                        )}
                      </div>
                    ) : <span className="text-ink-mute">Chưa có file xem trước</span>}
                    <Button variant="quiet" onClick={() => void handleDelete(clip)}>
                      Xoá
                    </Button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </PageShell>
  )
}