import { useState } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type { CookingApi, SubstitutionSuggestion } from '../api/client'
import { formatQuantity } from '../recipeLabels'

interface SubstitutionSuggestionsPanelProps {
  api: CookingApi
  token: string
  recipeId: string
  missingRequiredCount: number
  onUnauthorized: () => void
  onAdopted: () => Promise<void> | void
}

function suggestionKey(suggestion: SubstitutionSuggestion): string {
  return `${suggestion.missing_ingredient_id}:${suggestion.substitute_ingredient_id}`
}

export function SubstitutionSuggestionsPanel({
  api,
  token,
  recipeId,
  missingRequiredCount,
  onUnauthorized,
  onAdopted,
}: SubstitutionSuggestionsPanelProps) {
  const [suggestions, setSuggestions] = useState<SubstitutionSuggestion[] | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [degraded, setDegraded] = useState(false)
  const [loading, setLoading] = useState(false)
  const [adoptingKey, setAdoptingKey] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  if (missingRequiredCount === 0) {
    return null
  }

  async function handleSuggest() {
    setLoading(true)
    setError(null)
    setNotice(null)
    setMessage(null)
    setDegraded(false)
    try {
      const response = await api.suggestIngredientSubstitutions(token, recipeId)
      setSuggestions(response.suggestions)
      setMessage(response.message)
      setDegraded(response.degraded)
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

  async function handleAdopt(suggestion: SubstitutionSuggestion) {
    const key = suggestionKey(suggestion)
    setAdoptingKey(key)
    setError(null)
    setNotice(null)
    try {
      const adopted = await api.adoptIngredientSubstitution(token, {
        ingredient_id: suggestion.missing_ingredient_id,
        substitute_ingredient_id: suggestion.substitute_ingredient_id,
        note: suggestion.reason,
      })
      setSuggestions((current) =>
        current ? current.filter((item) => suggestionKey(item) !== key) : current,
      )
      setNotice(
        `已采纳：${adopted.ingredient_name} 可用 ${adopted.substitute_ingredient_name} 替代。规则已加入种子库并立即用于匹配。`,
      )
      try {
        await onAdopted()
      } catch (refreshError) {
        if (isUnauthorized(refreshError)) {
          onUnauthorized()
          return
        }
        setError(`规则已保存，但刷新匹配失败：${getErrorMessage(refreshError)}`)
      }
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        onUnauthorized()
        return
      }
      setError(getErrorMessage(caughtError))
    } finally {
      setAdoptingKey(null)
    }
  }

  return (
    <section
      className="substitution-suggestions"
      aria-labelledby={`substitution-suggestions-${recipeId}`}
    >
      <h4 id={`substitution-suggestions-${recipeId}`}>AI 替代建议</h4>
      <p className="helper-text">
        缺少必需食材时，可以让 DeepSeek
        结合当前库存思考替代品。模型建议仅供参考；只有点击“采纳并加入种子库”后，这条规则才会保存并用于后续匹配。
      </p>
      <button
        type="button"
        className="button button--secondary button--small"
        onClick={() => void handleSuggest()}
        disabled={loading || adoptingKey !== null}
      >
        {loading ? '模型正在思考…' : suggestions ? '重新让 AI 想想替代方案' : '让 AI 想想替代方案'}
      </button>
      {message && (
        <p className="helper-text" role="status">
          {message}
        </p>
      )}
      {degraded && (
        <p className="alert alert--warning" role="note">
          AI 替代建议暂时不可用，确定性匹配结果仍可正常使用。
        </p>
      )}
      {error && (
        <p role="alert" className="alert alert--error">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="alert alert--success">
          {notice}
        </p>
      )}
      {suggestions && suggestions.length > 0 && (
        <ul className="substitution-suggestion-list">
          {suggestions.map((suggestion) => {
            const key = suggestionKey(suggestion)
            const missingUsage =
              suggestion.required_quantity !== null
                ? formatQuantity(suggestion.required_quantity, suggestion.unit)
                : (suggestion.amount_text ?? '用量未知')
            return (
              <li className="substitution-suggestion-card" key={key}>
                <div className="substitution-pair">
                  <span className="badge badge--role">缺失</span>
                  <strong>{suggestion.missing_ingredient_name}</strong>
                  <span aria-hidden="true">←</span>
                  <span className="badge badge--role">库存替代</span>
                  <strong>{suggestion.substitute_ingredient_name}</strong>
                </div>
                <p className="helper-text">
                  需要 {missingUsage} · 替代品库存{' '}
                  {formatQuantity(suggestion.inventory_quantity, suggestion.inventory_unit)} ·
                  模型置信度 {Math.round(suggestion.confidence * 100)}%
                </p>
                <p>{suggestion.reason}</p>
                <button
                  type="button"
                  className="button button--small"
                  aria-label={`采纳 ${suggestion.missing_ingredient_name} 用 ${suggestion.substitute_ingredient_name} 替代`}
                  onClick={() => void handleAdopt(suggestion)}
                  disabled={adoptingKey !== null}
                >
                  {adoptingKey === key ? '正在采纳…' : '采纳并加入种子库'}
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
