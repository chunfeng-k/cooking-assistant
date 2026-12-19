import type {
  RecipeCandidate,
  RecipeDetailResponse,
  RecipeDiscoveryResponse,
  RecipeMatchSummary,
  ShoppingList,
} from '../api/client'

export const recipeMatchSummary: RecipeMatchSummary = {
  id: 'recipe-1',
  name: '番茄炒蛋',
  source_type: 'curated',
  verification_status: 'verified',
  match_status: 'missing_required',
  matched_ingredients: [
    {
      ingredient_id: 'egg',
      canonical_name: '鸡蛋',
      role: 'required',
      status: 'enough',
      required_quantity: '2',
      unit: 'piece',
      amount_text: null,
      inventory_quantity: '3',
      inventory_unit: 'piece',
    },
  ],
  missing_required_ingredients: [
    {
      ingredient_id: 'chicken',
      canonical_name: '鸡胸肉',
      role: 'required',
      status: 'missing',
      required_quantity: '100',
      unit: 'g',
      amount_text: null,
      inventory_quantity: null,
      inventory_unit: null,
    },
  ],
  missing_seasonings: [
    {
      ingredient_id: 'salt',
      canonical_name: '盐',
      role: 'seasoning',
      status: 'missing',
      required_quantity: '2',
      unit: 'g',
      amount_text: null,
      inventory_quantity: '0',
      inventory_unit: 'g',
    },
  ],
  missing_optional_ingredients: [
    {
      ingredient_id: 'onion',
      canonical_name: '小葱',
      role: 'optional',
      status: 'missing',
      required_quantity: '10',
      unit: 'g',
      amount_text: null,
      inventory_quantity: null,
      inventory_unit: null,
    },
  ],
  needs_confirmation_ingredients: [
    {
      ingredient_id: 'oil',
      canonical_name: '食用油',
      role: 'required',
      status: 'needs_confirmation',
      required_quantity: null,
      unit: null,
      amount_text: '适量',
      inventory_quantity: '未知',
      inventory_unit: null,
    },
  ],
  substitutable_ingredients: [
    {
      ingredient_id: 'chicken',
      canonical_name: '鸡胸肉',
      role: 'required',
      status: 'missing',
      required_quantity: '100',
      unit: 'g',
      amount_text: null,
      inventory_quantity: null,
      inventory_unit: null,
      substitutes: [
        {
          ingredient_id: 'tofu',
          canonical_name: '豆腐',
          inventory_quantity: '200',
          inventory_unit: 'g',
        },
      ],
    },
  ],
  explanation: '缺少必需食材：鸡胸肉；缺少调味料：盐。',
}

export const externalRecipeDetail: RecipeDetailResponse = {
  id: 'recipe-2',
  name: '网页菜谱',
  description: '来自网页的候选菜谱。',
  cuisine: null,
  difficulty: null,
  cooking_time_minutes: 25,
  servings: 2,
  source_type: 'web_retrieved',
  verification_status: 'draft',
  source: {
    reference: 'deepseek-search-api',
    url: 'https://example.com/recipe',
    title: '网页菜谱标题',
    retrieved_at: '2026-12-19T00:00:00Z',
    extraction_status: 'extracted',
  },
  reviewed_by: null,
  reviewed_at: null,
  ingredients: [
    {
      ingredient_id: 'egg',
      canonical_name: '鸡蛋',
      quantity: '2',
      unit: 'piece',
      amount_text: null,
      role: 'required',
      notes: null,
    },
  ],
}

export const savedDiscoveryCandidate: RecipeCandidate = {
  id: 'recipe-2',
  name: '网页菜谱',
  source_type: 'web_retrieved',
  verification_status: 'draft',
  source: externalRecipeDetail.source,
  warning: '网页检索/待确认',
  pending_ingredients: [],
}

export const pendingDiscoveryCandidate: RecipeCandidate = {
  id: null,
  name: '待确认网页菜谱',
  source_type: 'llm_generated',
  verification_status: 'draft',
  source: {
    reference: 'deepseek:test:recipe-discovery-v1',
    url: null,
    title: null,
    retrieved_at: '2026-12-19T01:00:00Z',
    extraction_status: 'not_applicable',
  },
  warning: '未匹配标准食材：神秘酱；候选未保存',
  pending_ingredients: ['神秘酱'],
}

export const discoveryResponse: RecipeDiscoveryResponse = {
  candidates: [savedDiscoveryCandidate, pendingDiscoveryCandidate],
  degraded: false,
  message: null,
}

export const shoppingListFixture: ShoppingList = {
  id: 'list-1',
  recipe_id: 'recipe-1',
  recipe_name: '番茄炒蛋',
  status: 'active',
  source_servings: 2,
  source_type: 'curated',
  verification_status: 'verified',
  items: [
    {
      id: 'item-1',
      ingredient_id: 'salt',
      canonical_name: '盐',
      role: 'seasoning',
      required_quantity: '2',
      unit: 'g',
      amount_text: null,
      item_status: 'to_buy',
      reason: null,
      purchased: false,
    },
    {
      id: 'item-2',
      ingredient_id: 'oil',
      canonical_name: '食用油',
      role: 'required',
      required_quantity: null,
      unit: null,
      amount_text: '适量',
      item_status: 'needs_confirmation',
      reason: 'recipe_quantity_unknown',
      purchased: false,
    },
  ],
  optional_suggestions: [
    {
      ingredient_id: 'onion',
      canonical_name: '小葱',
      status: 'optional_missing',
    },
  ],
}
