import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { CookingApi } from '../api/client'
import { createTestApi } from '../test/fakeApi'
import { externalRecipeDetail, recipeMatchSummary } from '../test/recipeFixtures'
import { RecipeDetailDialog } from './RecipeDetailDialog'

function matchForDetail() {
  return {
    ...recipeMatchSummary,
    id: 'recipe-2',
    degraded: false,
  }
}

describe('RecipeDetailDialog', () => {
  it('shows source, review status, current-inventory match, and a shopping-list action', async () => {
    const getRecipe = vi.fn<CookingApi['getRecipe']>(async () => externalRecipeDetail)
    const matchRecipe = vi.fn<CookingApi['matchRecipe']>(async () => matchForDetail())
    const onShopRecipe = vi.fn()
    const onClose = vi.fn()
    const api = createTestApi({ getRecipe, matchRecipe })

    render(
      <RecipeDetailDialog
        api={api}
        token="token"
        recipeId="recipe-2"
        onClose={onClose}
        onUnauthorized={vi.fn()}
        onShopRecipe={onShopRecipe}
      />,
    )

    expect(await screen.findByRole('heading', { name: '网页菜谱' })).toBeInTheDocument()
    expect(getRecipe).toHaveBeenCalledWith('token', 'recipe-2')
    expect(screen.getByText('网页检索', { selector: 'span.badge' })).toBeInTheDocument()
    expect(screen.getByText('草稿')).toBeInTheDocument()
    expect(screen.getByText('需确认来源')).toBeInTheDocument()
    expect(
      screen.getByText('该菜谱尚未完成人工审核，匹配和采购清单中的精确数量可能需要确认。'),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'https://example.com/recipe' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '当前库存匹配' })).toBeInTheDocument()
    expect(screen.getByText('缺少必需食材：鸡胸肉；缺少调味料：盐。')).toBeInTheDocument()
    expect(screen.getAllByText('鸡蛋')).toHaveLength(2)
    expect(screen.getByText('2 个/件 (piece)')).toBeInTheDocument()
    expect(screen.getByText('尚无人工审核记录')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '生成采购清单' }))
    expect(onShopRecipe).toHaveBeenCalledWith('recipe-2', '网页菜谱')
    fireEvent.click(screen.getByRole('button', { name: '关闭' }))
    expect(onClose).toHaveBeenCalled()
  })

  it('shows an error and can retry loading the detail', async () => {
    const getRecipe = vi
      .fn<CookingApi['getRecipe']>()
      .mockRejectedValueOnce(new Error('菜谱加载失败'))
      .mockResolvedValueOnce(externalRecipeDetail)
    const matchRecipe = vi.fn<CookingApi['matchRecipe']>(async () => matchForDetail())
    const api = createTestApi({ getRecipe, matchRecipe })

    render(
      <RecipeDetailDialog
        api={api}
        token="token"
        recipeId="recipe-2"
        onClose={vi.fn()}
        onUnauthorized={vi.fn()}
      />,
    )

    expect(await screen.findByText('菜谱加载失败')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '重试' }))

    await waitFor(() => expect(getRecipe).toHaveBeenCalledTimes(2))
    expect(await screen.findByRole('heading', { name: '网页菜谱' })).toBeInTheDocument()
  })
})
