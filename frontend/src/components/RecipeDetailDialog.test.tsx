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

  it('asks the model for substitutes and saves only the explicitly adopted rule', async () => {
    const getRecipe = vi.fn<CookingApi['getRecipe']>(async () => externalRecipeDetail)
    const matchRecipe = vi.fn<CookingApi['matchRecipe']>(async () => matchForDetail())
    const suggestIngredientSubstitutions = vi.fn<CookingApi['suggestIngredientSubstitutions']>(
      async () => ({
        recipe_id: 'recipe-2',
        recipe_name: '网页菜谱',
        suggestions: [
          {
            missing_ingredient_id: 'chicken',
            missing_ingredient_name: '鸡胸肉',
            required_quantity: '100',
            unit: 'g',
            amount_text: null,
            substitute_ingredient_id: 'chicken-thigh',
            substitute_ingredient_name: '鸡腿肉',
            inventory_quantity: '300',
            inventory_unit: 'g',
            reason: '鸡腿肉口感接近，可用于这道菜',
            confidence: 0.82,
          },
        ],
        degraded: false,
        message: null,
      }),
    )
    const adoptIngredientSubstitution = vi.fn<CookingApi['adoptIngredientSubstitution']>(
      async () => ({
        ingredient_id: 'chicken',
        ingredient_name: '鸡胸肉',
        substitute_ingredient_id: 'chicken-thigh',
        substitute_ingredient_name: '鸡腿肉',
        note: '鸡腿肉口感接近，可用于这道菜',
        source_reference: '用户采纳 AI 替代建议',
        reviewed_by: '匿名会话用户',
        reviewed_at: '2026-12-20T12:00:00Z',
      }),
    )
    const api = createTestApi({
      getRecipe,
      matchRecipe,
      suggestIngredientSubstitutions,
      adoptIngredientSubstitution,
    })

    render(
      <RecipeDetailDialog
        api={api}
        token="token"
        recipeId="recipe-2"
        onClose={vi.fn()}
        onUnauthorized={vi.fn()}
      />,
    )

    expect(await screen.findByRole('heading', { name: 'AI 替代建议' })).toBeInTheDocument()
    expect(adoptIngredientSubstitution).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '让 AI 想想替代方案' }))

    await waitFor(() => {
      expect(suggestIngredientSubstitutions).toHaveBeenCalledWith('token', 'recipe-2')
    })
    expect(await screen.findByText('鸡腿肉口感接近，可用于这道菜')).toBeInTheDocument()
    expect(
      screen.getByText('需要 100 克 (g) · 替代品库存 300 克 (g) · 模型置信度 82%'),
    ).toBeInTheDocument()
    expect(adoptIngredientSubstitution).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: '采纳 鸡胸肉 用 鸡腿肉 替代' }))

    await waitFor(() => {
      expect(adoptIngredientSubstitution).toHaveBeenCalledWith('token', {
        ingredient_id: 'chicken',
        substitute_ingredient_id: 'chicken-thigh',
        note: '鸡腿肉口感接近，可用于这道菜',
      })
    })
    expect(
      await screen.findByText(/已采纳：鸡胸肉 可用 鸡腿肉 替代。规则已加入种子库并立即用于匹配。/),
    ).toBeInTheDocument()
    await waitFor(() => expect(matchRecipe).toHaveBeenCalledTimes(2))
    expect(
      screen.queryByRole('button', { name: '采纳 鸡胸肉 用 鸡腿肉 替代' }),
    ).not.toBeInTheDocument()
  })
})
