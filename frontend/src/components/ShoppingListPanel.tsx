import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type { CookingApi, ShoppingList, ShoppingListItem, ShoppingListSummary } from '../api/client'
import {
  OPTIONAL_SUGGESTION_LABELS,
  ROLE_LABELS,
  SHOPPING_ITEM_STATUS_LABELS,
  SHOPPING_LIST_STATUS_LABELS,
  SHOPPING_REASON_LABELS,
  SOURCE_TYPE_LABELS,
  VERIFICATION_STATUS_LABELS,
  formatDateTime,
  formatQuantity,
} from '../recipeLabels'

export interface ShoppingTarget {
  id: string
  name: string
  servings?: number
}

interface ShoppingListPanelProps {
  api: CookingApi
  token: string
  onUnauthorized: () => void
  target: ShoppingTarget | null
  onClearTarget: () => void
}

function itemQuantityLabel(item: ShoppingListItem): string {
  if (item.required_quantity !== null) {
    return formatQuantity(item.required_quantity, item.unit)
  }
  return item.amount_text ?? '采购量需确认'
}

export function ShoppingListPanel({
  api,
  token,
  onUnauthorized,
  target,
  onClearTarget,
}: ShoppingListPanelProps) {
  const [lists, setLists] = useState<ShoppingListSummary[]>([])
  const [listsLoading, setListsLoading] = useState(true)
  const [listsError, setListsError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [servings, setServings] = useState(() => String(target?.servings ?? 2))
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [createNotice, setCreateNotice] = useState<string | null>(null)
  const [selectedList, setSelectedList] = useState<ShoppingList | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState<string | null>(null)
  const [togglingItemId, setTogglingItemId] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    void api
      .listShoppingLists(token)
      .then((response) => {
        if (!active) {
          return
        }
        setLists(response.items)
        setListsError(null)
        setListsLoading(false)
      })
      .catch((caughtError: unknown) => {
        if (!active) {
          return
        }
        if (isUnauthorized(caughtError)) {
          onUnauthorized()
          return
        }
        setListsError(getErrorMessage(caughtError))
        setListsLoading(false)
      })
    return () => {
      active = false
    }
  }, [api, onUnauthorized, reloadKey, token])

  async function openList(listId: string) {
    setDetailLoading(true)
    setDetailError(null)
    try {
      const response = await api.getShoppingList(token, listId)
      setSelectedList(response)
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        onUnauthorized()
        return
      }
      setDetailError(getErrorMessage(caughtError))
    } finally {
      setDetailLoading(false)
    }
  }

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!target) {
      return
    }
    setCreateError(null)
    setCreateNotice(null)
    const servingsNumber = Number(servings)
    if (!Number.isInteger(servingsNumber) || servingsNumber < 1 || servingsNumber > 20) {
      setCreateError('份数需为 1 到 20 的整数。')
      return
    }
    setCreating(true)
    try {
      const response = await api.createShoppingList(token, {
        recipe_id: target.id,
        servings: servingsNumber,
      })
      setSelectedList(response)
      setCreateNotice('采购清单已创建，可在下方查看并勾选购买状态。')
      onClearTarget()
      setListsLoading(true)
      setReloadKey((current) => current + 1)
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        onUnauthorized()
        return
      }
      setCreateError(getErrorMessage(caughtError))
    } finally {
      setCreating(false)
    }
  }

  async function handleTogglePurchased(listId: string, item: ShoppingListItem) {
    setTogglingItemId(item.id)
    setDetailError(null)
    try {
      const updated = await api.updateShoppingListItem(token, listId, item.id, !item.purchased)
      setSelectedList((current) =>
        current && current.id === listId
          ? {
              ...current,
              items: current.items.map((entry) => (entry.id === updated.id ? updated : entry)),
            }
          : current,
      )
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        onUnauthorized()
        return
      }
      setDetailError(getErrorMessage(caughtError))
    } finally {
      setTogglingItemId(null)
    }
  }

  return (
    <div className="shopping-layout">
      <section className="panel-card" aria-labelledby="shopping-create-heading">
        <h2 id="shopping-create-heading">创建采购清单</h2>
        <p className="helper-text">
          先在推荐或发现页面选择菜谱，再在这里确认份数并创建快照。勾选购买不会修改库存。
        </p>

        {target ? (
          <form className="shopping-create-form" onSubmit={handleCreate}>
            <p className="shopping-target">
              已选择菜谱：<strong>{target.name}</strong>
            </p>
            <div className="field">
              <label htmlFor="shopping-servings">制作份数</label>
              <input
                id="shopping-servings"
                type="number"
                min={1}
                max={20}
                value={servings}
                onChange={(event) => setServings(event.target.value)}
              />
            </div>
            <div className="form-actions">
              <button type="submit" className="button" disabled={creating}>
                {creating ? '创建中…' : '创建采购清单'}
              </button>
              <button
                type="button"
                className="button button--secondary"
                onClick={onClearTarget}
                disabled={creating}
              >
                取消选择
              </button>
            </div>
          </form>
        ) : (
          <p className="empty-state">还没有选择菜谱。请在“推荐”或“发现”页面点击“生成采购清单”。</p>
        )}

        {createError && (
          <p role="alert" className="alert alert--error">
            {createError}
          </p>
        )}
        {createNotice && (
          <p role="status" className="alert alert--success">
            {createNotice}
          </p>
        )}
      </section>

      <section className="panel-card" aria-labelledby="shopping-lists-heading">
        <div className="section-heading-row">
          <div>
            <h2 id="shopping-lists-heading">我的采购清单</h2>
            <p className="helper-text">保存创建时的菜谱、份数和食材快照。</p>
          </div>
          <button
            type="button"
            className="button button--secondary button--small"
            onClick={() => {
              setListsLoading(true)
              setListsError(null)
              setReloadKey((current) => current + 1)
            }}
            disabled={listsLoading}
          >
            {listsLoading ? '刷新中…' : '刷新'}
          </button>
        </div>

        {listsError && (
          <p role="alert" className="alert alert--error">
            {listsError}
          </p>
        )}
        {listsLoading && lists.length === 0 && <p role="status">正在加载采购清单…</p>}
        {!listsLoading && !listsError && lists.length === 0 && (
          <p className="empty-state">还没有采购清单。</p>
        )}

        {lists.length > 0 && (
          <ul className="shopping-summary-list">
            {lists.map((summary) => (
              <li className="shopping-summary" key={summary.id}>
                <div>
                  <strong>{summary.recipe_name}</strong>
                  <p className="helper-text">
                    {summary.source_servings} 份 · {summary.item_count} 项 · 创建于{' '}
                    {formatDateTime(summary.created_at)}
                  </p>
                </div>
                <div className="shopping-summary-side">
                  <span className={`badge badge--shopping-${summary.status}`}>
                    {SHOPPING_LIST_STATUS_LABELS[summary.status]}
                  </span>
                  <button
                    type="button"
                    className="button button--secondary button--small"
                    onClick={() => void openList(summary.id)}
                    disabled={detailLoading}
                  >
                    查看清单
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>

      {(detailLoading || detailError || selectedList) && (
        <section className="panel-card shopping-detail" aria-labelledby="shopping-detail-heading">
          <div className="section-heading-row">
            <h2 id="shopping-detail-heading">清单详情</h2>
            {selectedList && (
              <button
                type="button"
                className="button button--secondary button--small"
                onClick={() => setSelectedList(null)}
              >
                关闭详情
              </button>
            )}
          </div>

          {detailLoading && <p role="status">正在加载清单详情…</p>}
          {detailError && (
            <p role="alert" className="alert alert--error">
              {detailError}
            </p>
          )}

          {selectedList && !detailLoading && (
            <>
              <div className="badge-row">
                <span className="badge badge--shopping-active">
                  {SHOPPING_LIST_STATUS_LABELS[selectedList.status]}
                </span>
                <span className="badge badge--source">
                  {SOURCE_TYPE_LABELS[selectedList.source_type]}
                </span>
                <span className={`badge badge--verification-${selectedList.verification_status}`}>
                  {VERIFICATION_STATUS_LABELS[selectedList.verification_status]}
                </span>
              </div>
              <p className="helper-text">
                菜谱：{selectedList.recipe_name} · 份数：{selectedList.source_servings}
              </p>
              {selectedList.verification_status !== 'verified' && (
                <p className="alert alert--warning" role="note">
                  这张清单基于未审核菜谱，精确采购量需要确认后才能使用。
                </p>
              )}

              {selectedList.items.length === 0 ? (
                <p className="empty-state">这份清单没有需要采购的食材。</p>
              ) : (
                <ul className="shopping-item-list">
                  {selectedList.items.map((item) => (
                    <li
                      className={`shopping-item ${
                        item.purchased ? 'shopping-item--purchased' : ''
                      }`}
                      key={item.id}
                    >
                      <label className="checkbox shopping-item-check">
                        <input
                          type="checkbox"
                          checked={item.purchased}
                          onChange={() => void handleTogglePurchased(selectedList.id, item)}
                          disabled={togglingItemId === item.id}
                          aria-label={
                            item.purchased
                              ? `取消已购买 ${item.canonical_name}`
                              : `标记已购买 ${item.canonical_name}`
                          }
                        />
                        <span>
                          <strong>{item.canonical_name}</strong>
                        </span>
                      </label>
                      <div className="shopping-item-meta">
                        <span className="badge badge--role">{ROLE_LABELS[item.role]}</span>
                        <span className={`badge badge--shopping-item-${item.item_status}`}>
                          {SHOPPING_ITEM_STATUS_LABELS[item.item_status]}
                        </span>
                        <span className="helper-text">{itemQuantityLabel(item)}</span>
                      </div>
                      {item.reason && (
                        <p className="helper-text">原因：{SHOPPING_REASON_LABELS[item.reason]}</p>
                      )}
                    </li>
                  ))}
                </ul>
              )}

              {selectedList.optional_suggestions.length > 0 && (
                <div className="optional-suggestions">
                  <h3>可选建议</h3>
                  <ul>
                    {selectedList.optional_suggestions.map((suggestion) => (
                      <li key={suggestion.ingredient_id}>
                        {suggestion.canonical_name} ·{' '}
                        {OPTIONAL_SUGGESTION_LABELS[suggestion.status]}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <p className="helper-text">勾选只记录已购买状态，不会自动修改库存。</p>
            </>
          )}
        </section>
      )}
    </div>
  )
}
