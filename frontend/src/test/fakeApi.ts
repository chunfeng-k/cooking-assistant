import { vi } from 'vitest'

import type { CookingApi, SessionResponse, VideoSearchResponse } from '../api/client'

export type MemoryStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

export function createMemoryStorage(initial: Record<string, string> = {}): MemoryStorage {
  const values = new Map(Object.entries(initial))
  return {
    getItem(key) {
      return values.get(key) ?? null
    },
    setItem(key, value) {
      values.set(key, value)
    },
    removeItem(key) {
      values.delete(key)
    },
  }
}

export const testSession: SessionResponse = {
  token: 'test-token',
  token_type: 'Bearer',
  idle_timeout_days: 90,
}

const emptyVideoResponse: VideoSearchResponse = {
  mode: 'provider_results',
  provider: 'bilibili',
  items: [],
  message: null,
}

export function createTestApi(overrides: Partial<CookingApi> = {}): CookingApi {
  return {
    createSession: vi.fn(async () => testSession),
    deleteCurrentSession: vi.fn(async () => undefined),
    parseIngredients: vi.fn(async () => ({
      items: [],
      needs_review: false,
      message: null,
    })),
    confirmNewIngredient: vi.fn(async () => {
      throw new Error('confirmNewIngredient is not configured in this test')
    }),
    listInventory: vi.fn(async () => ({ items: [] })),
    saveInventoryItems: vi.fn(async () => ({ items: [] })),
    updateInventoryItem: vi.fn(async () => {
      throw new Error('updateInventoryItem is not configured in this test')
    }),
    deleteInventoryItem: vi.fn(async () => undefined),
    searchVideos: vi.fn(async () => emptyVideoResponse),
    recommendRecipes: vi.fn(async () => ({ items: [], degraded: false })),
    matchRecipe: vi.fn(async () => {
      throw new Error('matchRecipe is not configured in this test')
    }),
    suggestIngredientSubstitutions: vi.fn(async (_token, recipeId) => ({
      recipe_id: recipeId,
      recipe_name: '测试菜谱',
      suggestions: [],
      degraded: false,
      message: null,
    })),
    adoptIngredientSubstitution: vi.fn(async () => {
      throw new Error('adoptIngredientSubstitution is not configured in this test')
    }),
    discoverRecipes: vi.fn(async () => ({ candidates: [], degraded: false, message: null })),
    getRecipe: vi.fn(async () => {
      throw new Error('getRecipe is not configured in this test')
    }),
    createShoppingList: vi.fn(async () => {
      throw new Error('createShoppingList is not configured in this test')
    }),
    listShoppingLists: vi.fn(async () => ({ items: [] })),
    getShoppingList: vi.fn(async () => {
      throw new Error('getShoppingList is not configured in this test')
    }),
    updateShoppingListItem: vi.fn(async () => {
      throw new Error('updateShoppingListItem is not configured in this test')
    }),
    askAgent: vi.fn(async () => ({
      reply: '目前还没有可以执行的操作。',
      actions: [],
      sources: [],
      degraded: false,
    })),
    ...overrides,
  }
}
