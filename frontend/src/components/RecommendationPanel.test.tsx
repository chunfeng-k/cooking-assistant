import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { CookingApi } from '../api/client'
import { createTestApi } from '../test/fakeApi'
import { recipeMatchSummary } from '../test/recipeFixtures'
import { RecommendationPanel } from './RecommendationPanel'

describe('RecommendationPanel', () => {
  it('renders match status, explanation, breakdown groups, and starts shopping', async () => {
    const recommendRecipes = vi.fn<CookingApi['recommendRecipes']>(async () => ({
      items: [recipeMatchSummary],
      degraded: false,
    }))
    const onShopRecipe = vi.fn()
    const api = createTestApi({ recommendRecipes })

    render(
      <RecommendationPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={onShopRecipe}
      />,
    )

    expect(await screen.findByRole('heading', { name: '番茄炒蛋' })).toBeInTheDocument()
    expect(recommendRecipes).toHaveBeenCalledWith('token', { limit: 10 })
    expect(screen.getByText('缺少必需食材', { selector: 'span.badge' })).toBeInTheDocument()
    expect(screen.getByText('标准菜谱')).toBeInTheDocument()
    expect(screen.getByText('已验证')).toBeInTheDocument()
    expect(screen.getByText('缺少必需食材：鸡胸肉；缺少调味料：盐。')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '已拥有' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '缺少必需食材' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '需要确认' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '可替代项' })).toBeInTheDocument()
    expect(screen.getByText('可用替代：豆腐')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '生成采购清单' }))

    expect(onShopRecipe).toHaveBeenCalledWith('recipe-1', '番茄炒蛋')
  })

  it('shows an explicit warning when explanations are degraded', async () => {
    const recommendRecipes = vi.fn<CookingApi['recommendRecipes']>(async () => ({
      items: [recipeMatchSummary],
      degraded: true,
    }))
    const api = createTestApi({ recommendRecipes })

    render(
      <RecommendationPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={vi.fn()}
      />,
    )

    await screen.findByRole('heading', { name: '番茄炒蛋' })
    expect(screen.getByText('LLM 解释暂时不可用，当前显示确定性解释。')).toBeInTheDocument()
  })

  it('shows an empty state and allows retrying after a request failure', async () => {
    const recommendRecipes = vi
      .fn<CookingApi['recommendRecipes']>()
      .mockRejectedValueOnce(new Error('服务暂时不可用'))
      .mockResolvedValueOnce({ items: [], degraded: false })
    const api = createTestApi({ recommendRecipes })

    render(
      <RecommendationPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={vi.fn()}
      />,
    )

    expect(await screen.findByText('服务暂时不可用')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '获取推荐' }))

    await waitFor(() => expect(recommendRecipes).toHaveBeenCalledTimes(2))
    expect(await screen.findByText('目前没有符合条件且已验证的菜谱。')).toBeInTheDocument()
  })
})
