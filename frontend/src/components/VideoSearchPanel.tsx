import { useState } from 'react'
import type { FormEvent } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type { CookingApi, VideoSearchItem, VideoSearchResponse } from '../api/client'

interface VideoSearchPanelProps {
  api: CookingApi
  token: string
  onUnauthorized: () => void
}

const PROVIDER_LABELS: Record<string, string> = {
  bilibili: 'Bilibili',
}

function providerLabel(provider: string): string {
  return PROVIDER_LABELS[provider] ?? provider
}

function formatPublishedAt(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value
  }
  return date.toLocaleString('zh-CN', {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

function VideoResultCard({ item }: { item: VideoSearchItem }) {
  const isVideo = item.result_kind === 'video'
  const platform = providerLabel(item.provider)
  return (
    <li
      className={`video-card ${item.thumbnail_url ? 'video-card--thumbnail' : ''} ${
        isVideo ? '' : 'video-card--search'
      }`}
    >
      {item.thumbnail_url && (
        <img
          className="video-thumbnail"
          src={item.thumbnail_url}
          alt={`${item.title} 封面`}
          loading="lazy"
          referrerPolicy="no-referrer"
        />
      )}
      <div className="video-body">
        <div className="badge-row">
          <span className={`badge ${isVideo ? 'badge--video' : 'badge--search-page'}`}>
            {isVideo ? '具体视频' : '平台搜索页'}
          </span>
          <span className="badge badge--provider">{platform}</span>
        </div>
        <h3>{item.title}</h3>
        {item.channel_title && <p className="helper-text">频道：{item.channel_title}</p>}
        {item.published_at && (
          <p className="helper-text">发布时间：{formatPublishedAt(item.published_at)}</p>
        )}
        <p className="video-url">{item.url}</p>
        <a
          className="button button--secondary button--small"
          href={item.url}
          target="_blank"
          rel="noopener noreferrer"
        >
          {isVideo ? `打开 ${platform} 视频` : `打开 ${platform} 搜索页`}
        </a>
      </div>
    </li>
  )
}

export function VideoSearchPanel({ api, token, onUnauthorized }: VideoSearchPanelProps) {
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(5)
  const [searching, setSearching] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [response, setResponse] = useState<VideoSearchResponse | null>(null)

  async function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setResponse(null)
    const normalized = query.trim()
    if (!normalized) {
      setError('请输入菜名或视频关键词。')
      return
    }

    setSearching(true)
    try {
      const result = await api.searchVideos(token, normalized, limit)
      setResponse(result)
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        onUnauthorized()
        return
      }
      setError(getErrorMessage(caughtError))
    } finally {
      setSearching(false)
    }
  }

  return (
    <section className="panel-card" aria-labelledby="video-search-heading">
      <h2 id="video-search-heading">视频教程搜索</h2>
      <p className="helper-text">
        搜索会通过配置好的 Provider 查找 Bilibili 视频。只有 Provider
        返回的结果会显示为具体视频；无法获得视频时只提供官方搜索页入口。
      </p>

      <form className="video-search-form" onSubmit={handleSearch}>
        <div className="field">
          <label htmlFor="video-query">搜索关键词</label>
          <input
            id="video-query"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="例如：番茄炒蛋 做法"
            maxLength={100}
          />
        </div>
        <div className="field">
          <label htmlFor="video-limit">返回数量</label>
          <select
            id="video-limit"
            value={limit}
            onChange={(event) => setLimit(Number(event.target.value))}
          >
            <option value={5}>5 条</option>
            <option value={10}>10 条</option>
            <option value={20}>20 条</option>
          </select>
        </div>
        <button type="submit" className="button" disabled={searching}>
          {searching ? '搜索中…' : '搜索视频'}
        </button>
      </form>

      {error && (
        <p role="alert" className="alert alert--error">
          {error}
        </p>
      )}

      {response && (
        <div className="video-results" aria-labelledby="video-results-heading">
          <h3 id="video-results-heading">搜索结果</h3>
          {response.mode === 'platform_search' && (
            <div className="platform-fallback" role="note">
              <strong>未获得具体视频，已回退到平台搜索页</strong>
              <p>{response.message ?? '可以打开 Bilibili 官方搜索页继续查找。'}</p>
            </div>
          )}

          {response.items.length === 0 ? (
            <p className="empty-state">{response.message ?? '没有找到相关视频。'}</p>
          ) : (
            <ul className="video-list">
              {response.items.map((item, index) => (
                <VideoResultCard key={`${item.result_kind}-${item.url}-${index}`} item={item} />
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
