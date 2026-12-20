import { useState } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type {
  AgentAction,
  ConfirmNewIngredientRequest,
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

interface InventoryActionPlan {
  inventoryItems: InventoryItemInput[]
  newIngredients: ConfirmNewIngredientRequest[]
  error: string | null
  totalCount: number
}

function buildInventoryPlan(result: IngredientParseResult): InventoryActionPlan {
  if (result.items.length === 0) {
    return {
      inventoryItems: [],
      newIngredients: [],
      error: '没有可以保存的食材。',
      totalCount: 0,
    }
  }
  const seen = new Set<string>()
  const seenNewNames = new Set<string>()
  const inventoryItems: InventoryItemInput[] = []
  const newIngredients: ConfirmNewIngredientRequest[] = []
  for (const item of result.items) {
    if (item.status === 'recognized' && item.ingredient_id) {
      if (seen.has(item.ingredient_id)) {
        return {
          inventoryItems: [],
          newIngredients: [],
          error: '候选中包含重复的标准食材，请到库存页面确认。',
          totalCount: 0,
        }
      }
      seen.add(item.ingredient_id)
      if (item.quantity_status === 'known') {
        if (!item.unit || !item.quantity || !QUANTITY_PATTERN.test(item.quantity)) {
          return {
            inventoryItems: [],
            newIngredients: [],
            error: '候选中存在数量或单位不完整的食材，请到库存页面确认。',
            totalCount: 0,
          }
        }
      }
      inventoryItems.push({
        ingredient_id: item.ingredient_id,
        quantity: item.quantity_status === 'known' ? item.quantity : null,
        unit: item.quantity_status === 'known' ? item.unit : null,
        quantity_status: item.quantity_status,
        expiry_date: null,
      })
      continue
    }
    const proposal = item.proposed_new_ingredient
    if (proposal) {
      if (seenNewNames.has(proposal.canonical_name)) {
        return {
          inventoryItems: [],
          newIngredients: [],
          error: '候选中包含重复的新食材，请到库存页面确认。',
          totalCount: 0,
        }
      }
      seenNewNames.add(proposal.canonical_name)
      if (
        item.quantity_status === 'known' &&
        (!item.unit || !item.quantity || !QUANTITY_PATTERN.test(item.quantity))
      ) {
        return {
          inventoryItems: [],
          newIngredients: [],
          error: '候选中存在数量或单位不完整的新食材，请到库存页面确认。',
          totalCount: 0,
        }
      }
      newIngredients.push({
        canonical_name: proposal.canonical_name,
        category: proposal.category,
        default_unit: proposal.default_unit,
        aliases: proposal.aliases,
        quantity: item.quantity_status === 'known' ? item.quantity : null,
        unit: item.unit,
        quantity_status: item.quantity_status,
        expiry_date: null,
      })
      continue
    }
    if (item.status !== 'recognized' || !item.ingredient_id) {
      return {
        inventoryItems: [],
        newIngredients: [],
        error: '候选中包含待确认或无法识别的食材，请到库存页面逐项确认后再保存。',
        totalCount: 0,
      }
    }
  }
  return {
    inventoryItems,
    newIngredients,
    error: null,
    totalCount: inventoryItems.length + newIngredients.length,
  }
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
  const [savedCount, setSavedCount] = useState<number | null>(null)
  const [savedNewCount, setSavedNewCount] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const plan = buildInventoryPlan(action.payload)

  async function handleConfirm() {
    if (plan.error) {
      return
    }
    setSaving(true)
    setError(null)
    try {
      let count = 0
      if (plan.inventoryItems.length > 0) {
        await api.saveInventoryItems(token, plan.inventoryItems)
        count += plan.inventoryItems.length
      }
      for (const request of plan.newIngredients) {
        await api.confirmNewIngredient(token, request)
        count += 1
      }
      setSavedCount(count)
      setSavedNewCount(plan.newIngredients.length)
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
        助手只解析了这些项，不会自动写入。确认后，已识别项调用普通库存
        API；新食材会新建标准食材并保存到你的库存和确认种子库。保存会覆盖同食材的已有数量。
      </p>
      <ul className="agent-action-list">
        {action.payload.items.map((item, index) => {
          const proposal = item.proposed_new_ingredient
          return (
            <li key={`${item.raw_text}-${index}`}>
              <strong>{item.canonical_name ?? item.name}</strong>
              <span className="badge badge--role">
                {proposal ? '待确认新食材' : PARSE_STATUS_LABELS[item.status]}
              </span>
              <span className="helper-text">{formatParsedItem(item)}</span>
              {proposal && (
                <div className="helper-text">
                  种子库暂无此食材。AI 检索建议新建「{proposal.canonical_name}」：类别{' '}
                  {proposal.category ?? '未分类'}，默认单位 {proposal.default_unit ?? '未指定'}。
                  {proposal.verification === 'web_search'
                    ? `已联网检索 ${proposal.sources.length} 条来源。`
                    : '未检索到外部来源，仅为模型建议。'}
                  确认后同时加入标准食材库和你的库存。
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {plan.error && <p className="alert alert--warning">{plan.error}</p>}
      {error && (
        <p role="alert" className="alert alert--error">
          {error}
        </p>
      )}
      {savedCount !== null ? (
        <p role="status" className="alert alert--success">
          {savedNewCount > 0
            ? `已保存 ${savedCount} 项库存，其中 ${savedNewCount} 项新食材已加入标准食材种子库。`
            : `已保存 ${savedCount} 项库存。`}
        </p>
      ) : (
        <button
          type="button"
          className="button button--small"
          onClick={() => void handleConfirm()}
          disabled={Boolean(plan.error) || saving}
        >
          {saving
            ? '保存中…'
            : plan.newIngredients.length > 0 && !plan.error
              ? `确认保存 ${plan.totalCount} 项库存（含 ${plan.newIngredients.length} 项新食材）`
              : `确认保存 ${plan.totalCount} 项库存`}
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

function VideoSearchActionsCard({
  actions,
  onAskVideoTutorial,
  disabled,
}: {
  actions: ShowVideoSearchAction[]
  onAskVideoTutorial: (promptText: string) => void
  disabled?: boolean
}) {
  return (
    <section className="agent-action-card" aria-label="视频教程建议">
      <h4>视频教程</h4>
      <p className="helper-text">
        为每道推荐菜都提供视频教程入口；需要的话点击对应按钮，助手才会继续查找真实教学视频，链接会显示在来源中。
      </p>
      <ul className="agent-action-list">
        {actions.map((action, index) => {
          const recipeName = action.payload.q?.trim()
          const requestText = recipeName
            ? `请提供「${recipeName}」的视频教程。`
            : `请提供菜谱 ${action.payload.recipe_id ?? ''} 的视频教程。`
          return (
            <li key={`${action.payload.recipe_id ?? recipeName ?? 'video'}-${index}`}>
              <p>
                {recipeName
                  ? `菜名：${recipeName}`
                  : `菜谱 ID：${action.payload.recipe_id ?? '未知'}`}
              </p>
              <button
                type="button"
                className="button button--small"
                onClick={() => onAskVideoTutorial(requestText)}
                disabled={disabled || (!recipeName && !action.payload.recipe_id)}
              >
                {recipeName ? `看「${recipeName}」的视频教程` : '看这道菜的视频教程'}
              </button>
            </li>
          )
        })}
      </ul>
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
  const videoActions = actions.filter(
    (action): action is ShowVideoSearchAction => action.type === 'show_video_search',
  )
  const otherActions = actions.filter((action) => action.type !== 'show_video_search')
  return (
    <div className="agent-actions">
      {otherActions.map((action, index) => {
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
        }
      })}
      {videoActions.length > 0 && (
        <VideoSearchActionsCard
          actions={videoActions}
          onAskVideoTutorial={onAskVideoTutorial}
          disabled={disabled}
        />
      )}
    </div>
  )
}
