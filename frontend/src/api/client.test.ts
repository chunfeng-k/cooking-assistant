import { describe, expect, it, vi } from 'vitest'

import { ApiRequestError, HttpCookingApi } from './client'
import type { FetchLike } from './client'

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response
}

function noContentResponse(): Response {
  return {
    ok: true,
    status: 204,
    json: async () => {
      throw new Error('204 response has no body')
    },
  } as unknown as Response
}

describe('HttpCookingApi', () => {
  it('creates an anonymous session without an auth header', async () => {
    const fetchMock = vi.fn<FetchLike>(async () =>
      jsonResponse({ token: 'session-token', token_type: 'Bearer', idle_timeout_days: 90 }, 201),
    )
    const api = new HttpCookingApi('http://api.test', fetchMock)

    const session = await api.createSession()

    expect(session.token).toBe('session-token')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://api.test/api/v1/sessions')
    expect(init?.method).toBe('POST')
    expect(init?.headers).toMatchObject({ Accept: 'application/json' })
  })

  it('sends bearer auth and parses inventory', async () => {
    const fetchMock = vi.fn<FetchLike>(async () =>
      jsonResponse({
        items: [
          {
            id: 'item-1',
            ingredient_id: 'ingredient-1',
            canonical_name: '鸡蛋',
            quantity: '2',
            unit: 'piece',
            quantity_status: 'known',
            expiry_date: null,
            updated_at: '2026-12-19T00:00:00Z',
          },
        ],
      }),
    )
    const api = new HttpCookingApi('http://api.test', fetchMock)

    const response = await api.listInventory('session-token')

    expect(response.items[0].canonical_name).toBe('鸡蛋')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('http://api.test/api/v1/inventory')
    expect(init?.method).toBe('GET')
    expect(init?.headers).toMatchObject({ Authorization: 'Bearer session-token' })
  })

  it('posts ingredient text and video search queries', async () => {
    const fetchMock = vi
      .fn<FetchLike>()
      .mockResolvedValueOnce(jsonResponse({ items: [], needs_review: false, message: null }))
      .mockResolvedValueOnce(
        jsonResponse({ mode: 'provider_results', provider: 'bilibili', items: [], message: null }),
      )
    const api = new HttpCookingApi('http://api.test', fetchMock)

    await api.parseIngredients('session-token', '鸡蛋2个')
    await api.searchVideos('session-token', '番茄炒蛋', 7)

    const [, parseInit] = fetchMock.mock.calls[0]
    expect(parseInit?.method).toBe('POST')
    expect(parseInit?.headers).toMatchObject({
      Authorization: 'Bearer session-token',
      'Content-Type': 'application/json',
    })
    expect(JSON.parse(String(parseInit?.body))).toEqual({ text: '鸡蛋2个' })

    const searchUrl = new URL(String(fetchMock.mock.calls[1][0]))
    expect(searchUrl.pathname).toBe('/api/v1/videos/search')
    expect(searchUrl.searchParams.get('q')).toBe('番茄炒蛋')
    expect(searchUrl.searchParams.get('limit')).toBe('7')
  })

  it('maps the public error envelope to ApiRequestError', async () => {
    const fetchMock = vi.fn<FetchLike>(async () =>
      jsonResponse(
        {
          error: {
            code: 'UNAUTHORIZED',
            message: '匿名会话无效或已过期',
            details: [],
            request_id: 'request-id',
          },
        },
        401,
      ),
    )
    const api = new HttpCookingApi('http://api.test', fetchMock)

    await expect(api.listInventory('expired-token')).rejects.toMatchObject({
      status: 401,
      code: 'UNAUTHORIZED',
      message: '匿名会话无效或已过期',
    })
  })

  it('maps validation detail arrays and handles no-content deletion', async () => {
    const fetchMock = vi
      .fn<FetchLike>()
      .mockResolvedValueOnce(
        jsonResponse(
          {
            detail: [
              { loc: ['body', 'items'], msg: 'items 不能为空' },
              { loc: ['body', 'limit'], msg: 'limit 超出范围' },
            ],
          },
          422,
        ),
      )
      .mockResolvedValueOnce(noContentResponse())
    const api = new HttpCookingApi('http://api.test', fetchMock)

    await expect(api.saveInventoryItems('session-token', [])).rejects.toMatchObject({
      status: 422,
      message: 'items 不能为空；limit 超出范围',
    })
    await expect(api.deleteCurrentSession('session-token')).resolves.toBeUndefined()
    expect(fetchMock.mock.calls[1][1]?.method).toBe('DELETE')
  })

  it('converts network failures into a clear ApiRequestError', async () => {
    const fetchMock = vi.fn<FetchLike>(async () => {
      throw new TypeError('Failed to fetch')
    })
    const api = new HttpCookingApi('http://api.test', fetchMock)

    await expect(api.listInventory('session-token')).rejects.toEqual(
      expect.objectContaining({
        status: 0,
        code: 'NETWORK_ERROR',
        message: '无法连接后端服务，请确认后端已启动。',
      }),
    )
    await expect(api.listInventory('session-token')).rejects.toBeInstanceOf(ApiRequestError)
  })
})
