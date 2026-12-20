import type {
  ExtractionStatus,
  IngredientRole,
  OptionalSuggestionStatus,
  RecipeMatchItemStatus,
  RecipeMatchStatus,
  ShoppingListItemStatus,
  ShoppingListReason,
  ShoppingListStatus,
  SourceType,
  Unit,
  VerificationStatus,
} from './api/client'

export const UNIT_LABELS: Record<Unit, string> = {
  g: '克 (g)',
  kg: '千克 (kg)',
  ml: '毫升 (ml)',
  l: '升 (l)',
  piece: '个/件 (piece)',
}

export const SOURCE_TYPE_LABELS: Record<SourceType, string> = {
  curated: '标准菜谱',
  llm_generated: 'AI 生成',
  web_retrieved: '网页检索',
}

export const AGENT_SOURCE_LABELS: Record<string, string> = {
  ...SOURCE_TYPE_LABELS,
  bilibili: 'Bilibili 视频',
  bilibili_search_page: 'Bilibili 搜索页',
}

export function agentSourceLabel(sourceType: string): string {
  return AGENT_SOURCE_LABELS[sourceType] ?? sourceType
}

export const VERIFICATION_STATUS_LABELS: Record<VerificationStatus, string> = {
  draft: '草稿',
  reviewed: '已审核',
  verified: '已验证',
}

export const MATCH_STATUS_LABELS: Record<RecipeMatchStatus, string> = {
  ready: '可直接制作',
  adaptable: '可调整制作',
  needs_confirmation: '需确认',
  missing_required: '缺少必需食材',
}

export const MATCH_ITEM_STATUS_LABELS: Record<RecipeMatchItemStatus, string> = {
  enough: '充足',
  insufficient: '不足',
  missing: '缺失',
  needs_confirmation: '需确认',
}

export const ROLE_LABELS: Record<IngredientRole, string> = {
  required: '必需',
  optional: '可选',
  seasoning: '调味料',
}

export const EXTRACTION_STATUS_LABELS: Record<ExtractionStatus, string> = {
  not_applicable: '不适用',
  extracted: '已提取',
  partial: '部分提取',
  failed: '提取失败',
}

export const SHOPPING_LIST_STATUS_LABELS: Record<ShoppingListStatus, string> = {
  active: '进行中',
  completed: '已完成',
}

export const SHOPPING_ITEM_STATUS_LABELS: Record<ShoppingListItemStatus, string> = {
  to_buy: '待购买',
  needs_confirmation: '需确认',
}

export const SHOPPING_REASON_LABELS: Record<ShoppingListReason, string> = {
  inventory_quantity_unknown: '库存数量未知',
  unit_incompatible: '单位不兼容',
  recipe_quantity_unknown: '菜谱用量未知',
  recipe_unverified: '菜谱未审核',
  servings_unknown: '菜谱份数未知',
}

export const OPTIONAL_SUGGESTION_LABELS: Record<OptionalSuggestionStatus, string> = {
  optional_missing: '可选食材缺失',
  optional_needs_confirmation: '可选食材需确认',
}

export function formatQuantity(quantity: string | null, unit: Unit | null): string {
  if (quantity === null) {
    return '数量未知'
  }
  return unit ? `${quantity} ${UNIT_LABELS[unit]}` : quantity
}

export function formatDateTime(value: string | null): string {
  if (!value) {
    return '未知'
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return date.toLocaleString('zh-CN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}
