import { useCallback, useEffect, useState } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type { CookingApi, RecipeDetailResponse, RecipeMatchResponse, Unit } from '../api/client'
import {
  EXTRACTION_STATUS_LABELS,
  MATCH_STATUS_LABELS,
  ROLE_LABELS,
  SOURCE_TYPE_LABELS,
  VERIFICATION_STATUS_LABELS,
  formatDateTime,
  formatQuantity,
} from '../recipeLabels'
import { RecipeMatchDetails } from './RecipeMatchDetails'
import { SubstitutionSuggestionsPanel } from './SubstitutionSuggestionsPanel'

interface RecipeDetailDialogProps {
  api: CookingApi
  token: string
  recipeId: string
  onClose: () => void
  onUnauthorized: () => void
  onShopRecipe?: (recipeId: string, recipeName: string) => void
}

function requirementText(quantity: string | null, unit: Unit | null, amountText: string | null) {
  if (quantity !== null) {
    return formatQuantity(quantity, unit)
  }
  return amountText ?? '用量未知'
}

export function RecipeDetailDialog({
  api,
  token,
  recipeId,
  onClose,
  onUnauthorized,
  onShopRecipe,
}: RecipeDetailDialogProps) {
  const [detail, setDetail] = useState<RecipeDetailResponse | null>(null)
  const [match, setMatch] = useState<RecipeMatchResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)

  const fetchDetail = useCallback(async () => {
    const [recipeDetail, recipeMatch] = await Promise.all([
      api.getRecipe(token, recipeId),
      api.matchRecipe(token, recipeId),
    ])
    return { recipeDetail, recipeMatch }
  }, [api, recipeId, token])

  const refreshMatch = useCallback(async () => {
    const updated = await api.matchRecipe(token, recipeId)
    setMatch(updated)
  }, [api, recipeId, token])

  useEffect(() => {
    let active = true
    void fetchDetail()
      .then((response) => {
        if (!active) {
          return
        }
        setDetail(response.recipeDetail)
        setMatch(response.recipeMatch)
        setError(null)
        setLoading(false)
      })
      .catch((caughtError: unknown) => {
        if (!active) {
          return
        }
        if (isUnauthorized(caughtError)) {
          onUnauthorized()
          return
        }
        setError(getErrorMessage(caughtError))
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [fetchDetail, onUnauthorized, reloadKey])

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        onClose()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose])

  function retry() {
    setLoading(true)
    setError(null)
    setReloadKey((current) => current + 1)
  }

  return (
    <div className="dialog-backdrop">
      <section
        className="dialog-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="recipe-detail-heading"
      >
        <div className="dialog-header">
          <div>
            <p className="eyebrow">菜谱详情</p>
            <h2 id="recipe-detail-heading">{detail?.name ?? '菜谱详情'}</h2>
          </div>
          <button
            type="button"
            className="button button--secondary button--small"
            onClick={onClose}
          >
            关闭
          </button>
        </div>

        {loading && <p role="status">正在加载菜谱详情…</p>}
        {!loading && error && (
          <>
            <p role="alert" className="alert alert--error">
              {error}
            </p>
            <button
              type="button"
              className="button button--secondary button--small"
              onClick={retry}
            >
              重试
            </button>
          </>
        )}

        {!loading && !error && detail && (
          <div className="recipe-detail">
            <div className="badge-row">
              <span className="badge badge--source">{SOURCE_TYPE_LABELS[detail.source_type]}</span>
              <span className={`badge badge--verification-${detail.verification_status}`}>
                {VERIFICATION_STATUS_LABELS[detail.verification_status]}
              </span>
              {detail.verification_status !== 'verified' && (
                <span className="badge badge--needs_review">需确认来源</span>
              )}
            </div>

            {detail.description && <p className="recipe-description">{detail.description}</p>}
            {detail.verification_status !== 'verified' && (
              <p className="alert alert--warning" role="note">
                该菜谱尚未完成人工审核，匹配和采购清单中的精确数量可能需要确认。
              </p>
            )}

            <dl className="detail-grid">
              <div>
                <dt>烹饪时间</dt>
                <dd>
                  {detail.cooking_time_minutes !== null
                    ? `${detail.cooking_time_minutes} 分钟`
                    : '未知'}
                </dd>
              </div>
              <div>
                <dt>份数</dt>
                <dd>{detail.servings !== null ? `${detail.servings} 份` : '未知'}</dd>
              </div>
              {detail.cuisine && (
                <div>
                  <dt>菜系</dt>
                  <dd>{detail.cuisine}</dd>
                </div>
              )}
              {detail.difficulty && (
                <div>
                  <dt>难度</dt>
                  <dd>{detail.difficulty}</dd>
                </div>
              )}
            </dl>

            {match && (
              <section className="detail-section">
                <h3>当前库存匹配</h3>
                <div className="badge-row">
                  <span className={`badge badge--match-${match.match_status}`}>
                    {MATCH_STATUS_LABELS[match.match_status]}
                  </span>
                  {match.degraded && <span className="badge badge--needs_review">解释已降级</span>}
                </div>
                <p className="recipe-explanation">{match.explanation}</p>
                {match.degraded && (
                  <p className="alert alert--warning" role="note">
                    LLM 解释暂时不可用，当前显示确定性解释。
                  </p>
                )}
                <RecipeMatchDetails summary={match} />
                {match.missing_required_ingredients.length > 0 && (
                  <SubstitutionSuggestionsPanel
                    key={recipeId}
                    api={api}
                    token={token}
                    recipeId={recipeId}
                    missingRequiredCount={match.missing_required_ingredients.length}
                    onUnauthorized={onUnauthorized}
                    onAdopted={refreshMatch}
                  />
                )}
              </section>
            )}

            <section className="detail-section">
              <h3>配料</h3>
              {detail.ingredients.length === 0 ? (
                <p className="helper-text">该菜谱暂无配料信息。</p>
              ) : (
                <ul className="detail-ingredient-list">
                  {detail.ingredients.map((ingredient, index) => (
                    <li key={`${ingredient.ingredient_id}-${index}`}>
                      <div className="match-item-main">
                        <strong>{ingredient.canonical_name}</strong>
                        <span className="badge badge--role">{ROLE_LABELS[ingredient.role]}</span>
                      </div>
                      <p className="helper-text">
                        {requirementText(
                          ingredient.quantity,
                          ingredient.unit,
                          ingredient.amount_text,
                        )}
                        {ingredient.notes ? ` · ${ingredient.notes}` : ''}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="detail-section">
              <h3>来源与审核</h3>
              <dl className="detail-grid">
                <div>
                  <dt>来源类型</dt>
                  <dd>{SOURCE_TYPE_LABELS[detail.source_type]}</dd>
                </div>
                <div>
                  <dt>来源引用</dt>
                  <dd>{detail.source.reference ?? '无'}</dd>
                </div>
                <div>
                  <dt>来源标题</dt>
                  <dd>{detail.source.title ?? '无'}</dd>
                </div>
                <div>
                  <dt>提取状态</dt>
                  <dd>{EXTRACTION_STATUS_LABELS[detail.source.extraction_status]}</dd>
                </div>
                <div>
                  <dt>检索时间</dt>
                  <dd>{formatDateTime(detail.source.retrieved_at)}</dd>
                </div>
                <div>
                  <dt>审核人</dt>
                  <dd>{detail.reviewed_by ?? '尚无人工审核记录'}</dd>
                </div>
                <div>
                  <dt>审核时间</dt>
                  <dd>{formatDateTime(detail.reviewed_at)}</dd>
                </div>
              </dl>
              {detail.source.url && (
                <p className="source-url">
                  来源：
                  <a href={detail.source.url} target="_blank" rel="noopener noreferrer">
                    {detail.source.url}
                  </a>
                </p>
              )}
            </section>

            {onShopRecipe && (
              <div className="detail-actions">
                <button
                  type="button"
                  className="button"
                  onClick={() => onShopRecipe(detail.id, detail.name)}
                >
                  生成采购清单
                </button>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  )
}
