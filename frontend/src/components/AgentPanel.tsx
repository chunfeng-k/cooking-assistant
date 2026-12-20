import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type {
  AgentAction,
  AgentMessage,
  AgentMessageRole,
  AgentSource,
  CookingApi,
} from '../api/client'
import { AGENT_HISTORY_STORAGE_KEY } from '../config'
import { VERIFICATION_STATUS_LABELS, agentSourceLabel, formatDateTime } from '../recipeLabels'
import { AgentActionList } from './AgentActionCards'
import { RecipeDetailDialog } from './RecipeDetailDialog'

const MAX_HISTORY = 20

interface StoredAgentEntry {
  id: string
  role: AgentMessageRole
  content: string
  actions?: AgentAction[]
  sources?: AgentSource[]
  degraded?: boolean
}

interface AgentPanelProps {
  api: CookingApi
  token: string
  onUnauthorized: () => void
  onShopRecipe: (recipeId: string, recipeName: string, servings?: number) => void
  onInventorySaved?: () => void
  storage?: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
}

function createId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID()
  }
  return `${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function isStoredEntry(value: unknown): value is StoredAgentEntry {
  if (!isRecord(value)) {
    return false
  }
  if (
    typeof value.id !== 'string' ||
    (value.role !== 'user' && value.role !== 'assistant') ||
    typeof value.content !== 'string'
  ) {
    return false
  }
  if (value.actions !== undefined && !Array.isArray(value.actions)) {
    return false
  }
  if (value.sources !== undefined && !Array.isArray(value.sources)) {
    return false
  }
  return true
}

function loadHistory(storage: Pick<Storage, 'getItem'>): StoredAgentEntry[] {
  try {
    const raw = storage.getItem(AGENT_HISTORY_STORAGE_KEY)
    if (!raw) {
      return []
    }
    const parsed: unknown = JSON.parse(raw)
    if (!Array.isArray(parsed)) {
      return []
    }
    return parsed.filter(isStoredEntry).slice(-MAX_HISTORY)
  } catch {
    return []
  }
}

function saveHistory(storage: Pick<Storage, 'setItem'>, history: StoredAgentEntry[]): void {
  try {
    storage.setItem(AGENT_HISTORY_STORAGE_KEY, JSON.stringify(history.slice(-MAX_HISTORY)))
  } catch {
    // History is best-effort local state; a storage quota error must not break chat.
  }
}

function toAgentMessages(entries: StoredAgentEntry[]): AgentMessage[] {
  return entries.map((entry) => ({ role: entry.role, content: entry.content }))
}

function sourceLabel(source: AgentSource): string {
  return source.title ?? source.url ?? agentSourceLabel(source.source_type)
}

function AgentSources({ sources }: { sources: AgentSource[] }) {
  if (sources.length === 0) {
    return null
  }
  return (
    <section className="agent-sources" aria-label="助手来源">
      <h4>来源</h4>
      <ul>
        {sources.map((source, index) => (
          <li key={`${source.source_type}-${source.url ?? source.title ?? index}`}>
            <div className="agent-source-line">
              <span className="badge badge--source">{agentSourceLabel(source.source_type)}</span>
              {source.verification_status && (
                <span className={`badge badge--verification-${source.verification_status}`}>
                  {VERIFICATION_STATUS_LABELS[source.verification_status]}
                </span>
              )}
            </div>
            <strong>{sourceLabel(source)}</strong>
            {source.warning && <p className="helper-text">{source.warning}</p>}
            {source.retrieved_at && (
              <p className="helper-text">检索时间：{formatDateTime(source.retrieved_at)}</p>
            )}
            {source.url && (
              <a
                className="agent-source-url"
                href={source.url}
                target="_blank"
                rel="noopener noreferrer"
              >
                {source.url}
              </a>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}

export function AgentPanel({
  api,
  token,
  onUnauthorized,
  onShopRecipe,
  onInventorySaved,
  storage = window.localStorage,
}: AgentPanelProps) {
  const [history, setHistory] = useState<StoredAgentEntry[]>(() => loadHistory(storage))
  const [input, setInput] = useState('')
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [detailRecipeId, setDetailRecipeId] = useState<string | null>(null)

  useEffect(() => {
    saveHistory(storage, history)
  }, [history, storage])

  async function sendMessage(rawText: string, clearInput: boolean) {
    setError(null)
    if (sending) {
      return
    }
    const normalized = rawText.trim()
    if (!normalized) {
      setError('请输入想对助手说的话。')
      return
    }
    if (normalized.length > 4000) {
      setError('单条消息不能超过 4000 个字符。')
      return
    }

    setSending(true)
    const outgoing: AgentMessage[] = [
      ...toAgentMessages(history.slice(-(MAX_HISTORY - 1))),
      { role: 'user', content: normalized },
    ]
    try {
      const response = await api.askAgent(token, outgoing)
      const userEntry: StoredAgentEntry = {
        id: createId(),
        role: 'user',
        content: normalized,
      }
      const assistantEntry: StoredAgentEntry = {
        id: createId(),
        role: 'assistant',
        content: response.reply,
        actions: response.actions,
        sources: response.sources,
        degraded: response.degraded,
      }
      setHistory((current) => [...current, userEntry, assistantEntry].slice(-MAX_HISTORY))
      if (clearInput) {
        setInput('')
      }
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        onUnauthorized()
        return
      }
      setError(getErrorMessage(caughtError))
    } finally {
      setSending(false)
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void sendMessage(input, true)
  }

  function handleVideoTutorialRequest(promptText: string) {
    void sendMessage(promptText, false)
  }

  function handleClearHistory() {
    setHistory([])
    setError(null)
    setDetailRecipeId(null)
    storage.removeItem(AGENT_HISTORY_STORAGE_KEY)
  }

  function handleReplyEntry(entry: StoredAgentEntry, index: number) {
    return (
      <article
        className={`chat-message chat-message--${entry.role}`}
        key={entry.id || `${entry.role}-${index}`}
        aria-label={entry.role === 'user' ? '你的消息' : '助手回复'}
      >
        <p className="chat-role">{entry.role === 'user' ? '你' : '助手'}</p>
        <p className="chat-content">{entry.content}</p>
        {entry.role === 'assistant' && entry.degraded && (
          <p className="alert alert--warning" role="note">
            本次回复可能不完整，或部分工具/解释已降级。
          </p>
        )}
        {entry.role === 'assistant' && (entry.actions?.length ?? 0) > 0 && (
          <AgentActionList
            actions={entry.actions ?? []}
            api={api}
            token={token}
            onUnauthorized={onUnauthorized}
            onOpenRecipe={setDetailRecipeId}
            onShopRecipe={onShopRecipe}
            onAskVideoTutorial={handleVideoTutorialRequest}
            disabled={sending}
            onInventorySaved={onInventorySaved}
          />
        )}
        {entry.role === 'assistant' && (entry.sources?.length ?? 0) > 0 && (
          <AgentSources sources={entry.sources ?? []} />
        )}
      </article>
    )
  }

  return (
    <section className="panel-card" aria-labelledby="agent-heading">
      <div className="section-heading-row">
        <div>
          <h2 id="agent-heading">助手</h2>
          <p className="helper-text">
            用自然语言询问库存、推荐或视频教程。助手会根据当前库存推荐菜谱，并在推荐后主动询问是否想看教学视频；保存库存和创建采购清单仍需要你在界面上确认。
          </p>
        </div>
        <button
          type="button"
          className="button button--secondary button--small"
          onClick={handleClearHistory}
          disabled={history.length === 0 && !input}
        >
          清空本地对话
        </button>
      </div>

      <p className="helper-text">
        对话只保存在当前浏览器，最多保留最近 20 条消息。页面刷新或切换标签不会丢失本地历史。
      </p>

      {history.length === 0 ? (
        <div className="agent-empty">
          <p className="empty-state">可以从这些问题开始：</p>
          <div className="quick-prompts">
            <button
              type="button"
              className="button button--secondary button--small"
              onClick={() => setInput('我现在有哪些食材？')}
            >
              我有什么食材？
            </button>
            <button
              type="button"
              className="button button--secondary button--small"
              onClick={() => setInput('根据我的库存推荐几道菜。')}
            >
              根据库存推荐
            </button>
            <button
              type="button"
              className="button button--secondary button--small"
              onClick={() => setInput('帮我看看现在能做什么菜。')}
            >
              现在能做什么
            </button>
          </div>
        </div>
      ) : (
        <div className="chat-history" aria-live="polite">
          {history.map((entry, index) => handleReplyEntry(entry, index))}
        </div>
      )}

      {sending && (
        <p role="status" className="helper-text">
          助手思考中…
        </p>
      )}
      {error && (
        <p role="alert" className="alert alert--error">
          {error}
        </p>
      )}

      <form className="agent-form" onSubmit={handleSubmit}>
        <div className="field">
          <label htmlFor="agent-input">向助手提问</label>
          <textarea
            id="agent-input"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            maxLength={4000}
            rows={3}
            disabled={sending}
            placeholder="例如：根据我的库存推荐几道菜"
          />
        </div>
        <div className="form-actions">
          <button type="submit" className="button" disabled={sending}>
            {sending ? '思考中…' : '发送'}
          </button>
          <span className="helper-text">单条最多 4000 字；助手不会直接修改用户数据。</span>
        </div>
      </form>

      {detailRecipeId && (
        <RecipeDetailDialog
          key={detailRecipeId}
          api={api}
          token={token}
          recipeId={detailRecipeId}
          onClose={() => setDetailRecipeId(null)}
          onUnauthorized={onUnauthorized}
          onShopRecipe={(recipeId, recipeName) => onShopRecipe(recipeId, recipeName)}
        />
      )}
    </section>
  )
}
