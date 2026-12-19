import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type { CookingApi, RecipeMatchSummary, RecipeRecommendationRequest } from '../api/client'
import {
  MATCH_STATUS_LABELS,
  SOURCE_TYPE_LABELS,
  VERIFICATION_STATUS_LABELS,
} from '../recipeLabels'
import { RecipeDetailDialog } from './RecipeDetailDialog'
import { RecipeMatchDetails } from './RecipeMatchDetails'

interface RecommendationPanelProps {
  api: CookingApi
  token: string
  onUnauthorized: () => void
  onShopRecipe: (recipeId: string, recipeName: string) => void
}

const DEFAULT_LIMIT = 10

export function RecommendationPanel({
  api,
  token,
  onUnauthorized,
  onShopRecipe,
}: RecommendationPanelProps) {
  const [limit, setLimit] = useState(DEFAULT_LIMIT)
  const [maxCookingTime, setMaxCookingTime] = useState('')
  const [request, setRequest] = useState<RecipeRecommendationRequest>({ limit: DEFAULT_LIMIT })
  const [items, setItems] = useState<RecipeMatchSummary[]>([])
  const [degraded, setDegraded] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [detailId, setDetailId] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    void api
      .recommendRecipes(token, request)
      .then((response) => {
        if (!active) {
          return
        }
        setItems(response.items)
        setDegraded(response.degraded)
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
  }, [api, onUnauthorized, request, token])

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    const trimmedTime = maxCookingTime.trim()
    let maxMinutes: number | null = null
    if (trimmedTime !== '') {
      maxMinutes = Number(trimmedTime)
      if (!Number.isInteger(maxMinutes) || maxMinutes < 1) {
        setError('烹饪时间需为大于 0 的整数分钟。')
        return
      }
    }
    setLoading(true)
    setDegraded(false)
    setRequest({
      limit,
      preferences: maxMinutes === null ? null : { max_cooking_time_minutes: maxMinutes },
    })
  }

  return (
    <section className="panel-card" aria-labelledby="recommendation-heading">
      <div className="section-heading-row">
        <div>
          <h2 id="recommendation-heading">推荐菜谱</h2>
          <p className="helper-text">
            从已验证的标准菜谱中，根据当前库存给出可直接制作、可调整制作和需确认的结果。
          </p>
        </div>
      </div>

      <form className="recommendation-form" onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="recommendation-limit">返回数量</label>
          <select
            id="recommendation-limit"
            value={limit}
            onChange={(event) => setLimit(Number(event.target.value))}
          >
            <option value={5}>5 道</option>
            <option value={10}>10 道</option>
            <option value={20}>20 道</option>
            <option value={50}>50 道</option>
          </select>
        </div>
        <div className="field">
          <label htmlFor="recommendation-max-time">最长烹饪时间（分钟，可选）</label>
          <input
            id="recommendation-max-time"
            type="number"
            min={1}
            step={5}
            value={maxCookingTime}
            onChange={(event) => setMaxCookingTime(event.target.value)}
            placeholder="例如 30"
          />
        </div>
        <button type="submit" className="button" disabled={loading}>
          {loading ? '生成中…' : '获取推荐'}
        </button>
      </form>

      {error && (
        <p role="alert" className="alert alert--error">
          {error}
        </p>
      )}
      {degraded && (
        <p className="alert alert--warning" role="note">
          LLM 解释暂时不可用，当前显示确定性解释。
        </p>
      )}

      {loading && <p role="status">正在生成推荐…</p>}
      {!loading && !error && items.length === 0 && (
        <p className="empty-state">目前没有符合条件且已验证的菜谱。</p>
      )}

      {!loading && items.length > 0 && (
        <ul className="recipe-list">
          {items.map((item) => (
            <li className="recipe-card" key={item.id}>
              <div className="recipe-card-header">
                <div>
                  <h3>{item.name}</h3>
                  <div className="badge-row">
                    <span className={`badge badge--match-${item.match_status}`}>
                      {MATCH_STATUS_LABELS[item.match_status]}
                    </span>
                    <span className="badge badge--source">
                      {SOURCE_TYPE_LABELS[item.source_type]}
                    </span>
                    <span className={`badge badge--verification-${item.verification_status}`}>
                      {VERIFICATION_STATUS_LABELS[item.verification_status]}
                    </span>
                  </div>
                </div>
              </div>

              <p className="recipe-explanation">{item.explanation}</p>
              <p className="helper-text">
                已拥有 {item.matched_ingredients.length} · 缺少必需{' '}
                {item.missing_required_ingredients.length} · 缺少调味料{' '}
                {item.missing_seasonings.length} · 缺少可选{' '}
                {item.missing_optional_ingredients.length} · 需确认{' '}
                {item.needs_confirmation_ingredients.length} · 可替代{' '}
                {item.substitutable_ingredients.length}
              </p>

              <details className="match-details">
                <summary>查看匹配详情</summary>
                <RecipeMatchDetails summary={item} />
              </details>

              <div className="recipe-actions">
                <button
                  type="button"
                  className="button button--secondary button--small"
                  onClick={() => setDetailId(item.id)}
                >
                  查看菜谱详情
                </button>
                <button
                  type="button"
                  className="button button--small"
                  onClick={() => onShopRecipe(item.id, item.name)}
                >
                  生成采购清单
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {detailId && (
        <RecipeDetailDialog
          key={detailId}
          api={api}
          token={token}
          recipeId={detailId}
          onClose={() => setDetailId(null)}
          onUnauthorized={onUnauthorized}
          onShopRecipe={onShopRecipe}
        />
      )}
    </section>
  )
}
