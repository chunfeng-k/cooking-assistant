import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { CookingApi } from '../api/client'
import { createTestApi } from '../test/fakeApi'
import {
  discoveryResponse,
  externalRecipeDetail,
  pendingDiscoveryCandidate,
  recipeMatchSummary,
} from '../test/recipeFixtures'
import { DiscoveryPanel } from './DiscoveryPanel'

describe('DiscoveryPanel', () => {
  it('searches, labels external candidates, and supports detail and shopping actions', async () => {
    const discoverRecipes = vi.fn<CookingApi['discoverRecipes']>(async () => discoveryResponse)
    const getRecipe = vi.fn<CookingApi['getRecipe']>(async () => externalRecipeDetail)
    const matchRecipe = vi.fn<CookingApi['matchRecipe']>(async () => ({
      ...recipeMatchSummary,
      id: 'recipe-2',
      degraded: false,
    }))
    const onShopRecipe = vi.fn()
    const api = createTestApi({ discoverRecipes, getRecipe, matchRecipe })

    render(
      <DiscoveryPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={onShopRecipe}
      />,
    )

    fireEvent.change(screen.getByLabelText('菜名或描述'), {
      target: { value: '糖醋排骨' },
    })
    fireEvent.click(screen.getByRole('button', { name: '查找菜谱' }))

    expect(await screen.findByRole('heading', { name: '网页菜谱' })).toBeInTheDocument()
    expect(discoverRecipes).toHaveBeenCalledWith('token', {
      query: '糖醋排骨',
      limit: 5,
    })
    expect(screen.getByText('网页检索', { selector: 'span.badge' })).toBeInTheDocument()
    expect(screen.getAllByText('草稿')).toHaveLength(2)
    expect(screen.getByText('未保存候选')).toBeInTheDocument()
    expect(screen.getByText('网页检索/待确认')).toBeInTheDocument()
    expect(screen.getByText('未匹配标准食材：神秘酱；候选未保存')).toBeInTheDocument()
    expect(screen.getByText('待确认配料：神秘酱')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'https://example.com/recipe' })).toBeInTheDocument()

    expect(screen.getAllByRole('button', { name: '查看菜谱详情' })).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: '生成采购清单' }))
    expect(onShopRecipe).toHaveBeenCalledWith('recipe-2', '网页菜谱')

    fireEvent.click(screen.getByRole('button', { name: '查看菜谱详情' }))
    expect(await screen.findByRole('heading', { level: 2, name: '网页菜谱' })).toBeInTheDocument()
    expect(getRecipe).toHaveBeenCalledWith('token', 'recipe-2')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('validates the query before calling the API and shows degraded results', async () => {
    const discoverRecipes = vi.fn<CookingApi['discoverRecipes']>(async () => ({
      candidates: [pendingDiscoveryCandidate],
      degraded: true,
      message: 'AI 生成菜谱暂不可用',
    }))
    const api = createTestApi({ discoverRecipes })

    render(
      <DiscoveryPanel api={api} token="token" onUnauthorized={vi.fn()} onShopRecipe={vi.fn()} />,
    )

    fireEvent.click(screen.getByRole('button', { name: '查找菜谱' }))
    expect(await screen.findByText('请输入菜名或菜品描述。')).toBeInTheDocument()
    expect(discoverRecipes).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText('菜名或描述'), {
      target: { value: '糖醋排骨' },
    })
    fireEvent.click(screen.getByRole('button', { name: '查找菜谱' }))

    await waitFor(() => expect(discoverRecipes).toHaveBeenCalledTimes(1))
    expect(await screen.findByText('AI 生成菜谱暂不可用')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '待确认网页菜谱' })).toBeInTheDocument()
  })
})
