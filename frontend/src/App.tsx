import { useCallback, useEffect, useRef, useState } from 'react'

import { cookingApi, getErrorMessage, isUnauthorized } from './api/client'
import type { CookingApi, SessionResponse } from './api/client'
import { AgentPanel } from './components/AgentPanel'
import { DiscoveryPanel } from './components/DiscoveryPanel'
import { InventoryPanel } from './components/InventoryPanel'
import { RecommendationPanel } from './components/RecommendationPanel'
import { ShoppingListPanel } from './components/ShoppingListPanel'
import type { ShoppingTarget } from './components/ShoppingListPanel'
import { VideoSearchPanel } from './components/VideoSearchPanel'
import { AGENT_HISTORY_STORAGE_KEY, SESSION_TOKEN_STORAGE_KEY } from './config'
import './App.css'

type SessionStatus = 'connecting' | 'ready' | 'error' | 'expired'
type Tab = 'inventory' | 'recommend' | 'discover' | 'shopping' | 'video' | 'assistant'
type SessionTokenStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>

interface AppProps {
  api?: CookingApi
  storage?: SessionTokenStorage
}

function App({ api = cookingApi, storage = window.localStorage }: AppProps = {}) {
  const [token, setToken] = useState<string | null>(() =>
    storage.getItem(SESSION_TOKEN_STORAGE_KEY),
  )
  const [sessionStatus, setSessionStatus] = useState<SessionStatus>(() =>
    token ? 'ready' : 'connecting',
  )
  const [sessionError, setSessionError] = useState<string | null>(null)
  const [activeTab, setActiveTab] = useState<Tab>('inventory')
  const [shoppingTarget, setShoppingTarget] = useState<ShoppingTarget | null>(null)
  const [inventoryRefreshKey, setInventoryRefreshKey] = useState(0)
  const [confirmReset, setConfirmReset] = useState(false)
  const [resetting, setResetting] = useState(false)
  const creatingSessionRef = useRef<Promise<SessionResponse> | null>(null)

  useEffect(() => {
    if (token || sessionStatus !== 'connecting') {
      return
    }
    let active = true
    if (!creatingSessionRef.current) {
      creatingSessionRef.current = api.createSession()
    }
    const pending = creatingSessionRef.current
    void pending
      .then((session) => {
        if (!active) {
          return
        }
        creatingSessionRef.current = null
        storage.setItem(SESSION_TOKEN_STORAGE_KEY, session.token)
        setToken(session.token)
        setSessionStatus('ready')
      })
      .catch((caughtError: unknown) => {
        if (!active) {
          return
        }
        creatingSessionRef.current = null
        setSessionError(getErrorMessage(caughtError))
        setSessionStatus('error')
      })
    return () => {
      active = false
    }
  }, [api, sessionStatus, storage, token])

  const handleUnauthorized = useCallback(() => {
    creatingSessionRef.current = null
    storage.removeItem(SESSION_TOKEN_STORAGE_KEY)
    setToken(null)
    setSessionStatus('expired')
    setSessionError('匿名会话已失效。原有库存和采购数据无法恢复，请重新建立会话。')
    setConfirmReset(false)
    setShoppingTarget(null)
    storage.removeItem(AGENT_HISTORY_STORAGE_KEY)
  }, [storage])

  const handleShopRecipe = useCallback(
    (recipeId: string, recipeName: string, servings?: number) => {
      if (!recipeId) {
        return
      }
      setShoppingTarget(
        servings === undefined
          ? { id: recipeId, name: recipeName }
          : { id: recipeId, name: recipeName, servings },
      )
      setActiveTab('shopping')
    },
    [],
  )

  const handleInventorySaved = useCallback(() => {
    setInventoryRefreshKey((current) => current + 1)
  }, [])

  function beginNewSession() {
    setSessionError(null)
    setConfirmReset(false)
    setSessionStatus('connecting')
  }

  async function handleResetSession() {
    if (!token) {
      return
    }
    setResetting(true)
    setSessionError(null)
    try {
      await api.deleteCurrentSession(token)
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        creatingSessionRef.current = null
        storage.removeItem(SESSION_TOKEN_STORAGE_KEY)
        setToken(null)
        setSessionStatus('expired')
        setSessionError('匿名会话已失效，请重新建立会话。')
        setConfirmReset(false)
      } else {
        setSessionError(getErrorMessage(caughtError))
      }
      setResetting(false)
      return
    }

    creatingSessionRef.current = null
    storage.removeItem(SESSION_TOKEN_STORAGE_KEY)
    setToken(null)
    setActiveTab('inventory')
    setShoppingTarget(null)
    storage.removeItem(AGENT_HISTORY_STORAGE_KEY)
    setConfirmReset(false)
    setSessionStatus('connecting')
    setResetting(false)
  }

  const sessionStatusLabel =
    sessionStatus === 'ready'
      ? '匿名会话已连接'
      : sessionStatus === 'connecting'
        ? '正在连接匿名会话…'
        : sessionStatus === 'expired'
          ? '匿名会话已失效'
          : '无法连接服务'

  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="brand">
          <p className="eyebrow">匿名模式 · 结构化操作优先</p>
          <h1>Cooking Assistant</h1>
          <p className="lede">
            管理现有食材，查看菜谱推荐与可确认的来源候选，生成采购清单，搜索 Bilibili
            视频，或直接向只读助手提问；外部来源会明确展示审核状态与降级信息。
          </p>
        </div>

        <div className="session-box">
          <span
            className={`session-status session-status--${sessionStatus}`}
            role="status"
            aria-live="polite"
          >
            <span className="status-dot" aria-hidden="true" />
            {sessionStatusLabel}
          </span>

          {sessionStatus === 'ready' && token && (
            <div className="session-actions">
              {confirmReset ? (
                <>
                  <span className="session-confirm-text">删除当前库存并重置？</span>
                  <button
                    type="button"
                    className="button button--danger button--small"
                    onClick={() => void handleResetSession()}
                    disabled={resetting}
                  >
                    {resetting ? '重置中…' : '确认重置'}
                  </button>
                  <button
                    type="button"
                    className="button button--secondary button--small"
                    onClick={() => {
                      setConfirmReset(false)
                      setSessionError(null)
                    }}
                    disabled={resetting}
                  >
                    取消
                  </button>
                </>
              ) : (
                <button
                  type="button"
                  className="button button--secondary button--small"
                  onClick={() => setConfirmReset(true)}
                >
                  重置会话
                </button>
              )}
            </div>
          )}
        </div>
      </header>

      {sessionError && sessionStatus === 'ready' && (
        <p role="alert" className="alert alert--error">
          {sessionError}
        </p>
      )}

      {sessionStatus === 'connecting' && (
        <section className="state-card" aria-live="polite">
          <h2>正在建立匿名会话…</h2>
          <p>首次使用会自动创建一个匿名会话；令牌只保存在当前浏览器。</p>
        </section>
      )}

      {sessionStatus === 'error' && (
        <section className="state-card" role="alert">
          <h2>无法连接后端服务</h2>
          <p>{sessionError ?? '请确认后端服务已启动。'}</p>
          <button type="button" className="button" onClick={beginNewSession}>
            重试连接
          </button>
        </section>
      )}

      {sessionStatus === 'expired' && (
        <section className="state-card" role="alert">
          <h2>匿名会话已失效</h2>
          <p>{sessionError ?? '匿名会话无效或已过期。'}</p>
          <p>原有库存和采购数据无法恢复，需要重新建立匿名会话。</p>
          <button type="button" className="button" onClick={beginNewSession}>
            重新建立匿名会话
          </button>
        </section>
      )}

      {sessionStatus === 'ready' && token && (
        <>
          <nav className="nav-tabs" role="tablist" aria-label="功能导航">
            <button
              type="button"
              role="tab"
              id="inventory-tab"
              aria-selected={activeTab === 'inventory'}
              aria-controls="inventory-panel"
              className={`nav-tab ${activeTab === 'inventory' ? 'nav-tab--active' : ''}`}
              onClick={() => setActiveTab('inventory')}
            >
              库存
            </button>
            <button
              type="button"
              role="tab"
              id="recommend-tab"
              aria-selected={activeTab === 'recommend'}
              aria-controls="recommend-panel"
              className={`nav-tab ${activeTab === 'recommend' ? 'nav-tab--active' : ''}`}
              onClick={() => setActiveTab('recommend')}
            >
              推荐
            </button>
            <button
              type="button"
              role="tab"
              id="discover-tab"
              aria-selected={activeTab === 'discover'}
              aria-controls="discover-panel"
              className={`nav-tab ${activeTab === 'discover' ? 'nav-tab--active' : ''}`}
              onClick={() => setActiveTab('discover')}
            >
              发现
            </button>
            <button
              type="button"
              role="tab"
              id="shopping-tab"
              aria-selected={activeTab === 'shopping'}
              aria-controls="shopping-panel"
              className={`nav-tab ${activeTab === 'shopping' ? 'nav-tab--active' : ''}`}
              onClick={() => setActiveTab('shopping')}
            >
              采购清单
            </button>
            <button
              type="button"
              role="tab"
              id="video-tab"
              aria-selected={activeTab === 'video'}
              aria-controls="video-panel"
              className={`nav-tab ${activeTab === 'video' ? 'nav-tab--active' : ''}`}
              onClick={() => setActiveTab('video')}
            >
              视频搜索
            </button>
            <button
              type="button"
              role="tab"
              id="assistant-tab"
              aria-selected={activeTab === 'assistant'}
              aria-controls="assistant-panel"
              className={`nav-tab ${activeTab === 'assistant' ? 'nav-tab--active' : ''}`}
              onClick={() => setActiveTab('assistant')}
            >
              助手
            </button>
          </nav>

          <main>
            <div
              id="inventory-panel"
              role="tabpanel"
              aria-labelledby="inventory-tab"
              hidden={activeTab !== 'inventory'}
            >
              <InventoryPanel
                api={api}
                token={token}
                onUnauthorized={handleUnauthorized}
                refreshKey={inventoryRefreshKey}
              />
            </div>
            <div
              id="recommend-panel"
              role="tabpanel"
              aria-labelledby="recommend-tab"
              hidden={activeTab !== 'recommend'}
            >
              {activeTab === 'recommend' && (
                <RecommendationPanel
                  api={api}
                  token={token}
                  onUnauthorized={handleUnauthorized}
                  onShopRecipe={handleShopRecipe}
                />
              )}
            </div>
            <div
              id="discover-panel"
              role="tabpanel"
              aria-labelledby="discover-tab"
              hidden={activeTab !== 'discover'}
            >
              {activeTab === 'discover' && (
                <DiscoveryPanel
                  api={api}
                  token={token}
                  onUnauthorized={handleUnauthorized}
                  onShopRecipe={handleShopRecipe}
                />
              )}
            </div>
            <div
              id="shopping-panel"
              role="tabpanel"
              aria-labelledby="shopping-tab"
              hidden={activeTab !== 'shopping'}
            >
              {activeTab === 'shopping' && (
                <ShoppingListPanel
                  api={api}
                  token={token}
                  onUnauthorized={handleUnauthorized}
                  target={shoppingTarget}
                  onClearTarget={() => setShoppingTarget(null)}
                />
              )}
            </div>
            <div
              id="video-panel"
              role="tabpanel"
              aria-labelledby="video-tab"
              hidden={activeTab !== 'video'}
            >
              <VideoSearchPanel api={api} token={token} onUnauthorized={handleUnauthorized} />
            </div>
            <div
              id="assistant-panel"
              role="tabpanel"
              aria-labelledby="assistant-tab"
              hidden={activeTab !== 'assistant'}
            >
              {activeTab === 'assistant' && (
                <AgentPanel
                  api={api}
                  token={token}
                  onUnauthorized={handleUnauthorized}
                  onShopRecipe={handleShopRecipe}
                  onInventorySaved={handleInventorySaved}
                  storage={storage}
                />
              )}
            </div>
          </main>
        </>
      )}

      <footer>
        <p>
          匿名令牌和助手对话仅保存在此浏览器，清除浏览器数据后将无法恢复原库存、采购清单、已保存的候选菜谱和本地对话。
        </p>
      </footer>
    </div>
  )
}

export default App
