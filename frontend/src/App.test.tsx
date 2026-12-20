import { StrictMode } from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from './api/client'
import type { CookingApi } from './api/client'
import App from './App'
import { SESSION_TOKEN_STORAGE_KEY } from './config'
import { createMemoryStorage, createTestApi, testSession } from './test/fakeApi'
import { recipeMatchSummary, shoppingListFixture } from './test/recipeFixtures'

describe('App', () => {
  it('creates an anonymous session, stores the token, and loads inventory', async () => {
    const createSession = vi.fn(async () => testSession)
    const listInventory = vi.fn(async () => ({ items: [] }))
    const api = createTestApi({ createSession, listInventory })
    const storage = createMemoryStorage()

    render(<App api={api} storage={storage} />)

    await waitFor(() => expect(listInventory).toHaveBeenCalledWith('test-token'))
    expect(createSession).toHaveBeenCalledTimes(1)
    expect(storage.getItem(SESSION_TOKEN_STORAGE_KEY)).toBe('test-token')
    expect(await screen.findByText('匿名会话已连接')).toBeInTheDocument()
    expect(await screen.findByLabelText('食材文本')).toBeInTheDocument()
  })

  it('reuses an existing token without creating a new session', async () => {
    const createSession = vi.fn(async () => testSession)
    const listInventory = vi.fn(async () => ({ items: [] }))
    const api = createTestApi({ createSession, listInventory })
    const storage = createMemoryStorage({
      [SESSION_TOKEN_STORAGE_KEY]: 'existing-token',
    })

    render(<App api={api} storage={storage} />)

    await waitFor(() => expect(listInventory).toHaveBeenCalledWith('existing-token'))
    expect(createSession).not.toHaveBeenCalled()
    expect(storage.getItem(SESSION_TOKEN_STORAGE_KEY)).toBe('existing-token')
  })

  it('explains an expired session and can create a fresh one on request', async () => {
    const listInventory = vi
      .fn()
      .mockRejectedValueOnce(new ApiRequestError(401, 'UNAUTHORIZED', '匿名会话无效或已过期'))
      .mockResolvedValue({ items: [] })
    const createSession = vi.fn(async () => ({
      ...testSession,
      token: 'renewed-token',
    }))
    const api = createTestApi({ createSession, listInventory })
    const storage = createMemoryStorage({
      [SESSION_TOKEN_STORAGE_KEY]: 'expired-token',
    })

    render(<App api={api} storage={storage} />)

    expect(await screen.findByRole('heading', { name: '匿名会话已失效' })).toBeInTheDocument()
    expect(storage.getItem(SESSION_TOKEN_STORAGE_KEY)).toBeNull()
    expect(createSession).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: '重新建立匿名会话' }))

    await waitFor(() => expect(createSession).toHaveBeenCalledTimes(1))
    expect(await screen.findByRole('tab', { name: '助手' })).toBeInTheDocument()
    expect(storage.getItem(SESSION_TOKEN_STORAGE_KEY)).toBe('renewed-token')
  })

  it('clears current data only after the user confirms a session reset', async () => {
    const createSession = vi.fn<CookingApi['createSession']>(async () => testSession)
    const deleteCurrentSession = vi.fn<CookingApi['deleteCurrentSession']>(async () => undefined)
    const listInventory = vi.fn<CookingApi['listInventory']>(async () => ({ items: [] }))
    const api = createTestApi({ createSession, deleteCurrentSession, listInventory })
    const storage = createMemoryStorage({
      [SESSION_TOKEN_STORAGE_KEY]: 'existing-token',
    })

    render(<App api={api} storage={storage} />)

    await screen.findByRole('tab', { name: '库存' })
    expect(deleteCurrentSession).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '重置会话' }))

    expect(screen.getByText('删除当前库存并重置？')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '确认重置' }))

    await waitFor(() => {
      expect(deleteCurrentSession).toHaveBeenCalledWith('existing-token')
    })
    await waitFor(() => expect(createSession).toHaveBeenCalledTimes(1))
    expect(await screen.findByText('匿名会话已连接')).toBeInTheDocument()
    expect(storage.getItem(SESSION_TOKEN_STORAGE_KEY)).toBe('test-token')
  })

  it('lazily mounts the recommendation, discovery, and shopping-list tabs', async () => {
    const recommendRecipes = vi.fn<CookingApi['recommendRecipes']>(async () => ({
      items: [],
      degraded: false,
    }))
    const listShoppingLists = vi.fn<CookingApi['listShoppingLists']>(async () => ({
      items: [],
    }))
    const api = createTestApi({ recommendRecipes, listShoppingLists })
    const storage = createMemoryStorage({
      [SESSION_TOKEN_STORAGE_KEY]: 'existing-token',
    })

    render(<App api={api} storage={storage} />)

    await screen.findByRole('tab', { name: '推荐' })
    expect(screen.queryByRole('tab', { name: '视频搜索' })).not.toBeInTheDocument()
    expect(recommendRecipes).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('tab', { name: '推荐' }))

    expect(await screen.findByRole('heading', { name: '推荐菜谱' })).toBeInTheDocument()
    await waitFor(() =>
      expect(recommendRecipes).toHaveBeenCalledWith('existing-token', { limit: 10 }),
    )
    expect(screen.getByRole('tab', { name: '发现' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: '采购清单' }))
    expect(await screen.findByRole('heading', { name: '创建采购清单' })).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: '我的采购清单' })).toBeInTheDocument()
    await waitFor(() => expect(listShoppingLists).toHaveBeenCalledWith('existing-token'))

    fireEvent.click(screen.getByRole('tab', { name: '助手' }))
    expect(await screen.findByRole('heading', { name: '助手' })).toBeInTheDocument()
    expect(screen.getByLabelText('向助手提问')).toBeInTheDocument()
  })

  it('moves a selected recommendation into the shopping-list creation flow', async () => {
    const recommendRecipes = vi.fn<CookingApi['recommendRecipes']>(async () => ({
      items: [recipeMatchSummary],
      degraded: false,
    }))
    const listShoppingLists = vi.fn<CookingApi['listShoppingLists']>(async () => ({
      items: [],
    }))
    const createShoppingList = vi.fn<CookingApi['createShoppingList']>(
      async () => shoppingListFixture,
    )
    const api = createTestApi({
      recommendRecipes,
      listShoppingLists,
      createShoppingList,
    })
    const storage = createMemoryStorage({
      [SESSION_TOKEN_STORAGE_KEY]: 'existing-token',
    })

    render(<App api={api} storage={storage} />)

    await screen.findByRole('tab', { name: '推荐' })
    fireEvent.click(screen.getByRole('tab', { name: '推荐' }))
    expect(await screen.findByRole('heading', { name: '番茄炒蛋' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '生成采购清单' }))
    expect(await screen.findByRole('heading', { name: '创建采购清单' })).toBeInTheDocument()
    expect(screen.getByText(/已选择菜谱：/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '创建采购清单' }))

    await waitFor(() => {
      expect(createShoppingList).toHaveBeenCalledWith('existing-token', {
        recipe_id: 'recipe-1',
        servings: 2,
      })
    })
    expect(await screen.findByRole('heading', { name: '清单详情' })).toBeInTheDocument()
  })

  it('creates only one session under React StrictMode', async () => {
    const createSession = vi.fn(async () => testSession)
    const api = createTestApi({ createSession })

    render(
      <StrictMode>
        <App api={api} storage={createMemoryStorage()} />
      </StrictMode>,
    )

    expect(await screen.findByRole('tab', { name: '库存' })).toBeInTheDocument()
    expect(createSession).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('heading', { level: 1, name: 'Cooking Assistant' })).toBeInTheDocument()
  })
})
