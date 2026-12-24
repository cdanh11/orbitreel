import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api } from './api'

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
  vi.unstubAllGlobals()
})

describe('api', () => {
  it('ghép /api vào trước đường dẫn và trả về json', async () => {
    const fetchMock = stubFetch({ ok: true, status: 200, body: [{ id: 1 }] })

    await expect(api('/channels')).resolves.toEqual([{ id: 1 }])
    expect(fetchMock).toHaveBeenCalledWith('/api/channels', undefined)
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
})
