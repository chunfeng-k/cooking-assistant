import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { CookingApi, ShoppingListSummary } from '../api/client'
import { createTestApi } from '../test/fakeApi'
import { shoppingListFixture } from '../test/recipeFixtures'
import { ShoppingListPanel } from './ShoppingListPanel'

const shoppingSummary: ShoppingListSummary = {
  id: 'list-1',
  recipe_name: '番茄炒蛋',
  status: 'active',
  source_servings: 2,
  created_at: '2026-12-19T00:00:00Z',
  item_count: 2,
}

describe('ShoppingListPanel', () => {
  it('loads list snapshots, shows item statuses, and toggles purchased state', async () => {
    const listShoppingLists = vi.fn<CookingApi['listShoppingLists']>(async () => ({
      items: [shoppingSummary],
    }))
    const getShoppingList = vi.fn<CookingApi['getShoppingList']>(async () => shoppingListFixture)
    const updateShoppingListItem = vi.fn<CookingApi['updateShoppingListItem']>(
      async (_token, _listId, _itemId, purchased) => ({
        ...shoppingListFixture.items[0],
        purchased,
      }),
    )
    const api = createTestApi({
      listShoppingLists,
      getShoppingList,
      updateShoppingListItem,
    })

    render(
      <ShoppingListPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        target={null}
        onClearTarget={vi.fn()}
      />,
    )

    expect(await screen.findByText('番茄炒蛋')).toBeInTheDocument()
    expect(
      screen.getByText('还没有选择菜谱。请在“推荐”或“发现”页面点击“生成采购清单”。'),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '查看清单' }))

    expect(await screen.findByRole('heading', { name: '清单详情' })).toBeInTheDocument()
    expect(getShoppingList).toHaveBeenCalledWith('token', 'list-1')
    expect(screen.getByText('盐')).toBeInTheDocument()
    expect(screen.getByText('食用油')).toBeInTheDocument()
    expect(screen.getByText('适量')).toBeInTheDocument()
    expect(screen.getByText('原因：菜谱用量未知')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '可选建议' })).toBeInTheDocument()
    expect(screen.getByText('小葱 · 可选食材缺失')).toBeInTheDocument()

    fireEvent.click(screen.getByLabelText('标记已购买 盐'))
    await waitFor(() => {
      expect(updateShoppingListItem).toHaveBeenCalledWith('token', 'list-1', 'item-1', true)
    })
    expect(await screen.findByLabelText('取消已购买 盐')).toBeInTheDocument()
  })

  it('creates a snapshot from the selected recipe and clears the target', async () => {
    const listShoppingLists = vi.fn<CookingApi['listShoppingLists']>(async () => ({
      items: [],
    }))
    const createShoppingList = vi.fn<CookingApi['createShoppingList']>(
      async () => shoppingListFixture,
    )
    const onClearTarget = vi.fn()
    const api = createTestApi({ listShoppingLists, createShoppingList })

    render(
      <ShoppingListPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        target={{ id: 'recipe-1', name: '番茄炒蛋' }}
        onClearTarget={onClearTarget}
      />,
    )

    expect(screen.getByText(/已选择菜谱：/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('制作份数'), { target: { value: '4' } })
    fireEvent.click(screen.getByRole('button', { name: '创建采购清单' }))

    await waitFor(() => {
      expect(createShoppingList).toHaveBeenCalledWith('token', {
        recipe_id: 'recipe-1',
        servings: 4,
      })
    })
    expect(onClearTarget).toHaveBeenCalled()
    expect(
      await screen.findByText('采购清单已创建，可在下方查看并勾选购买状态。'),
    ).toBeInTheDocument()
    expect(await screen.findByRole('heading', { name: '清单详情' })).toBeInTheDocument()
    expect(screen.getByText('盐')).toBeInTheDocument()
  })
})
