import { StrictMode } from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from './api/client'
import type { CookingApi } from './api/client'
import App from './App'
import { SESSION_TOKEN_STORAGE_KEY } from './config'
import { createMemoryStorage, createTestApi, testSession } from './test/fakeApi'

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
    expect(await screen.findByRole('tab', { name: '视频搜索' })).toBeInTheDocument()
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
