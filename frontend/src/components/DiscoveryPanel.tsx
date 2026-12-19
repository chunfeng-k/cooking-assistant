import { useState } from 'react'
import type { FormEvent } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type { CookingApi, RecipeCandidate, RecipeDiscoveryResponse } from '../api/client'
import {
  EXTRACTION_STATUS_LABELS,
  SOURCE_TYPE_LABELS,
  VERIFICATION_STATUS_LABELS,
  formatDateTime,
} from '../recipeLabels'
import { RecipeDetailDialog } from './RecipeDetailDialog'

interface DiscoveryPanelProps {
  api: CookingApi
  token: string
  onUnauthorized: () => void
  onShopRecipe: (recipeId: string, recipeName: string) => void
}

function CandidateSource({ candidate }: { candidate: RecipeCandidate }) {
  return (
    <div className="source-meta">
      <p className="helper-text">
        来源引用：{candidate.source.reference ?? '无'} · 检索时间：
        {formatDateTime(candidate.source.retrieved_at)} · 提取状态：
        {EXTRACTION_STATUS_LABELS[candidate.source.extraction_status]}
      </p>
      {candidate.source.title && <p className="helper-text">网页标题：{candidate.source.title}</p>}
      {candidate.source.url && (
        <p className="helper-text">
          真实来源：
          <a href={candidate.source.url} target="_blank" rel="noopener noreferrer">
            {candidate.source.url}
          </a>
        </p>
      )}
    </div>
  )
}

export function DiscoveryPanel({ api, token, onUnauthorized, onShopRecipe }: DiscoveryPanelProps) {
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(5)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [response, setResponse] = useState<RecipeDiscoveryResponse | null>(null)
  const [detailId, setDetailId] = useState<string | null>(null)

  async function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    const normalized = query.trim()
    if (!normalized) {
      setError('请输入菜名或菜品描述。')
      return
    }
    setLoading(true)
    setResponse(null)
    setDetailId(null)
    try {
      const result = await api.discoverRecipes(token, { query: normalized, limit })
      setResponse(result)
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        onUnauthorized()
        return
      }
      setError(getErrorMessage(caughtError))
    } finally {
      setLoading(false)
    }
  }

  return (
    <section className="panel-card" aria-labelledby="discovery-heading">
      <h2 id="discovery-heading">菜谱发现</h2>
      <p className="helper-text">
        优先查找标准菜谱；没有结果时再依次尝试 AI
        生成和网页检索。外部候选会标明来源与审核状态，不会自动成为已验证菜谱。
      </p>

      <form className="discovery-form" onSubmit={handleSearch}>
        <div className="field">
          <label htmlFor="discovery-query">菜名或描述</label>
          <input
            id="discovery-query"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="例如：糖醋排骨"
            maxLength={100}
          />
        </div>
        <div className="field">
          <label htmlFor="discovery-limit">返回数量</label>
          <select
            id="discovery-limit"
            value={limit}
            onChange={(event) => setLimit(Number(event.target.value))}
          >
            <option value={3}>3 道</option>
            <option value={5}>5 道</option>
            <option value={10}>10 道</option>
          </select>
        </div>
        <button type="submit" className="button" disabled={loading}>
          {loading ? '查找中…' : '查找菜谱'}
        </button>
      </form>

      {error && (
        <p role="alert" className="alert alert--error">
          {error}
        </p>
      )}
      {response?.degraded && (
        <p className="alert alert--warning" role="note">
          {response.message ?? '部分来源暂时不可用，当前结果可能不完整。'}
        </p>
      )}

      {response && (
        <div className="discovery-results" aria-live="polite">
          <h3>发现结果</h3>
          {response.candidates.length === 0 ? (
            <p className="empty-state">{response.message ?? '没有找到相关菜谱。'}</p>
          ) : (
            <ul className="recipe-list">
              {response.candidates.map((candidate, index) => (
                <li
                  className="recipe-card"
                  key={candidate.id ?? `pending-${candidate.name}-${index}`}
                >
                  <div className="recipe-card-header">
                    <div>
                      <h4>{candidate.name}</h4>
                      <div className="badge-row">
                        <span className="badge badge--source">
                          {SOURCE_TYPE_LABELS[candidate.source_type]}
                        </span>
                        <span
                          className={`badge badge--verification-${candidate.verification_status}`}
                        >
                          {VERIFICATION_STATUS_LABELS[candidate.verification_status]}
                        </span>
                        {candidate.id === null && (
                          <span className="badge badge--needs_review">未保存候选</span>
                        )}
                      </div>
                    </div>
                  </div>

                  {candidate.warning && (
                    <p className="alert alert--warning" role="note">
                      {candidate.warning}
                    </p>
                  )}
                  {candidate.pending_ingredients.length > 0 && (
                    <p className="helper-text">
                      待确认配料：{candidate.pending_ingredients.join('、')}
                    </p>
                  )}
                  <CandidateSource candidate={candidate} />

                  {candidate.id === null ? (
                    <p className="helper-text">
                      候选因存在未匹配配料未保存，无法查看详情或生成采购清单。
                    </p>
                  ) : (
                    <div className="recipe-actions">
                      <button
                        type="button"
                        className="button button--secondary button--small"
                        onClick={() => setDetailId(candidate.id ?? null)}
                      >
                        查看菜谱详情
                      </button>
                      <button
                        type="button"
                        className="button button--small"
                        onClick={() => onShopRecipe(candidate.id ?? '', candidate.name)}
                      >
                        生成采购清单
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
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
