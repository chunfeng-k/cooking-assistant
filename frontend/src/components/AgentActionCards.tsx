import { useState } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type {
  AgentAction,
  CookingApi,
  IngredientParseItem,
  IngredientParseResult,
  InventoryItemInput,
  ProposeInventorySaveAction,
  ProposeShoppingListAction,
  ShowRecipeCandidatesAction,
  ShowRecipeMatchAction,
  ShowVideoSearchAction,
} from '../api/client'
import {
  MATCH_STATUS_LABELS,
  SOURCE_TYPE_LABELS,
  VERIFICATION_STATUS_LABELS,
  formatQuantity,
} from '../recipeLabels'

interface ActionListProps {
  actions: AgentAction[]
  api: CookingApi
  token: string
  onUnauthorized: () => void
  onOpenRecipe: (recipeId: string) => void
  onShopRecipe: (recipeId: string, recipeName: string, servings?: number) => void
  onAskVideoTutorial: (promptText: string) => void
  disabled?: boolean
  onInventorySaved?: () => void
}

const PARSE_STATUS_LABELS = {
  recognized: '已识别',
  needs_review: '需确认',
  unrecognized: '无法识别',
} as const

const QUANTITY_PATTERN = /^\d+(?:\.\d+)?$/

function buildInventoryInputs(result: IngredientParseResult): {
  items: InventoryItemInput[]
  error: string | null
} {
  if (result.items.length === 0) {
    return { items: [], error: '没有可以保存的食材。' }
  }
  const seen = new Set<string>()
  const items: InventoryItemInput[] = []
  for (const item of result.items) {
    if (item.status !== 'recognized' || !item.ingredient_id) {
      return {
        items: [],
        error: '候选中包含待确认或无法识别的食材，请到库存页面逐项确认后再保存。',
      }
    }
    if (seen.has(item.ingredient_id)) {
      return { items: [], error: '候选中包含重复的标准食材，请到库存页面确认。' }
    }
    seen.add(item.ingredient_id)
    if (item.quantity_status === 'known') {
      if (!item.unit || !item.quantity || !QUANTITY_PATTERN.test(item.quantity)) {
        return { items: [], error: '候选中存在数量或单位不完整的食材，请到库存页面确认。' }
      }
    }
    items.push({
      ingredient_id: item.ingredient_id,
      quantity: item.quantity_status === 'known' ? item.quantity : null,
      unit: item.quantity_status === 'known' ? item.unit : null,
      quantity_status: item.quantity_status,
      expiry_date: null,
    })
  }
  return { items, error: null }
}

function formatParsedItem(item: IngredientParseItem): string {
  if (item.quantity_status === 'unknown') {
    return item.amount_text ?? '数量未知'
  }
  return formatQuantity(item.quantity, item.unit)
}

function InventorySaveActionCard({
  action,
  api,
  token,
  onUnauthorized,
  onInventorySaved,
}: {
  action: ProposeInventorySaveAction
  api: CookingApi
  token: string
  onUnauthorized: () => void
  onInventorySaved?: () => void
}) {
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const { items, error: buildError } = buildInventoryInputs(action.payload)

  async function handleConfirm() {
    if (buildError) {
      return
    }
    setSaving(true)
    setError(null)
    try {
      await api.saveInventoryItems(token, items)
      setSaved(true)
      onInventorySaved?.()
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        onUnauthorized()
        return
      }
      setError(getErrorMessage(caughtError))
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="agent-action-card" aria-label="库存保存建议">
      <h4>库存保存建议</h4>
      <p className="helper-text">
        助手只解析了这些项，不会自动写入。确认后会调用普通库存 API；保存会覆盖同食材的已有数量。
      </p>
      <ul className="agent-action-list">
        {action.payload.items.map((item, index) => (
          <li key={`${item.raw_text}-${index}`}>
            <strong>{item.canonical_name ?? item.name}</strong>
            <span className="badge badge--role">{PARSE_STATUS_LABELS[item.status]}</span>
            <span className="helper-text">{formatParsedItem(item)}</span>
          </li>
        ))}
      </ul>
      {buildError && <p className="alert alert--warning">{buildError}</p>}
      {error && (
        <p role="alert" className="alert alert--error">
          {error}
        </p>
      )}
      {saved ? (
        <p role="status" className="alert alert--success">
          已保存 {items.length} 项库存。
        </p>
      ) : (
        <button
          type="button"
          className="button button--small"
          onClick={() => void handleConfirm()}
          disabled={Boolean(buildError) || saving}
        >
          {saving ? '保存中…' : `确认保存 ${items.length} 项库存`}
        </button>
      )}
    </section>
  )
}

function CandidateActionCard({
  action,
  onOpenRecipe,
}: {
  action: ShowRecipeCandidatesAction
  onOpenRecipe: (recipeId: string) => void
}) {
  return (
    <section className="agent-action-card" aria-label="菜谱候选">
      <h4>菜谱候选</h4>
      <ul className="agent-action-list">
        {action.payload.candidates.map((candidate, index) => (
          <li key={candidate.id ?? `${candidate.name}-${index}`}>
            <div className="agent-candidate-line">
              <strong>{candidate.name}</strong>
              <span className="badge badge--source">
                {SOURCE_TYPE_LABELS[candidate.source_type]}
              </span>
              <span className={`badge badge--verification-${candidate.verification_status}`}>
                {VERIFICATION_STATUS_LABELS[candidate.verification_status]}
              </span>
            </div>
            {candidate.warning && <p className="helper-text">{candidate.warning}</p>}
            {candidate.id && (
              <button
                type="button"
                className="button button--secondary button--small"
                onClick={() => onOpenRecipe(candidate.id as string)}
              >
                查看菜谱详情
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

function RecipeMatchActionCard({
  action,
  onOpenRecipe,
}: {
  action: ShowRecipeMatchAction
  onOpenRecipe: (recipeId: string) => void
}) {
  return (
    <section className="agent-action-card" aria-label="菜谱匹配建议">
      <h4>查看菜谱匹配</h4>
      <p>
        {action.payload.name ?? '所选菜谱'}
        {action.payload.match_status && (
          <span className={`badge badge--match-${action.payload.match_status}`}>
            {MATCH_STATUS_LABELS[action.payload.match_status]}
          </span>
        )}
      </p>
      {action.payload.explanation && <p className="helper-text">{action.payload.explanation}</p>}
      <button
        type="button"
        className="button button--secondary button--small"
        onClick={() => onOpenRecipe(action.payload.recipe_id)}
      >
        查看菜谱详情与匹配
      </button>
    </section>
  )
}

function ShoppingListActionCard({
  action,
  onShopRecipe,
}: {
  action: ProposeShoppingListAction
  onShopRecipe: (recipeId: string, recipeName: string, servings?: number) => void
}) {
  const recipeName = action.payload.recipe_name ?? '所选菜谱'
  return (
    <section className="agent-action-card" aria-label="采购清单建议">
      <h4>采购清单建议</h4>
      <p>
        {recipeName} · {action.payload.servings} 份
      </p>
      <p className="helper-text">创建前仍需要在采购清单页确认菜谱和份数。</p>
      <button
        type="button"
        className="button button--small"
        onClick={() => onShopRecipe(action.payload.recipe_id, recipeName, action.payload.servings)}
      >
        去确认采购清单
      </button>
    </section>
  )
}

function VideoSearchActionCard({
  action,
  onAskVideoTutorial,
  disabled,
}: {
  action: ShowVideoSearchAction
  onAskVideoTutorial: (promptText: string) => void
  disabled?: boolean
}) {
  const recipeName = action.payload.q?.trim()
  const requestText = recipeName
    ? `请提供「${recipeName}」的视频教程。`
    : `请提供菜谱 ${action.payload.recipe_id ?? ''} 的视频教程。`
  return (
    <section className="agent-action-card" aria-label="视频教程建议">
      <h4>视频教程</h4>
      <p>{recipeName ? `菜名：${recipeName}` : `菜谱 ID：${action.payload.recipe_id ?? '未知'}`}</p>
      <p className="helper-text">
        需要的话可以由助手继续查找真实教学视频；只有你确认后才会调用视频工具，链接会显示在来源中。
      </p>
      <button
        type="button"
        className="button button--small"
        onClick={() => onAskVideoTutorial(requestText)}
        disabled={disabled || (!recipeName && !action.payload.recipe_id)}
      >
        {recipeName ? `看「${recipeName}」的视频教程` : '看这道菜的视频教程'}
      </button>
    </section>
  )
}

export function AgentActionList({
  actions,
  api,
  token,
  onUnauthorized,
  onOpenRecipe,
  onShopRecipe,
  onAskVideoTutorial,
  disabled,
  onInventorySaved,
}: ActionListProps) {
  if (actions.length === 0) {
    return null
  }
  return (
    <div className="agent-actions">
      {actions.map((action, index) => {
        switch (action.type) {
          case 'propose_inventory_save':
            return (
              <InventorySaveActionCard
                key={`inventory-${index}`}
                action={action}
                api={api}
                token={token}
                onUnauthorized={onUnauthorized}
                onInventorySaved={onInventorySaved}
              />
            )
          case 'show_recipe_candidates':
            return (
              <CandidateActionCard
                key={`candidates-${index}`}
                action={action}
                onOpenRecipe={onOpenRecipe}
              />
            )
          case 'show_recipe_match':
            return (
              <RecipeMatchActionCard
                key={`match-${index}`}
                action={action}
                onOpenRecipe={onOpenRecipe}
              />
            )
          case 'propose_shopping_list':
            return (
              <ShoppingListActionCard
                key={`shopping-${index}`}
                action={action}
                onShopRecipe={onShopRecipe}
              />
            )
          case 'show_video_search':
            return (
              <VideoSearchActionCard
                key={`video-${index}`}
                action={action}
                onAskVideoTutorial={onAskVideoTutorial}
                disabled={disabled}
              />
            )
        }
      })}
    </div>
  )
}
