import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { AgentResponse, CookingApi, IngredientParseResult } from '../api/client'
import { AGENT_HISTORY_STORAGE_KEY } from '../config'
import { createMemoryStorage, createTestApi } from '../test/fakeApi'
import { externalRecipeDetail, recipeMatchSummary } from '../test/recipeFixtures'
import { AgentPanel } from './AgentPanel'

const source = {
  source_type: 'web_retrieved',
  title: '网页来源',
  url: 'https://example.com/source',
  retrieved_at: '2026-12-20T00:00:00Z',
  warning: '网页检索/待确认',
  verification_status: 'draft' as const,
}

describe('AgentPanel', () => {
  it('sends history, shows sources and degradation, and persists local history', async () => {
    const askAgent = vi.fn<CookingApi['askAgent']>(async () => ({
      reply: '你还有鸡蛋。',
      actions: [],
      sources: [source],
      degraded: true,
    }))
    const api = createTestApi({ askAgent })
    const storage = createMemoryStorage()
    const view = render(
      <AgentPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={vi.fn()}
        storage={storage}
      />,
    )

    fireEvent.change(screen.getByLabelText('向助手提问'), {
      target: { value: '我有什么食材？' },
    })
    fireEvent.click(screen.getByRole('button', { name: '发送' }))

    await waitFor(() => {
      expect(askAgent).toHaveBeenCalledWith('token', [{ role: 'user', content: '我有什么食材？' }])
    })
    expect(await screen.findByText('你还有鸡蛋。')).toBeInTheDocument()
    expect(screen.getByText('本次回复可能不完整，或部分工具/解释已降级。')).toBeInTheDocument()
    expect(screen.getByText('网页来源')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'https://example.com/source' })).toBeInTheDocument()

    await waitFor(() => {
      const stored = JSON.parse(storage.getItem(AGENT_HISTORY_STORAGE_KEY) ?? '[]') as unknown[]
      expect(stored).toHaveLength(2)
    })

    view.unmount()
    render(
      <AgentPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={vi.fn()}
        storage={storage}
      />,
    )
    expect(await screen.findByText('你还有鸡蛋。')).toBeInTheDocument()
    expect(askAgent).toHaveBeenCalledTimes(1)
  })

  it('confirms inventory save and passes shopping suggestions with their servings', async () => {
    const parseResult: IngredientParseResult = {
      items: [
        {
          raw_text: '鸡蛋2个',
          ingredient_id: 'ingredient-1',
          name: '鸡蛋',
          canonical_name: '鸡蛋',
          quantity: '2',
          unit: 'piece',
          amount_text: null,
          quantity_status: 'known',
          status: 'recognized',
          candidates: [{ ingredient_id: 'ingredient-1', canonical_name: '鸡蛋' }],
          confidence: 0.98,
        },
      ],
      needs_review: false,
      message: null,
    }
    const response: AgentResponse = {
      reply: '我已经建议保存库存和创建采购清单。',
      actions: [
        { type: 'propose_inventory_save', payload: parseResult },
        {
          type: 'propose_shopping_list',
          payload: {
            recipe_id: 'recipe-1',
            servings: 4,
            recipe_name: '番茄炒蛋',
          },
        },
        { type: 'show_video_search', payload: { q: '鸡蛋', recipe_id: null } },
      ],
      sources: [],
      degraded: false,
    }
    const askAgent = vi.fn<CookingApi['askAgent']>(async () => response)
    const saveInventoryItems = vi.fn<CookingApi['saveInventoryItems']>(async () => ({
      items: [],
    }))
    const onShopRecipe = vi.fn()
    const onInventorySaved = vi.fn()
    const api = createTestApi({ askAgent, saveInventoryItems })

    render(
      <AgentPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={onShopRecipe}
        onInventorySaved={onInventorySaved}
        storage={createMemoryStorage()}
      />,
    )

    fireEvent.change(screen.getByLabelText('向助手提问'), {
      target: { value: '帮我添加鸡蛋，并准备番茄炒蛋的清单。' },
    })
    fireEvent.click(screen.getByRole('button', { name: '发送' }))

    expect(await screen.findByText('采购清单建议')).toBeInTheDocument()
    expect(screen.getByText('视频教程')).toBeInTheDocument()
    expect(screen.getByText('菜名：鸡蛋')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '确认保存 1 项库存' }))

    await waitFor(() => {
      expect(saveInventoryItems).toHaveBeenCalledWith('token', [
        {
          ingredient_id: 'ingredient-1',
          quantity: '2',
          unit: 'piece',
          quantity_status: 'known',
          expiry_date: null,
        },
      ])
    })
    expect(onInventorySaved).toHaveBeenCalled()
    expect(await screen.findByText('已保存 1 项库存。')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '去确认采购清单' }))
    expect(onShopRecipe).toHaveBeenCalledWith('recipe-1', '番茄炒蛋', 4)
  })

  it('creates a researched new ingredient only after confirming the inventory suggestion', async () => {
    const parseResult: IngredientParseResult = {
      items: [
        {
          raw_text: '腊肉',
          ingredient_id: null,
          name: '腊肉',
          canonical_name: null,
          quantity: '500',
          unit: 'g',
          amount_text: null,
          quantity_status: 'known',
          status: 'unrecognized',
          candidates: [],
          confidence: 0.1,
          proposed_new_ingredient: {
            canonical_name: '腊肉',
            category: '腌腊肉制品',
            default_unit: 'g',
            aliases: ['腊猪肉'],
            reason: '腊肉是常见腌腊肉制品。',
            confidence: 0.95,
            verification: 'web_search',
            sources: [
              {
                title: '腊肉百科',
                url: 'https://example.com/larou',
                retrieved_at: '2026-12-20T00:00:00Z',
              },
            ],
          },
        },
      ],
      needs_review: true,
      message: '发现新食材候选，请确认后才会加入种子库',
    }
    const askAgent = vi.fn<CookingApi['askAgent']>(async () => ({
      reply: '我需要你先确认是否新建腊肉并保存库存。',
      actions: [{ type: 'propose_inventory_save', payload: parseResult }],
      sources: [],
      degraded: false,
    }))
    const confirmNewIngredient = vi.fn<CookingApi['confirmNewIngredient']>(async () => ({
      ingredient_id: 'new-larou',
      canonical_name: '腊肉',
      category: '腌腊肉制品',
      default_unit: 'g',
      aliases: ['腊猪肉'],
    }))
    const saveInventoryItems = vi.fn<CookingApi['saveInventoryItems']>()
    const onInventorySaved = vi.fn()
    const api = createTestApi({ askAgent, confirmNewIngredient, saveInventoryItems })

    render(
      <AgentPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={vi.fn()}
        onInventorySaved={onInventorySaved}
        storage={createMemoryStorage()}
      />,
    )

    fireEvent.change(screen.getByLabelText('向助手提问'), {
      target: { value: '帮我把腊肉加入库存' },
    })
    fireEvent.click(screen.getByRole('button', { name: '发送' }))

    expect(await screen.findByText('待确认新食材')).toBeInTheDocument()
    expect(screen.getByText(/种子库暂无此食材/)).toBeInTheDocument()
    expect(confirmNewIngredient).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: '确认保存 1 项库存（含 1 项新食材）' }))

    await waitFor(() => {
      expect(confirmNewIngredient).toHaveBeenCalledWith('token', {
        canonical_name: '腊肉',
        category: '腌腊肉制品',
        default_unit: 'g',
        aliases: ['腊猪肉'],
        quantity: '500',
        unit: 'g',
        quantity_status: 'known',
        expiry_date: null,
      })
    })
    expect(saveInventoryItems).not.toHaveBeenCalled()
    expect(onInventorySaved).toHaveBeenCalled()
    expect(
      await screen.findByText(/已保存 1 项库存，其中 1 项新食材已加入标准食材种子库/),
    ).toBeInTheDocument()
  })

  it('sends a follow-up to the assistant when the user confirms a video tutorial', async () => {
    const firstResponse: AgentResponse = {
      reply: '可以试试番茄炒蛋。要看这道菜的视频教程吗？',
      actions: [
        {
          type: 'show_video_search',
          payload: { q: '番茄炒蛋', recipe_id: null },
        },
      ],
      sources: [],
      degraded: false,
    }
    const secondResponse: AgentResponse = {
      reply: '找到番茄炒蛋的视频教程，链接在来源中。',
      actions: [],
      sources: [
        {
          source_type: 'bilibili',
          title: '番茄炒蛋教程',
          url: 'https://www.bilibili.com/video/BV1test',
          retrieved_at: null,
          warning: null,
          verification_status: null,
        },
      ],
      degraded: false,
    }
    const askAgent = vi
      .fn<CookingApi['askAgent']>()
      .mockResolvedValueOnce(firstResponse)
      .mockResolvedValueOnce(secondResponse)
    const api = createTestApi({ askAgent })

    render(
      <AgentPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={vi.fn()}
        storage={createMemoryStorage()}
      />,
    )

    fireEvent.change(screen.getByLabelText('向助手提问'), {
      target: { value: '根据我的库存推荐几道菜。' },
    })
    fireEvent.click(screen.getByRole('button', { name: '发送' }))
    expect(
      await screen.findByText('可以试试番茄炒蛋。要看这道菜的视频教程吗？'),
    ).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '看「番茄炒蛋」的视频教程' }))

    await waitFor(() => expect(askAgent).toHaveBeenCalledTimes(2))
    expect(askAgent.mock.calls[1][1]).toEqual([
      { role: 'user', content: '根据我的库存推荐几道菜。' },
      { role: 'assistant', content: '可以试试番茄炒蛋。要看这道菜的视频教程吗？' },
      { role: 'user', content: '请提供「番茄炒蛋」的视频教程。' },
    ])
    expect(await screen.findByText('找到番茄炒蛋的视频教程，链接在来源中。')).toBeInTheDocument()
    expect(
      screen.getByRole('link', { name: 'https://www.bilibili.com/video/BV1test' }),
    ).toBeInTheDocument()
  })

  it('groups a video tutorial entry for every recommended dish into one card', async () => {
    const names = ['番茄炒蛋', '青椒肉丝', '酸辣土豆丝']
    const askAgent = vi.fn<CookingApi['askAgent']>(async () => ({
      reply: '推荐番茄炒蛋、青椒肉丝和酸辣土豆丝。',
      actions: names.map((name) => ({
        type: 'show_video_search' as const,
        payload: { q: name, recipe_id: null },
      })),
      sources: [],
      degraded: false,
    }))
    const api = createTestApi({ askAgent })

    render(
      <AgentPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={vi.fn()}
        storage={createMemoryStorage()}
      />,
    )

    fireEvent.change(screen.getByLabelText('向助手提问'), {
      target: { value: '根据库存推荐几道菜' },
    })
    fireEvent.click(screen.getByRole('button', { name: '发送' }))

    expect(await screen.findByText('推荐番茄炒蛋、青椒肉丝和酸辣土豆丝。')).toBeInTheDocument()
    expect(screen.getAllByRole('heading', { name: '视频教程' })).toHaveLength(1)
    for (const name of names) {
      expect(screen.getByRole('button', { name: `看「${name}」的视频教程` })).toBeInTheDocument()
      expect(screen.getByText(`菜名：${name}`)).toBeInTheDocument()
    }
    expect(screen.getAllByRole('button', { name: /^看「.+」的视频教程$/ })).toHaveLength(3)
  })

  it('does not silently save a parsed inventory result that needs review', async () => {
    const parseResult: IngredientParseResult = {
      items: [
        {
          raw_text: '神秘酱',
          ingredient_id: null,
          name: '神秘酱',
          canonical_name: null,
          quantity: null,
          unit: null,
          amount_text: null,
          quantity_status: 'unknown',
          status: 'needs_review',
          candidates: [],
          confidence: 0.2,
        },
      ],
      needs_review: true,
      message: null,
    }
    const askAgent = vi.fn<CookingApi['askAgent']>(async () => ({
      reply: '有一项食材需要确认。',
      actions: [{ type: 'propose_inventory_save', payload: parseResult }],
      sources: [],
      degraded: false,
    }))
    const saveInventoryItems = vi.fn<CookingApi['saveInventoryItems']>()
    const api = createTestApi({ askAgent, saveInventoryItems })
    render(
      <AgentPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={vi.fn()}
        storage={createMemoryStorage()}
      />,
    )

    fireEvent.change(screen.getByLabelText('向助手提问'), {
      target: { value: '帮我保存库存' },
    })
    fireEvent.click(screen.getByRole('button', { name: '发送' }))

    expect(
      await screen.findByText('候选中包含待确认或无法识别的食材，请到库存页面逐项确认后再保存。'),
    ).toBeInTheDocument()
    const saveButton = screen.getByRole('button', { name: '确认保存 0 项库存' })
    expect(saveButton).toBeDisabled()
    expect(saveInventoryItems).not.toHaveBeenCalled()
  })

  it('opens recipe detail from an agent suggestion and requires non-empty input', async () => {
    const askAgent = vi.fn<CookingApi['askAgent']>(async () => ({
      reply: '可以查看这道菜。',
      actions: [
        {
          type: 'show_recipe_match',
          payload: {
            recipe_id: 'recipe-2',
            name: '网页菜谱',
            match_status: 'missing_required',
            explanation: '缺少食材。',
          },
        },
      ],
      sources: [],
      degraded: false,
    }))
    const getRecipe = vi.fn<CookingApi['getRecipe']>(async () => externalRecipeDetail)
    const matchRecipe = vi.fn<CookingApi['matchRecipe']>(async () => ({
      ...recipeMatchSummary,
      id: 'recipe-2',
      degraded: false,
    }))
    const api = createTestApi({ askAgent, getRecipe, matchRecipe })

    render(
      <AgentPanel
        api={api}
        token="token"
        onUnauthorized={vi.fn()}
        onShopRecipe={vi.fn()}
        storage={createMemoryStorage()}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: '发送' }))
    expect(await screen.findByText('请输入想对助手说的话。')).toBeInTheDocument()
    expect(askAgent).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText('向助手提问'), {
      target: { value: '看看网页菜谱' },
    })
    fireEvent.click(screen.getByRole('button', { name: '发送' }))
    expect(await screen.findByRole('button', { name: '查看菜谱详情与匹配' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: '查看菜谱详情与匹配' }))

    expect(await screen.findByRole('heading', { level: 2, name: '网页菜谱' })).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(getRecipe).toHaveBeenCalledWith('token', 'recipe-2')
  })
})
