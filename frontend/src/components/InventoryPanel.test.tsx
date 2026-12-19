import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type {
  CookingApi,
  IngredientParseResult,
  InventoryItem,
  InventoryUpdateRequest,
} from '../api/client'
import { createTestApi } from '../test/fakeApi'
import { InventoryPanel } from './InventoryPanel'

const eggCandidate = { ingredient_id: 'egg', canonical_name: '鸡蛋' }
const tomatoCandidate = { ingredient_id: 'tomato', canonical_name: '番茄' }
const cherryTomatoCandidate = { ingredient_id: 'cherry-tomato', canonical_name: '圣女果' }
const potatoCandidate = { ingredient_id: 'potato', canonical_name: '土豆' }

const parsedResult: IngredientParseResult = {
  items: [
    {
      raw_text: '鸡蛋2个',
      ingredient_id: 'egg',
      name: '鸡蛋',
      canonical_name: '鸡蛋',
      quantity: '2',
      unit: 'piece',
      amount_text: null,
      quantity_status: 'known',
      status: 'recognized',
      candidates: [eggCandidate],
      confidence: 0.98,
    },
    {
      raw_text: '番茄',
      ingredient_id: null,
      name: '番茄',
      canonical_name: null,
      quantity: null,
      unit: null,
      amount_text: null,
      quantity_status: 'unknown',
      status: 'needs_review',
      candidates: [tomatoCandidate, cherryTomatoCandidate],
      confidence: 0.5,
    },
    {
      raw_text: '神秘酱',
      ingredient_id: null,
      name: '神秘酱',
      canonical_name: null,
      quantity: null,
      unit: null,
      amount_text: null,
      quantity_status: 'unknown',
      status: 'unrecognized',
      candidates: [],
      confidence: 0.1,
    },
    {
      raw_text: '土豆1个',
      ingredient_id: 'potato',
      name: '土豆',
      canonical_name: '土豆',
      quantity: '1',
      unit: 'piece',
      amount_text: null,
      quantity_status: 'known',
      status: 'recognized',
      candidates: [potatoCandidate],
      confidence: 0.98,
    },
  ],
  needs_review: true,
  message: '部分食材需要确认',
}

const existingPotato: InventoryItem = {
  id: 'inv-potato',
  ingredient_id: 'potato',
  canonical_name: '土豆',
  quantity: '1',
  unit: 'piece',
  quantity_status: 'known',
  expiry_date: null,
  updated_at: '2026-12-19T00:00:00Z',
}

const savedItems: InventoryItem[] = [
  {
    id: 'inv-egg',
    ingredient_id: 'egg',
    canonical_name: '鸡蛋',
    quantity: '2',
    unit: 'piece',
    quantity_status: 'known',
    expiry_date: null,
    updated_at: '2026-12-19T00:00:00Z',
  },
  {
    id: 'inv-tomato',
    ingredient_id: 'tomato',
    canonical_name: '番茄',
    quantity: '3',
    unit: 'piece',
    quantity_status: 'known',
    expiry_date: null,
    updated_at: '2026-12-19T00:00:00Z',
  },
  {
    ...existingPotato,
    quantity: '1',
  },
]

const existingEgg: InventoryItem = {
  id: 'inv-egg',
  ingredient_id: 'egg',
  canonical_name: '鸡蛋',
  quantity: '2',
  unit: 'piece',
  quantity_status: 'known',
  expiry_date: null,
  updated_at: '2026-12-19T00:00:00Z',
}

describe('InventoryPanel', () => {
  it('requires confirmation, shows overwrite impact, and saves only resolved items', async () => {
    const listInventory = vi.fn<CookingApi['listInventory']>(async () => ({
      items: [existingPotato],
    }))
    const parseIngredients = vi.fn<CookingApi['parseIngredients']>(async () => parsedResult)
    const saveInventoryItems = vi.fn<CookingApi['saveInventoryItems']>(async () => ({
      items: savedItems,
    }))
    const onUnauthorized = vi.fn()
    const api = createTestApi({ listInventory, parseIngredients, saveInventoryItems })

    render(<InventoryPanel api={api} token="token" onUnauthorized={onUnauthorized} />)

    expect(await screen.findByText('土豆')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('食材文本'), {
      target: { value: '鸡蛋2个、番茄、神秘酱、土豆1个' },
    })
    fireEvent.click(screen.getByRole('button', { name: '解析食材' }))

    expect(await screen.findByRole('heading', { name: '解析结果' })).toBeInTheDocument()
    expect(parseIngredients).toHaveBeenCalledWith('token', '鸡蛋2个、番茄、神秘酱、土豆1个')
    expect(screen.getByText('部分食材需要确认')).toBeInTheDocument()
    expect(screen.getByText(/以下食材已有库存/)).toBeInTheDocument()
    expect(screen.getByLabelText('保存 神秘酱')).toBeDisabled()
    expect(screen.getByLabelText('保存 番茄')).toBeDisabled()
    expect(screen.getByLabelText('保存 鸡蛋2个')).toBeChecked()
    expect(screen.getByLabelText('保存 土豆1个')).toBeChecked()

    fireEvent.change(screen.getByLabelText('番茄 标准食材'), {
      target: { value: 'tomato' },
    })
    expect(screen.getByLabelText('保存 番茄')).toBeEnabled()
    fireEvent.click(screen.getByLabelText('保存 番茄'))
    fireEvent.change(screen.getByLabelText('番茄 数量状态'), {
      target: { value: 'known' },
    })
    fireEvent.change(screen.getByLabelText('番茄 数量'), { target: { value: '3' } })
    fireEvent.change(screen.getByLabelText('番茄 单位'), { target: { value: 'piece' } })

    fireEvent.click(screen.getByRole('button', { name: '确认保存 3 项' }))

    await waitFor(() => {
      expect(saveInventoryItems).toHaveBeenCalledWith('token', [
        {
          ingredient_id: 'egg',
          quantity: '2',
          unit: 'piece',
          quantity_status: 'known',
          expiry_date: null,
        },
        {
          ingredient_id: 'tomato',
          quantity: '3',
          unit: 'piece',
          quantity_status: 'known',
          expiry_date: null,
        },
        {
          ingredient_id: 'potato',
          quantity: '1',
          unit: 'piece',
          quantity_status: 'known',
          expiry_date: null,
        },
      ])
    })
    expect(onUnauthorized).not.toHaveBeenCalled()
    expect(await screen.findByText(/已保存 3 项食材/)).toBeInTheDocument()
    expect(await screen.findByText('鸡蛋')).toBeInTheDocument()
    expect(screen.getByText('番茄')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: '解析结果' })).not.toBeInTheDocument()
  })

  it('updates an inventory item and deletes it after explicit confirmation', async () => {
    const listInventory = vi.fn<CookingApi['listInventory']>(async () => ({
      items: [existingEgg],
    }))
    const updatePayload: InventoryUpdateRequest = {
      quantity: '3',
      unit: 'piece',
      quantity_status: 'known',
      expiry_date: null,
    }
    const updateInventoryItem = vi.fn<CookingApi['updateInventoryItem']>(async () => ({
      ...existingEgg,
      quantity: '3',
      updated_at: '2026-12-19T01:00:00Z',
    }))
    const deleteInventoryItem = vi.fn<CookingApi['deleteInventoryItem']>(async () => undefined)
    const api = createTestApi({ listInventory, updateInventoryItem, deleteInventoryItem })

    render(<InventoryPanel api={api} token="token" onUnauthorized={vi.fn()} />)

    expect(await screen.findByText('鸡蛋')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '编辑' }))
    const editForm = screen.getByRole('form', { name: '编辑 鸡蛋' })
    fireEvent.change(within(editForm).getByLabelText('数量'), { target: { value: '3' } })
    fireEvent.click(within(editForm).getByRole('button', { name: '保存修改' }))

    await waitFor(() => {
      expect(updateInventoryItem).toHaveBeenCalledWith('token', 'inv-egg', updatePayload)
    })
    expect(await screen.findByText('3 个/件 (piece)')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '删除' }))
    expect(screen.getByText('确认删除？')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '确认删除' }))

    await waitFor(() => expect(deleteInventoryItem).toHaveBeenCalledWith('token', 'inv-egg'))
    expect(await screen.findByText(/库存还是空的/)).toBeInTheDocument()
  })
})
