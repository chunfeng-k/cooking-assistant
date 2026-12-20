import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'

import { getErrorMessage, isUnauthorized } from '../api/client'
import type {
  ConfirmNewIngredientRequest,
  CookingApi,
  IngredientCandidate,
  IngredientParseItem,
  IngredientParseResult,
  IngredientParseStatus,
  IngredientProposal,
  InventoryItem,
  InventoryItemInput,
  QuantityStatus,
  Unit,
} from '../api/client'

const UNIT_OPTIONS: ReadonlyArray<{ value: Unit; label: string }> = [
  { value: 'g', label: '克 (g)' },
  { value: 'kg', label: '千克 (kg)' },
  { value: 'ml', label: '毫升 (ml)' },
  { value: 'l', label: '升 (l)' },
  { value: 'piece', label: '个/件 (piece)' },
]

const UNIT_LABELS: Record<Unit, string> = {
  g: '克 (g)',
  kg: '千克 (kg)',
  ml: '毫升 (ml)',
  l: '升 (l)',
  piece: '个/件 (piece)',
}

const STATUS_LABELS: Record<IngredientParseStatus, string> = {
  recognized: '已识别',
  needs_review: '需确认',
  unrecognized: '无法识别',
}

const QUANTITY_PATTERN = /^\d+(?:\.\d+)?$/

interface DraftItem {
  key: string
  rawText: string
  name: string
  status: IngredientParseStatus
  candidates: IngredientCandidate[]
  ingredientId: string
  quantity: string
  unit: Unit | ''
  quantityStatus: QuantityStatus
  amountText: string | null
  confidence: number
  proposal: IngredientProposal | null
  selected: boolean
}

interface EditState {
  id: string
  quantity: string
  unit: Unit | ''
  quantityStatus: QuantityStatus
  expiryDate: string
}

interface InventoryPanelProps {
  api: CookingApi
  token: string
  onUnauthorized: () => void
  refreshKey?: number
}

function createDrafts(items: IngredientParseItem[]): DraftItem[] {
  return items.map((item, index) => {
    const proposal = item.proposed_new_ingredient ?? null
    return {
      key: `parse-item-${index}`,
      rawText: item.raw_text,
      name: item.name,
      status: item.status,
      candidates: item.candidates,
      ingredientId: item.ingredient_id ?? '',
      quantity: item.quantity ?? '',
      unit: item.unit ?? proposal?.default_unit ?? '',
      quantityStatus: item.quantity_status,
      amountText: item.amount_text,
      confidence: item.confidence,
      proposal,
      selected: item.status === 'recognized',
    }
  })
}

function formatQuantity(item: InventoryItem): string {
  if (item.quantity_status === 'unknown' || item.quantity === null) {
    return '数量未知'
  }
  const unit = item.unit ? UNIT_LABELS[item.unit] : ''
  return `${item.quantity} ${unit}`.trim()
}

function sortInventory(items: InventoryItem[]): InventoryItem[] {
  return [...items].sort(
    (left, right) =>
      left.canonical_name.localeCompare(right.canonical_name, 'zh-CN') ||
      left.id.localeCompare(right.id),
  )
}

function mergeInventory(current: InventoryItem[], saved: InventoryItem[]): InventoryItem[] {
  const byId = new Map(current.map((item) => [item.id, item]))
  for (const item of saved) {
    byId.set(item.id, item)
  }
  return sortInventory([...byId.values()])
}

function buildSaveItems(drafts: DraftItem[]): {
  items: InventoryItemInput[]
  error: string | null
} {
  const selected = drafts.filter((draft) => draft.selected)
  if (selected.length === 0) {
    return { items: [], error: '请至少勾选一项要保存的食材。' }
  }

  const seenIngredientIds = new Set<string>()
  const items: InventoryItemInput[] = []
  for (const draft of selected) {
    if (!draft.ingredientId) {
      return { items: [], error: `“${draft.rawText}”尚未选择标准食材。` }
    }
    if (seenIngredientIds.has(draft.ingredientId)) {
      return { items: [], error: '同一批食材中不能重复保存同一种标准食材。' }
    }
    seenIngredientIds.add(draft.ingredientId)

    if (draft.quantityStatus === 'known') {
      if (!draft.unit) {
        return { items: [], error: `“${draft.name}”的数量已知，请选择单位。` }
      }
      if (!QUANTITY_PATTERN.test(draft.quantity.trim())) {
        return { items: [], error: `“${draft.name}”的数量格式不正确。` }
      }
    }

    items.push({
      ingredient_id: draft.ingredientId,
      quantity: draft.quantityStatus === 'known' ? draft.quantity.trim() : null,
      unit: draft.unit === '' ? null : draft.unit,
      quantity_status: draft.quantityStatus,
      expiry_date: null,
    })
  }
  return { items, error: null }
}

function buildConfirmNewIngredientRequest(draft: DraftItem): {
  request: ConfirmNewIngredientRequest | null
  error: string | null
} {
  const proposal = draft.proposal
  if (!proposal) {
    return { request: null, error: `“${draft.rawText}”没有可确认的新食材建议。` }
  }
  if (draft.quantityStatus === 'known') {
    if (!draft.unit) {
      return { request: null, error: `“${draft.name}”的数量已知，请选择单位。` }
    }
    if (!QUANTITY_PATTERN.test(draft.quantity.trim())) {
      return { request: null, error: `“${draft.name}”的数量格式不正确。` }
    }
  }
  return {
    request: {
      canonical_name: proposal.canonical_name,
      category: proposal.category,
      default_unit: proposal.default_unit,
      aliases: proposal.aliases,
      quantity: draft.quantityStatus === 'known' ? draft.quantity.trim() : null,
      unit: draft.unit === '' ? null : draft.unit,
      quantity_status: draft.quantityStatus,
      expiry_date: null,
    },
    error: null,
  }
}

export function InventoryPanel({
  api,
  token,
  onUnauthorized,
  refreshKey = 0,
}: InventoryPanelProps) {
  const [inventory, setInventory] = useState<InventoryItem[]>([])
  const [inventoryLoaded, setInventoryLoaded] = useState(false)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [parsing, setParsing] = useState(false)
  const [parseResult, setParseResult] = useState<IngredientParseResult | null>(null)
  const [drafts, setDrafts] = useState<DraftItem[]>([])
  const [saving, setSaving] = useState(false)
  const [confirmingNewKey, setConfirmingNewKey] = useState<string | null>(null)
  const [editing, setEditing] = useState<EditState | null>(null)
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [updatingId, setUpdatingId] = useState<string | null>(null)

  const fetchInventory = useCallback(async () => {
    const response = await api.listInventory(token)
    return response.items
  }, [api, token])

  const loadInventory = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const items = await fetchInventory()
      setInventory(sortInventory(items))
      setInventoryLoaded(true)
    } catch (caughtError) {
      if (isUnauthorized(caughtError)) {
        onUnauthorized()
        return
      }
      setLoadError(getErrorMessage(caughtError))
    } finally {
      setLoading(false)
    }
  }, [fetchInventory, onUnauthorized])

  useEffect(() => {
    let active = true
    void fetchInventory()
      .then((items) => {
        if (!active) {
          return
        }
        setInventory(sortInventory(items))
        setInventoryLoaded(true)
        setLoadError(null)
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
        setLoadError(getErrorMessage(caughtError))
        setLoading(false)
      })
    return () => {
      active = false
    }
  }, [fetchInventory, onUnauthorized, refreshKey])

  function handleActionError(caughtError: unknown) {
    if (isUnauthorized(caughtError)) {
      onUnauthorized()
      return
    }
    setError(getErrorMessage(caughtError))
  }

  function updateDraft(key: string, patch: Partial<DraftItem>) {
    setDrafts((current) =>
      current.map((draft) => (draft.key === key ? { ...draft, ...patch } : draft)),
    )
  }

  async function handleParse(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setNotice(null)
    const normalized = text.trim()
    if (!normalized) {
      setError('请输入食材文本，例如“鸡蛋2个、番茄3个”。')
      return
    }
    setParsing(true)
    try {
      const result = await api.parseIngredients(token, normalized)
      setParseResult(result)
      setDrafts(createDrafts(result.items))
    } catch (caughtError) {
      handleActionError(caughtError)
    } finally {
      setParsing(false)
    }
  }

  async function handleConfirmNewIngredient(draft: DraftItem) {
    setError(null)
    setNotice(null)
    const { request, error: validationError } = buildConfirmNewIngredientRequest(draft)
    if (!request) {
      setError(validationError ?? '无法确认新食材。')
      return
    }
    setConfirmingNewKey(draft.key)
    try {
      const created = await api.confirmNewIngredient(token, request)
      const remaining = drafts.filter((item) => item.key !== draft.key)
      setDrafts(remaining)
      if (remaining.length === 0) {
        setParseResult(null)
      }
      setNotice(`已将“${created.canonical_name}”加入标准食材种子库，并保存到你的库存。`)
      try {
        const refreshed = await fetchInventory()
        setInventory(sortInventory(refreshed))
      } catch (refreshError) {
        handleActionError(refreshError)
      }
    } catch (caughtError) {
      handleActionError(caughtError)
    } finally {
      setConfirmingNewKey(null)
    }
  }

  async function handleSave() {
    setError(null)
    setNotice(null)
    const { items, error: validationError } = buildSaveItems(drafts)
    if (validationError) {
      setError(validationError)
      return
    }

    setSaving(true)
    try {
      const response = await api.saveInventoryItems(token, items)
      setInventory((current) => mergeInventory(current, response.items))
      setDrafts([])
      setParseResult(null)
      setText('')
      setNotice(`已保存 ${items.length} 项食材。保存采用覆盖语义，不会与旧数量累加。`)
    } catch (caughtError) {
      handleActionError(caughtError)
    } finally {
      setSaving(false)
    }
  }

  function beginEdit(item: InventoryItem) {
    setEditing({
      id: item.id,
      quantity: item.quantity ?? '',
      unit: item.unit ?? '',
      quantityStatus: item.quantity_status,
      expiryDate: item.expiry_date ?? '',
    })
    setPendingDeleteId(null)
    setError(null)
    setNotice(null)
  }

  function updateEdit(patch: Partial<EditState>) {
    setEditing((current) => (current ? { ...current, ...patch } : current))
  }

  async function handleUpdate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!editing) {
      return
    }
    setError(null)
    setNotice(null)
    if (editing.quantityStatus === 'known') {
      if (!editing.unit) {
        setError('数量已知时请选择单位。')
        return
      }
      if (!QUANTITY_PATTERN.test(editing.quantity.trim())) {
        setError('请输入有效的非负数量。')
        return
      }
    }

    setUpdatingId(editing.id)
    try {
      const updated = await api.updateInventoryItem(token, editing.id, {
        quantity: editing.quantityStatus === 'known' ? editing.quantity.trim() : null,
        unit: editing.unit === '' ? null : editing.unit,
        quantity_status: editing.quantityStatus,
        expiry_date: editing.expiryDate === '' ? null : editing.expiryDate,
      })
      setInventory((current) =>
        sortInventory(current.map((item) => (item.id === updated.id ? updated : item))),
      )
      setEditing(null)
      setNotice('库存项已更新。')
    } catch (caughtError) {
      handleActionError(caughtError)
    } finally {
      setUpdatingId(null)
    }
  }

  async function handleDelete(itemId: string) {
    setError(null)
    setNotice(null)
    setDeletingId(itemId)
    try {
      await api.deleteInventoryItem(token, itemId)
      setInventory((current) => current.filter((item) => item.id !== itemId))
      setPendingDeleteId(null)
      if (editing?.id === itemId) {
        setEditing(null)
      }
      setNotice('库存项已删除。')
    } catch (caughtError) {
      handleActionError(caughtError)
    } finally {
      setDeletingId(null)
    }
  }

  if (!inventoryLoaded && loading) {
    return (
      <section className="panel-card" aria-busy="true">
        <h2>库存</h2>
        <p role="status">正在加载库存…</p>
      </section>
    )
  }

  if (!inventoryLoaded && loadError) {
    return (
      <section className="panel-card">
        <h2>库存</h2>
        <p role="alert" className="alert alert--error">
          {loadError}
        </p>
        <button
          type="button"
          className="button"
          onClick={() => void loadInventory()}
          disabled={loading}
        >
          {loading ? '加载中…' : '重试加载库存'}
        </button>
      </section>
    )
  }

  const inventoryByIngredient = new Map(
    inventory.map((item) => [item.ingredient_id, item] as const),
  )
  const selectedDrafts = drafts.filter((draft) => draft.selected)
  const overwriteDrafts = selectedDrafts.filter(
    (draft) => draft.ingredientId !== '' && inventoryByIngredient.has(draft.ingredientId),
  )
  const overwriteNames = [
    ...new Set(
      overwriteDrafts.map(
        (draft) => inventoryByIngredient.get(draft.ingredientId)?.canonical_name ?? draft.name,
      ),
    ),
  ]

  return (
    <>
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

      <div className="inventory-layout">
        <section className="panel-card" aria-labelledby="ingredient-entry-heading">
          <h2 id="ingredient-entry-heading">录入食材</h2>
          <p className="helper-text">
            用自然语言输入现有食材，解析后逐项确认。解析不会直接写入库存。
          </p>
          <form className="stack" onSubmit={handleParse}>
            <div className="field">
              <label htmlFor="ingredient-text">食材文本</label>
              <textarea
                id="ingredient-text"
                value={text}
                onChange={(event) => setText(event.target.value)}
                placeholder="例如：鸡蛋2个、番茄3个、猪肉300克、盐适量"
                rows={4}
                maxLength={2000}
              />
            </div>
            <div className="form-actions">
              <button type="submit" className="button" disabled={parsing}>
                {parsing ? '解析中…' : '解析食材'}
              </button>
              <span className="helper-text">保存前会显示覆盖已有库存的影响。</span>
            </div>
          </form>

          {parseResult && (
            <div className="parse-section" aria-labelledby="parse-result-heading">
              <div className="section-heading-row">
                <h3 id="parse-result-heading">解析结果</h3>
                {parseResult.needs_review && (
                  <span className="badge badge--needs_review">需确认</span>
                )}
              </div>
              {parseResult.message && <p className="helper-text">{parseResult.message}</p>}

              {drafts.length === 0 ? (
                <p className="empty-state">未解析出食材，请调整输入后重试。</p>
              ) : (
                <>
                  <ul className="draft-list">
                    {drafts.map((draft) => {
                      const existing = draft.ingredientId
                        ? inventoryByIngredient.get(draft.ingredientId)
                        : undefined
                      const canonicalName = draft.candidates.find(
                        (candidate) => candidate.ingredient_id === draft.ingredientId,
                      )?.canonical_name
                      return (
                        <li className="draft-card" key={draft.key}>
                          <div className="draft-card-header">
                            <div>
                              <h4>{draft.rawText}</h4>
                              <p className="helper-text">
                                名称：{draft.name}
                                {canonicalName ? ` · 标准食材：${canonicalName}` : ''} · 置信度{' '}
                                {Math.round(draft.confidence * 100)}%
                              </p>
                            </div>
                            <span
                              className={`badge badge--${draft.proposal ? 'needs_review' : draft.status}`}
                            >
                              {draft.proposal ? '待确认新食材' : STATUS_LABELS[draft.status]}
                            </span>
                          </div>

                          {draft.status === 'unrecognized' && !draft.proposal && (
                            <p className="alert alert--warning">
                              无法识别该食材，不能保存。请调整输入后重新解析。
                            </p>
                          )}

                          <div className="draft-fields">
                            <div className="field">
                              <label htmlFor={`${draft.key}-ingredient`}>标准食材</label>
                              <select
                                id={`${draft.key}-ingredient`}
                                aria-label={`${draft.rawText} 标准食材`}
                                value={draft.ingredientId}
                                onChange={(event) =>
                                  updateDraft(draft.key, {
                                    ingredientId: event.target.value,
                                    selected: event.target.value === '' ? false : draft.selected,
                                  })
                                }
                                disabled={draft.candidates.length === 0}
                              >
                                <option value="">
                                  {draft.candidates.length === 0 ? '无法识别' : '请选择标准食材'}
                                </option>
                                {draft.candidates.map((candidate) => (
                                  <option
                                    key={candidate.ingredient_id}
                                    value={candidate.ingredient_id}
                                  >
                                    {candidate.canonical_name}
                                  </option>
                                ))}
                              </select>
                            </div>

                            <div className="field">
                              <label htmlFor={`${draft.key}-quantity-status`}>数量状态</label>
                              <select
                                id={`${draft.key}-quantity-status`}
                                aria-label={`${draft.rawText} 数量状态`}
                                value={draft.quantityStatus}
                                onChange={(event) =>
                                  updateDraft(draft.key, {
                                    quantityStatus: event.target.value as QuantityStatus,
                                  })
                                }
                              >
                                <option value="known">数量已知</option>
                                <option value="unknown">数量未知</option>
                              </select>
                            </div>

                            <div className="field">
                              <label htmlFor={`${draft.key}-quantity`}>数量</label>
                              <input
                                id={`${draft.key}-quantity`}
                                aria-label={`${draft.rawText} 数量`}
                                type="text"
                                inputMode="decimal"
                                value={draft.quantity}
                                onChange={(event) =>
                                  updateDraft(draft.key, { quantity: event.target.value })
                                }
                                disabled={draft.quantityStatus === 'unknown'}
                                placeholder="例如 2 或 0.5"
                              />
                            </div>

                            <div className="field">
                              <label htmlFor={`${draft.key}-unit`}>单位</label>
                              <select
                                id={`${draft.key}-unit`}
                                aria-label={`${draft.rawText} 单位`}
                                value={draft.unit}
                                onChange={(event) =>
                                  updateDraft(draft.key, {
                                    unit: event.target.value as Unit | '',
                                  })
                                }
                              >
                                <option value="">未选择</option>
                                {UNIT_OPTIONS.map((unit) => (
                                  <option key={unit.value} value={unit.value}>
                                    {unit.label}
                                  </option>
                                ))}
                              </select>
                            </div>
                          </div>

                          {draft.proposal && (
                            <div className="proposal-card">
                              <p className="alert alert--warning">
                                种子库暂未收录「{draft.name}」。AI
                                检索建议新增为标准食材；确认前不会创建食材或保存库存。
                              </p>
                              <p className="helper-text">
                                建议标准名：{draft.proposal.canonical_name} · 类别：
                                {draft.proposal.category ?? '未分类'} · 默认单位：
                                {draft.proposal.default_unit
                                  ? UNIT_LABELS[draft.proposal.default_unit]
                                  : '未指定'}{' '}
                                · 置信度 {Math.round(draft.proposal.confidence * 100)}%
                              </p>
                              {draft.proposal.aliases.length > 0 && (
                                <p className="helper-text">
                                  建议别名：{draft.proposal.aliases.join('、')}
                                </p>
                              )}
                              {draft.proposal.reason && (
                                <p className="helper-text">{draft.proposal.reason}</p>
                              )}
                              <p className="helper-text">
                                {draft.proposal.verification === 'web_search'
                                  ? '已联网检索到来源，以下为实际检索结果。'
                                  : '未检索到外部来源，仅为模型建议，请谨慎确认。'}
                              </p>
                              {draft.proposal.sources.length > 0 && (
                                <ul className="proposal-sources">
                                  {draft.proposal.sources.map((source) => (
                                    <li key={source.url}>
                                      <a href={source.url} target="_blank" rel="noreferrer">
                                        {source.title ?? '检索来源'}
                                      </a>
                                    </li>
                                  ))}
                                </ul>
                              )}
                              <button
                                type="button"
                                className="button"
                                onClick={() => void handleConfirmNewIngredient(draft)}
                                disabled={confirmingNewKey === draft.key}
                                aria-label={`确认新建 ${draft.proposal.canonical_name} 并保存库存`}
                              >
                                {confirmingNewKey === draft.key
                                  ? '正在创建…'
                                  : `确认新建「${draft.proposal.canonical_name}」并保存库存`}
                              </button>
                              <p className="helper-text">
                                确认后会同时加入确认种子库，并写入你的库存；数量使用上方当前填写内容。
                              </p>
                            </div>
                          )}

                          <div className="draft-footer">
                            <label className="checkbox">
                              <input
                                type="checkbox"
                                aria-label={`保存 ${draft.rawText}`}
                                checked={draft.selected}
                                disabled={draft.ingredientId === ''}
                                onChange={(event) =>
                                  updateDraft(draft.key, { selected: event.target.checked })
                                }
                              />
                              保存此项
                            </label>
                            {draft.amountText && (
                              <span className="helper-text">原始用量：{draft.amountText}</span>
                            )}
                            {existing && (
                              <span className="helper-text">
                                现有库存：{formatQuantity(existing)}
                              </span>
                            )}
                          </div>
                          {existing && <p className="inline-warning">保存此食材将覆盖现有库存。</p>}
                        </li>
                      )
                    })}
                  </ul>

                  <div className="save-area">
                    <p className="helper-text">
                      保存采用“设定最终数量”的覆盖语义，不会与旧数量累加。
                    </p>
                    {overwriteNames.length > 0 && (
                      <p className="alert alert--warning" role="note">
                        以下食材已有库存，保存将覆盖现有数量和状态：{overwriteNames.join('、')}。
                      </p>
                    )}
                    {selectedDrafts.length < drafts.length && (
                      <p className="helper-text">未勾选或无法识别的项目不会保存。</p>
                    )}
                    <button
                      type="button"
                      className="button"
                      onClick={() => void handleSave()}
                      disabled={saving || selectedDrafts.length === 0}
                    >
                      {saving ? '保存中…' : `确认保存 ${selectedDrafts.length} 项`}
                    </button>
                  </div>
                </>
              )}
            </div>
          )}
        </section>

        <section className="panel-card" aria-labelledby="inventory-heading">
          <div className="section-heading-row">
            <h2 id="inventory-heading">当前库存</h2>
            <button
              type="button"
              className="button button--secondary button--small"
              onClick={() => void loadInventory()}
              disabled={loading}
            >
              {loading ? '刷新中…' : '刷新'}
            </button>
          </div>

          {loadError && (
            <p role="alert" className="alert alert--error">
              {loadError}
            </p>
          )}

          {inventory.length === 0 ? (
            <p className="empty-state">库存还是空的。可以在左侧输入食材，确认后保存。</p>
          ) : (
            <ul className="inventory-list">
              {inventory.map((item) => (
                <li className="inventory-item" key={item.id}>
                  <div className="inventory-item-main">
                    <div>
                      <strong className="inventory-name">{item.canonical_name}</strong>
                      <p className="inventory-meta">
                        {formatQuantity(item)}
                        {item.expiry_date ? ` · 保质期至 ${item.expiry_date}` : ''}
                      </p>
                    </div>
                  </div>

                  {editing?.id === item.id ? (
                    <form
                      className="edit-form"
                      aria-label={`编辑 ${item.canonical_name}`}
                      onSubmit={handleUpdate}
                    >
                      <div className="edit-grid">
                        <div className="field">
                          <label htmlFor={`inventory-edit-${item.id}-status`}>数量状态</label>
                          <select
                            id={`inventory-edit-${item.id}-status`}
                            value={editing.quantityStatus}
                            onChange={(event) =>
                              updateEdit({
                                quantityStatus: event.target.value as QuantityStatus,
                              })
                            }
                          >
                            <option value="known">数量已知</option>
                            <option value="unknown">数量未知</option>
                          </select>
                        </div>
                        <div className="field">
                          <label htmlFor={`inventory-edit-${item.id}-quantity`}>数量</label>
                          <input
                            id={`inventory-edit-${item.id}-quantity`}
                            type="text"
                            inputMode="decimal"
                            value={editing.quantity}
                            onChange={(event) => updateEdit({ quantity: event.target.value })}
                            disabled={editing.quantityStatus === 'unknown'}
                            placeholder="例如 2 或 0.5"
                          />
                        </div>
                        <div className="field">
                          <label htmlFor={`inventory-edit-${item.id}-unit`}>单位</label>
                          <select
                            id={`inventory-edit-${item.id}-unit`}
                            value={editing.unit}
                            onChange={(event) =>
                              updateEdit({ unit: event.target.value as Unit | '' })
                            }
                          >
                            <option value="">未选择</option>
                            {UNIT_OPTIONS.map((unit) => (
                              <option key={unit.value} value={unit.value}>
                                {unit.label}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div className="field">
                          <label htmlFor={`inventory-edit-${item.id}-expiry`}>保质期</label>
                          <input
                            id={`inventory-edit-${item.id}-expiry`}
                            type="date"
                            value={editing.expiryDate}
                            onChange={(event) => updateEdit({ expiryDate: event.target.value })}
                          />
                        </div>
                      </div>
                      <div className="form-actions">
                        <button
                          type="submit"
                          className="button button--small"
                          disabled={updatingId === item.id}
                        >
                          {updatingId === item.id ? '保存中…' : '保存修改'}
                        </button>
                        <button
                          type="button"
                          className="button button--secondary button--small"
                          onClick={() => setEditing(null)}
                          disabled={updatingId === item.id}
                        >
                          取消
                        </button>
                      </div>
                    </form>
                  ) : pendingDeleteId === item.id ? (
                    <div
                      className="confirm-row"
                      role="group"
                      aria-label={`确认删除 ${item.canonical_name}`}
                    >
                      <span>确认删除？</span>
                      <button
                        type="button"
                        className="button button--danger button--small"
                        onClick={() => void handleDelete(item.id)}
                        disabled={deletingId === item.id}
                      >
                        {deletingId === item.id ? '删除中…' : '确认删除'}
                      </button>
                      <button
                        type="button"
                        className="button button--secondary button--small"
                        onClick={() => setPendingDeleteId(null)}
                        disabled={deletingId === item.id}
                      >
                        取消
                      </button>
                    </div>
                  ) : (
                    <div className="inventory-actions">
                      <button
                        type="button"
                        className="button button--secondary button--small"
                        onClick={() => beginEdit(item)}
                      >
                        编辑
                      </button>
                      <button
                        type="button"
                        className="button button--danger button--small"
                        onClick={() => {
                          setPendingDeleteId(item.id)
                          setEditing(null)
                          setError(null)
                          setNotice(null)
                        }}
                      >
                        删除
                      </button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </>
  )
}
