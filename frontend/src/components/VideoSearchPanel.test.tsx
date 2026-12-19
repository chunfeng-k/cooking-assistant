import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { ApiRequestError } from '../api/client'
import type { CookingApi, VideoSearchResponse } from '../api/client'
import { createTestApi } from '../test/fakeApi'
import { VideoSearchPanel } from './VideoSearchPanel'

const videoResponse: VideoSearchResponse = {
  mode: 'provider_results',
  provider: 'bilibili',
  message: null,
  items: [
    {
      result_kind: 'video',
      provider: 'bilibili',
      external_id: 'BV1test',
      title: '番茄炒蛋教程',
      url: 'https://www.bilibili.com/video/BV1test',
      thumbnail_url: 'https://example.test/cover.jpg',
      channel_title: '美食频道',
      published_at: '2026-12-18T10:00:00Z',
    },
  ],
}

function renderPanel(searchVideos: CookingApi['searchVideos']) {
  const api = createTestApi({ searchVideos })
  render(<VideoSearchPanel api={api} token="token" onUnauthorized={vi.fn()} />)
  fireEvent.change(screen.getByLabelText('搜索关键词'), { target: { value: '番茄炒蛋' } })
  return api
}

describe('VideoSearchPanel', () => {
  it('shows provider video metadata and a safe external link', async () => {
    const searchVideos = vi.fn<CookingApi['searchVideos']>(async () => videoResponse)
    renderPanel(searchVideos)

    fireEvent.click(screen.getByRole('button', { name: '搜索视频' }))

    await waitFor(() => {
      expect(searchVideos).toHaveBeenCalledWith('token', '番茄炒蛋', 5)
    })
    expect(await screen.findByRole('heading', { name: '搜索结果' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '番茄炒蛋教程' })).toBeInTheDocument()
    expect(screen.getByText('具体视频')).toBeInTheDocument()
    expect(screen.getByText('Bilibili')).toBeInTheDocument()
    expect(screen.getByText('频道：美食频道')).toBeInTheDocument()
    expect(screen.getByText('https://www.bilibili.com/video/BV1test')).toBeInTheDocument()
    expect(screen.getByRole('img', { name: '番茄炒蛋教程 封面' })).toBeInTheDocument()

    const link = screen.getByRole('link', { name: '打开 Bilibili 视频' })
    expect(link).toHaveAttribute('href', 'https://www.bilibili.com/video/BV1test')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('labels the official search-page fallback distinctly from concrete videos', async () => {
    const fallbackResponse: VideoSearchResponse = {
      mode: 'platform_search',
      provider: 'bilibili',
      message: '视频搜索暂不可用，已提供平台搜索入口。',
      items: [
        {
          result_kind: 'search_page',
          provider: 'bilibili',
          external_id: null,
          title: '在哔哩哔哩搜索“番茄炒蛋”',
          url: 'https://search.bilibili.com/all?keyword=%E7%95%AA%E8%8C%84%E7%82%92%E8%9B%8B',
          thumbnail_url: null,
          channel_title: null,
          published_at: null,
        },
      ],
    }
    const searchVideos = vi.fn<CookingApi['searchVideos']>(async () => fallbackResponse)
    renderPanel(searchVideos)

    fireEvent.click(screen.getByRole('button', { name: '搜索视频' }))

    expect(await screen.findByText('未获得具体视频，已回退到平台搜索页')).toBeInTheDocument()
    expect(screen.getByText('视频搜索暂不可用，已提供平台搜索入口。')).toBeInTheDocument()
    expect(screen.getByText('平台搜索页')).toBeInTheDocument()
    expect(screen.queryByText('具体视频')).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: '打开 Bilibili 视频' })).not.toBeInTheDocument()

    const link = screen.getByRole('link', { name: '打开 Bilibili 搜索页' })
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('shows an explicit failure message when the video provider request fails', async () => {
    const searchVideos = vi.fn<CookingApi['searchVideos']>(async () => {
      throw new ApiRequestError(429, 'RATE_LIMITED', '请求过于频繁，请稍后重试。')
    })
    renderPanel(searchVideos)

    fireEvent.click(screen.getByRole('button', { name: '搜索视频' }))

    expect(await screen.findByText('请求过于频繁，请稍后重试。')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: '搜索结果' })).not.toBeInTheDocument()
  })

  it('requires a keyword before calling the API', async () => {
    const searchVideos = vi.fn<CookingApi['searchVideos']>(async () => videoResponse)
    const api = createTestApi({ searchVideos })
    render(<VideoSearchPanel api={api} token="token" onUnauthorized={vi.fn()} />)

    fireEvent.click(screen.getByRole('button', { name: '搜索视频' }))

    expect(await screen.findByText('请输入菜名或视频关键词。')).toBeInTheDocument()
    expect(searchVideos).not.toHaveBeenCalled()
  })
})
