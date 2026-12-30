import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, downloadProjectExportBundle, setOrbitReelApiKey } from './api'
import apiSource from './api.ts?raw'

function stubFetch(response: { ok: boolean; status: number; body: unknown }) {
  const fetchMock = vi.fn(async () => ({
    ok: response.ok,
    status: response.status,
    json: async () => response.body,
    text: async () => (typeof response.body === 'string' ? response.body : JSON.stringify(response.body)),
  }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  localStorage.clear()
  vi.unstubAllGlobals()
})

describe('api', () => {
  it('ghép /api vào trước đường dẫn và trả về json', async () => {
    const fetchMock = stubFetch({ ok: true, status: 200, body: [{ id: 1 }] })

    await expect(api('/channels')).resolves.toEqual([{ id: 1 }])
    expect(fetchMock).toHaveBeenCalledWith('/api/channels', undefined)
  })

  it('tự động gắn X-API-Key khi orbitreel_api_key được cấu hình', async () => {
    localStorage.setItem('orbitreel_api_key', 'secret-key-123')
    const fetchMock = stubFetch({ ok: true, status: 200, body: { ok: true } })

    await api('/youtube/reconcile', { method: 'POST' })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const callArgs = fetchMock.mock.calls[0] as unknown[]
    const callInit = callArgs[1] as RequestInit
    expect(new Headers(callInit.headers).get('X-API-Key')).toBe('secret-key-123')
  })

  it('chuyển method và body nguyên trạng', async () => {
    const fetchMock = stubFetch({ ok: true, status: 201, body: { id: 2 } })
    const init = { method: 'POST', body: '{"name":"Kênh mới"}' }

    await api('/channels', init)
    expect(fetchMock).toHaveBeenCalledWith('/api/channels', init)
  })

  it('ném ApiError kèm status và nội dung lỗi từ backend', async () => {
    stubFetch({ ok: false, status: 404, body: 'Không tìm thấy kênh' })

    const error = await api('/channels/999').catch((caught: unknown) => caught)
    expect(error).toBeInstanceOf(ApiError)
    expect((error as ApiError).status).toBe(404)
    expect((error as ApiError).message).toBe('Không tìm thấy kênh')
  })

  it('downloadProjectExportBundle gắn X-API-Key khi export bundle', async () => {
    setOrbitReelApiKey('bundle-secret-456')
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      headers: new Headers({ 'content-disposition': 'attachment; filename="bundle.zip"' }),
      blob: async () => new Blob(['zipdata']),
    }))
    vi.stubGlobal('fetch', fetchMock)
    vi.stubGlobal('URL', {
      createObjectURL: vi.fn(() => 'blob:mock'),
      revokeObjectURL: vi.fn(),
    })

    const filename = await downloadProjectExportBundle(42)
    expect(filename).toBe('bundle.zip')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const callArgs = fetchMock.mock.calls[0] as unknown[]
    const callInit = callArgs[1] as RequestInit
    expect(new Headers(callInit?.headers).get('X-API-Key')).toBe('bundle-secret-456')
  })

  it('mọi lời gọi fetch() trong api.ts đều đi qua withApiKeyHeaders', () => {
    const fetchLines = apiSource
      .split('\n')
      .map((line: string, idx: number) => ({ line: line.trim(), num: idx + 1 }))
      .filter((item: { line: string; num: number }) => item.line.includes('fetch('))
    expect(fetchLines.length).toBeGreaterThanOrEqual(2)
    for (const item of fetchLines) {
      expect(item.line).toContain('withApiKeyHeaders(')
    }
  })
})
