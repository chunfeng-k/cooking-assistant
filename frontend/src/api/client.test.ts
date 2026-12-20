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

  it('calls recommendation, discovery, and recipe detail endpoints', async () => {
    const fetchMock = vi
      .fn<FetchLike>()
      .mockResolvedValueOnce(jsonResponse({ items: [], degraded: false }))
      .mockResolvedValueOnce(
        jsonResponse({
          id: 'recipe-1',
          name: '测试菜谱',
          source_type: 'curated',
          verification_status: 'verified',
          match_status: 'ready',
          matched_ingredients: [],
          missing_required_ingredients: [],
          missing_seasonings: [],
          missing_optional_ingredients: [],
          needs_confirmation_ingredients: [],
          substitutable_ingredients: [],
          explanation: '可以制作。',
          degraded: false,
        }),
      )
      .mockResolvedValueOnce(jsonResponse({ candidates: [], degraded: false, message: null }))
      .mockResolvedValueOnce(
        jsonResponse({
          id: 'recipe-1',
          name: '测试菜谱',
          description: null,
          cuisine: null,
          difficulty: null,
          cooking_time_minutes: 10,
          servings: 2,
          source_type: 'curated',
          verification_status: 'verified',
          source: {
            reference: null,
            url: null,
            title: null,
            retrieved_at: null,
            extraction_status: 'not_applicable',
          },
          reviewed_by: null,
          reviewed_at: null,
          ingredients: [],
        }),
      )
    const api = new HttpCookingApi('http://api.test', fetchMock)

    await api.recommendRecipes('session-token', {
      limit: 5,
      preferences: { max_cooking_time_minutes: 30 },
    })
    await api.matchRecipe('session-token', 'recipe-1')
    await api.discoverRecipes('session-token', { query: '糖醋排骨', limit: 3 })
    await api.getRecipe('session-token', 'recipe-1')

    expect(fetchMock.mock.calls[0][0]).toBe('http://api.test/api/v1/recipes/recommend')
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST')
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({
      limit: 5,
      preferences: { max_cooking_time_minutes: 30 },
    })
    expect(fetchMock.mock.calls[1][0]).toBe('http://api.test/api/v1/recipes/recipe-1/match')
    expect(fetchMock.mock.calls[2][0]).toBe('http://api.test/api/v1/recipes/discover')
    expect(JSON.parse(String(fetchMock.mock.calls[2][1]?.body))).toEqual({
      query: '糖醋排骨',
      limit: 3,
    })
    expect(fetchMock.mock.calls[3][0]).toBe('http://api.test/api/v1/recipes/recipe-1')
  })

  it('calls shopping-list create, list, detail, and purchase-update endpoints', async () => {
    const fetchMock = vi
      .fn<FetchLike>()
      .mockResolvedValueOnce(
        jsonResponse(
          {
            id: 'list-1',
            recipe_id: 'recipe-1',
            recipe_name: '测试菜谱',
            status: 'active',
            source_servings: 2,
            source_type: 'curated',
            verification_status: 'verified',
            items: [],
            optional_suggestions: [],
          },
          201,
        ),
      )
      .mockResolvedValueOnce(jsonResponse({ items: [] }))
      .mockResolvedValueOnce(
        jsonResponse({
          id: 'list-1',
          recipe_id: 'recipe-1',
          recipe_name: '测试菜谱',
          status: 'active',
          source_servings: 2,
          source_type: 'curated',
          verification_status: 'verified',
          items: [],
          optional_suggestions: [],
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          id: 'item-1',
          ingredient_id: 'ingredient-1',
          canonical_name: '鸡蛋',
          role: 'required',
          required_quantity: '2',
          unit: 'piece',
          amount_text: null,
          item_status: 'to_buy',
          reason: null,
          purchased: true,
        }),
      )
    const api = new HttpCookingApi('http://api.test', fetchMock)

    await api.createShoppingList('session-token', {
      recipe_id: 'recipe-1',
      servings: 2,
    })
    await api.listShoppingLists('session-token', 'active')
    await api.getShoppingList('session-token', 'list-1')
    await api.updateShoppingListItem('session-token', 'list-1', 'item-1', true)

    expect(fetchMock.mock.calls[0][0]).toBe('http://api.test/api/v1/shopping-lists')
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST')
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({
      recipe_id: 'recipe-1',
      servings: 2,
    })
    expect(fetchMock.mock.calls[1][0]).toBe('http://api.test/api/v1/shopping-lists?status=active')
    expect(fetchMock.mock.calls[2][0]).toBe('http://api.test/api/v1/shopping-lists/list-1')
    expect(fetchMock.mock.calls[3][0]).toBe(
      'http://api.test/api/v1/shopping-lists/list-1/items/item-1',
    )
    expect(fetchMock.mock.calls[3][1]?.method).toBe('PATCH')
    expect(JSON.parse(String(fetchMock.mock.calls[3][1]?.body))).toEqual({ purchased: true })
  })

  it('posts client-owned history to the agent endpoint', async () => {
    const fetchMock = vi.fn<FetchLike>(async () =>
      jsonResponse({ reply: '你好', actions: [], sources: [], degraded: false }),
    )
    const api = new HttpCookingApi('http://api.test', fetchMock)

    const response = await api.askAgent('session-token', [
      { role: 'user', content: '我有什么食材？' },
    ])

    expect(response.reply).toBe('你好')
    expect(fetchMock.mock.calls[0][0]).toBe('http://api.test/api/v1/agent/messages')
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST')
    expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({
      Authorization: 'Bearer session-token',
      'Content-Type': 'application/json',
    })
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({
      messages: [{ role: 'user', content: '我有什么食材？' }],
    })
  })

  it('posts an explicitly confirmed new ingredient', async () => {
    const fetchMock = vi.fn<FetchLike>(async () =>
      jsonResponse({
        ingredient_id: 'new-larou',
        canonical_name: '腊肉',
        category: '腌腊肉制品',
        default_unit: 'g',
        aliases: ['腊猪肉'],
      }),
    )
    const api = new HttpCookingApi('http://api.test', fetchMock)
    const request = {
      canonical_name: '腊肉',
      category: '腌腊肉制品',
      default_unit: 'g' as const,
      aliases: ['腊猪肉'],
      quantity: '500',
      unit: 'g' as const,
      quantity_status: 'known' as const,
      expiry_date: null,
    }

    const response = await api.confirmNewIngredient('session-token', request)

    expect(response.ingredient_id).toBe('new-larou')
    expect(fetchMock.mock.calls[0][0]).toBe('http://api.test/api/v1/ingredients/confirm')
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST')
    expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({
      Authorization: 'Bearer session-token',
      'Content-Type': 'application/json',
    })
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual(request)
  })

  it('requests AI substitution suggestions and posts only an explicit adoption', async () => {
    const fetchMock = vi
      .fn<FetchLike>()
      .mockResolvedValueOnce(
        jsonResponse({
          recipe_id: 'recipe-2',
          recipe_name: '网页菜谱',
          suggestions: [],
          degraded: false,
          message: null,
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse(
          {
            ingredient_id: 'chicken',
            ingredient_name: '鸡胸肉',
            substitute_ingredient_id: 'chicken-thigh',
            substitute_ingredient_name: '鸡腿肉',
            note: '口感接近',
            source_reference: '用户采纳 AI 替代建议',
            reviewed_by: '匿名会话用户',
            reviewed_at: '2026-12-20T12:00:00Z',
          },
          201,
        ),
      )
    const api = new HttpCookingApi('http://api.test', fetchMock)

    await api.suggestIngredientSubstitutions('session-token', 'recipe-2')
    expect(fetchMock.mock.calls[0][0]).toBe(
      'http://api.test/api/v1/recipes/recipe-2/substitution-suggestions',
    )
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST')
    expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({
      Authorization: 'Bearer session-token',
    })

    const adoptionRequest = {
      ingredient_id: 'chicken',
      substitute_ingredient_id: 'chicken-thigh',
      note: '口感接近',
    }
    const adopted = await api.adoptIngredientSubstitution('session-token', adoptionRequest)
    expect(fetchMock.mock.calls[1][0]).toBe('http://api.test/api/v1/ingredients/substitutions')
    expect(fetchMock.mock.calls[1][1]?.method).toBe('POST')
    expect(fetchMock.mock.calls[1][1]?.headers).toMatchObject({
      Authorization: 'Bearer session-token',
      'Content-Type': 'application/json',
    })
    expect(JSON.parse(String(fetchMock.mock.calls[1][1]?.body))).toEqual(adoptionRequest)
    expect(adopted.substitute_ingredient_name).toBe('鸡腿肉')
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
