export type Unit = 'g' | 'kg' | 'ml' | 'l' | 'piece'
export type QuantityStatus = 'known' | 'unknown'
export type IngredientParseStatus = 'recognized' | 'needs_review' | 'unrecognized'
export type VideoResultKind = 'video' | 'search_page'
export type VideoSearchMode = 'provider_results' | 'platform_search'
export type IngredientRole = 'required' | 'optional' | 'seasoning'
export type SourceType = 'curated' | 'llm_generated' | 'web_retrieved'
export type VerificationStatus = 'draft' | 'reviewed' | 'verified'
export type ExtractionStatus = 'not_applicable' | 'extracted' | 'partial' | 'failed'
export type RecipeMatchStatus = 'ready' | 'adaptable' | 'needs_confirmation' | 'missing_required'
export type RecipeMatchItemStatus = 'enough' | 'insufficient' | 'missing' | 'needs_confirmation'
export type ShoppingListStatus = 'active' | 'completed'
export type ShoppingListItemStatus = 'to_buy' | 'needs_confirmation'
export type ShoppingListReason =
  | 'inventory_quantity_unknown'
  | 'unit_incompatible'
  | 'recipe_quantity_unknown'
  | 'recipe_unverified'
  | 'servings_unknown'
export type OptionalSuggestionStatus = 'optional_missing' | 'optional_needs_confirmation'

export interface SessionResponse {
  token: string
  token_type: 'Bearer'
  idle_timeout_days: number
}

export interface IngredientCandidate {
  ingredient_id: string
  canonical_name: string
}

export interface IngredientProposalSource {
  title: string | null
  url: string
  retrieved_at: string | null
}

export interface IngredientProposal {
  canonical_name: string
  category: string | null
  default_unit: Unit | null
  aliases: string[]
  reason: string | null
  confidence: number
  verification: 'web_search' | 'llm_only'
  sources: IngredientProposalSource[]
}

export interface IngredientParseItem {
  raw_text: string
  ingredient_id: string | null
  name: string
  canonical_name: string | null
  quantity: string | null
  unit: Unit | null
  amount_text: string | null
  quantity_status: QuantityStatus
  status: IngredientParseStatus
  candidates: IngredientCandidate[]
  confidence: number
  proposed_new_ingredient?: IngredientProposal | null
}

export interface IngredientParseResult {
  items: IngredientParseItem[]
  needs_review: boolean
  message: string | null
}

export interface InventoryItem {
  id: string
  ingredient_id: string
  canonical_name: string
  quantity: string | null
  unit: Unit | null
  quantity_status: QuantityStatus
  expiry_date: string | null
  updated_at: string
}

export interface InventoryResponse {
  items: InventoryItem[]
}

export interface InventoryItemInput {
  ingredient_id: string
  quantity: string | null
  unit: Unit | null
  quantity_status: QuantityStatus
  expiry_date: string | null
}

export interface InventoryUpdateRequest {
  quantity: string | null
  unit: Unit | null
  quantity_status: QuantityStatus
  expiry_date: string | null
}

export interface ConfirmNewIngredientRequest {
  canonical_name: string
  category: string | null
  default_unit: Unit | null
  aliases: string[]
  quantity: string | null
  unit: Unit | null
  quantity_status: QuantityStatus
  expiry_date: string | null
}

export interface IngredientCreatedResponse {
  ingredient_id: string
  canonical_name: string
  category: string | null
  default_unit: Unit | null
  aliases: string[]
}

export interface VideoSearchItem {
  result_kind: VideoResultKind
  provider: string
  external_id: string | null
  title: string
  url: string
  thumbnail_url: string | null
  channel_title: string | null
  published_at: string | null
}

export interface VideoSearchResponse {
  mode: VideoSearchMode
  provider: string
  items: VideoSearchItem[]
  message: string | null
}

export interface RecipeMatchItem {
  ingredient_id: string
  canonical_name: string
  role: IngredientRole
  status: RecipeMatchItemStatus
  required_quantity: string | null
  unit: Unit | null
  amount_text: string | null
  inventory_quantity: string | null
  inventory_unit: Unit | null
}

export interface SubstituteOption {
  ingredient_id: string
  canonical_name: string
  inventory_quantity: string | null
  inventory_unit: Unit | null
}

export interface SubstitutableIngredient extends RecipeMatchItem {
  substitutes: SubstituteOption[]
}

export interface RecipeMatchSummary {
  id: string
  name: string
  source_type: SourceType
  verification_status: VerificationStatus
  match_status: RecipeMatchStatus
  matched_ingredients: RecipeMatchItem[]
  missing_required_ingredients: RecipeMatchItem[]
  missing_seasonings: RecipeMatchItem[]
  missing_optional_ingredients: RecipeMatchItem[]
  needs_confirmation_ingredients: RecipeMatchItem[]
  substitutable_ingredients: SubstitutableIngredient[]
  explanation: string
}

export interface RecipeMatchResponse extends RecipeMatchSummary {
  degraded: boolean
}

export interface RecipeMatchPreferences {
  max_cooking_time_minutes?: number | null
}

export interface RecipeRecommendationRequest {
  limit?: number
  preferences?: RecipeMatchPreferences | null
}

export interface RecipeRecommendationResponse {
  items: RecipeMatchSummary[]
  degraded: boolean
}

export interface SubstitutionSuggestion {
  missing_ingredient_id: string
  missing_ingredient_name: string
  required_quantity: string | null
  unit: Unit | null
  amount_text: string | null
  substitute_ingredient_id: string
  substitute_ingredient_name: string
  inventory_quantity: string | null
  inventory_unit: Unit | null
  reason: string
  confidence: number
}

export interface SubstitutionSuggestionResponse {
  recipe_id: string
  recipe_name: string
  suggestions: SubstitutionSuggestion[]
  degraded: boolean
  message: string | null
}

export interface AdoptSubstitutionRequest {
  ingredient_id: string
  substitute_ingredient_id: string
  note: string | null
}

export interface AdoptedSubstitutionResponse {
  ingredient_id: string
  ingredient_name: string
  substitute_ingredient_id: string
  substitute_ingredient_name: string
  note: string | null
  source_reference: string
  reviewed_by: string
  reviewed_at: string
}

export interface RecipeSourceMetadata {
  reference: string | null
  url: string | null
  title: string | null
  retrieved_at: string | null
  extraction_status: ExtractionStatus
}

export interface RecipeDiscoveryRequest {
  query: string
  limit?: number
}

export interface RecipeCandidate {
  id: string | null
  name: string
  source_type: SourceType
  verification_status: VerificationStatus
  source: RecipeSourceMetadata
  warning: string | null
  pending_ingredients: string[]
}

export interface RecipeDiscoveryResponse {
  candidates: RecipeCandidate[]
  degraded: boolean
  message: string | null
}

export interface RecipeDetailIngredient {
  ingredient_id: string
  canonical_name: string
  quantity: string | null
  unit: Unit | null
  amount_text: string | null
  role: IngredientRole
  notes: string | null
}

export interface RecipeDetailResponse {
  id: string
  name: string
  description: string | null
  cuisine: string | null
  difficulty: string | null
  cooking_time_minutes: number | null
  servings: number | null
  source_type: SourceType
  verification_status: VerificationStatus
  source: RecipeSourceMetadata
  reviewed_by: string | null
  reviewed_at: string | null
  ingredients: RecipeDetailIngredient[]
}

export interface ShoppingListCreateRequest {
  recipe_id: string
  servings: number
  client_request_id?: string
}

export interface ShoppingListItem {
  id: string
  ingredient_id: string
  canonical_name: string
  role: IngredientRole
  required_quantity: string | null
  unit: Unit | null
  amount_text: string | null
  item_status: ShoppingListItemStatus
  reason: ShoppingListReason | null
  purchased: boolean
}

export interface OptionalSuggestion {
  ingredient_id: string
  canonical_name: string
  status: OptionalSuggestionStatus
}

export interface ShoppingList {
  id: string
  recipe_id: string | null
  recipe_name: string
  status: ShoppingListStatus
  source_servings: number
  source_type: SourceType
  verification_status: VerificationStatus
  items: ShoppingListItem[]
  optional_suggestions: OptionalSuggestion[]
}

export interface ShoppingListSummary {
  id: string
  recipe_name: string
  status: ShoppingListStatus
  source_servings: number
  created_at: string
  item_count: number
}

export interface ShoppingListListResponse {
  items: ShoppingListSummary[]
}

export type AgentMessageRole = 'user' | 'assistant'

export interface AgentMessage {
  role: AgentMessageRole
  content: string
}

export interface AgentSource {
  source_type: string
  title: string | null
  url: string | null
  retrieved_at: string | null
  warning: string | null
  verification_status: VerificationStatus | null
}

export interface AgentRecipeCandidateSummary {
  id: string | null
  name: string
  source_type: SourceType
  verification_status: VerificationStatus
  warning: string | null
}

export interface ProposeInventorySaveAction {
  type: 'propose_inventory_save'
  payload: IngredientParseResult
}

export interface ShowRecipeCandidatesAction {
  type: 'show_recipe_candidates'
  payload: {
    candidates: AgentRecipeCandidateSummary[]
  }
}

export interface ShowRecipeMatchAction {
  type: 'show_recipe_match'
  payload: {
    recipe_id: string
    name: string | null
    match_status: RecipeMatchStatus | null
    explanation: string | null
  }
}

export interface ProposeShoppingListAction {
  type: 'propose_shopping_list'
  payload: {
    recipe_id: string
    servings: number
    recipe_name: string | null
  }
}

export interface ShowVideoSearchAction {
  type: 'show_video_search'
  payload: {
    q: string | null
    recipe_id: string | null
  }
}

export type AgentAction =
  | ProposeInventorySaveAction
  | ShowRecipeCandidatesAction
  | ShowRecipeMatchAction
  | ProposeShoppingListAction
  | ShowVideoSearchAction

export interface AgentResponse {
  reply: string
  actions: AgentAction[]
  sources: AgentSource[]
  degraded: boolean
}

export type FetchLike = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>

export class ApiRequestError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiRequestError'
    this.status = status
    this.code = code
  }
}

export function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiRequestError && error.status === 401
}

export function getErrorMessage(error: unknown): string {
  if (error instanceof Error && error.message) {
    return error.message
  }
  return '操作失败，请稍后重试。'
}

export interface CookingApi {
  createSession(): Promise<SessionResponse>
  deleteCurrentSession(token: string): Promise<void>
  parseIngredients(token: string, text: string): Promise<IngredientParseResult>
  confirmNewIngredient(
    token: string,
    request: ConfirmNewIngredientRequest,
  ): Promise<IngredientCreatedResponse>
  listInventory(token: string): Promise<InventoryResponse>
  saveInventoryItems(token: string, items: InventoryItemInput[]): Promise<InventoryResponse>
  updateInventoryItem(
    token: string,
    itemId: string,
    update: InventoryUpdateRequest,
  ): Promise<InventoryItem>
  deleteInventoryItem(token: string, itemId: string): Promise<void>
  searchVideos(token: string, query: string, limit: number): Promise<VideoSearchResponse>
  recommendRecipes(
    token: string,
    request: RecipeRecommendationRequest,
  ): Promise<RecipeRecommendationResponse>
  matchRecipe(token: string, recipeId: string): Promise<RecipeMatchResponse>
  suggestIngredientSubstitutions(
    token: string,
    recipeId: string,
  ): Promise<SubstitutionSuggestionResponse>
  adoptIngredientSubstitution(
    token: string,
    request: AdoptSubstitutionRequest,
  ): Promise<AdoptedSubstitutionResponse>
  discoverRecipes(token: string, request: RecipeDiscoveryRequest): Promise<RecipeDiscoveryResponse>
  getRecipe(token: string, recipeId: string): Promise<RecipeDetailResponse>
  createShoppingList(token: string, request: ShoppingListCreateRequest): Promise<ShoppingList>
  listShoppingLists(token: string, status?: ShoppingListStatus): Promise<ShoppingListListResponse>
  getShoppingList(token: string, listId: string): Promise<ShoppingList>
  updateShoppingListItem(
    token: string,
    listId: string,
    itemId: string,
    purchased: boolean,
  ): Promise<ShoppingListItem>
  askAgent(token: string, messages: AgentMessage[]): Promise<AgentResponse>
}

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '')

interface RequestOptions {
  method?: string
  token?: string
  body?: unknown
}

export class HttpCookingApi implements CookingApi {
  readonly baseUrl: string
  private readonly fetchImpl: FetchLike | undefined

  constructor(baseUrl: string = API_BASE_URL, fetchImpl?: FetchLike) {
    this.baseUrl = baseUrl.replace(/\/+$/, '')
    this.fetchImpl = fetchImpl
  }

  createSession(): Promise<SessionResponse> {
    return this.request<SessionResponse>('/sessions', { method: 'POST' })
  }

  deleteCurrentSession(token: string): Promise<void> {
    return this.request<void>('/sessions/current', { method: 'DELETE', token })
  }

  parseIngredients(token: string, text: string): Promise<IngredientParseResult> {
    return this.request<IngredientParseResult>('/ingredients/parse', {
      method: 'POST',
      token,
      body: { text },
    })
  }

  confirmNewIngredient(
    token: string,
    request: ConfirmNewIngredientRequest,
  ): Promise<IngredientCreatedResponse> {
    return this.request<IngredientCreatedResponse>('/ingredients/confirm', {
      method: 'POST',
      token,
      body: request,
    })
  }

  listInventory(token: string): Promise<InventoryResponse> {
    return this.request<InventoryResponse>('/inventory', { token })
  }

  saveInventoryItems(token: string, items: InventoryItemInput[]): Promise<InventoryResponse> {
    return this.request<InventoryResponse>('/inventory/items', {
      method: 'POST',
      token,
      body: { items },
    })
  }

  updateInventoryItem(
    token: string,
    itemId: string,
    update: InventoryUpdateRequest,
  ): Promise<InventoryItem> {
    return this.request<InventoryItem>(`/inventory/items/${itemId}`, {
      method: 'PATCH',
      token,
      body: update,
    })
  }

  deleteInventoryItem(token: string, itemId: string): Promise<void> {
    return this.request<void>(`/inventory/items/${itemId}`, {
      method: 'DELETE',
      token,
    })
  }

  searchVideos(token: string, query: string, limit: number): Promise<VideoSearchResponse> {
    const params = new URLSearchParams({ q: query })
    params.set('limit', String(limit))
    return this.request<VideoSearchResponse>(`/videos/search?${params.toString()}`, { token })
  }

  recommendRecipes(
    token: string,
    request: RecipeRecommendationRequest,
  ): Promise<RecipeRecommendationResponse> {
    return this.request<RecipeRecommendationResponse>('/recipes/recommend', {
      method: 'POST',
      token,
      body: request,
    })
  }

  matchRecipe(token: string, recipeId: string): Promise<RecipeMatchResponse> {
    return this.request<RecipeMatchResponse>(`/recipes/${encodeURIComponent(recipeId)}/match`, {
      token,
    })
  }

  suggestIngredientSubstitutions(
    token: string,
    recipeId: string,
  ): Promise<SubstitutionSuggestionResponse> {
    return this.request<SubstitutionSuggestionResponse>(
      `/recipes/${encodeURIComponent(recipeId)}/substitution-suggestions`,
      { method: 'POST', token },
    )
  }

  adoptIngredientSubstitution(
    token: string,
    request: AdoptSubstitutionRequest,
  ): Promise<AdoptedSubstitutionResponse> {
    return this.request<AdoptedSubstitutionResponse>('/ingredients/substitutions', {
      method: 'POST',
      token,
      body: request,
    })
  }

  discoverRecipes(
    token: string,
    request: RecipeDiscoveryRequest,
  ): Promise<RecipeDiscoveryResponse> {
    return this.request<RecipeDiscoveryResponse>('/recipes/discover', {
      method: 'POST',
      token,
      body: request,
    })
  }

  getRecipe(token: string, recipeId: string): Promise<RecipeDetailResponse> {
    return this.request<RecipeDetailResponse>(`/recipes/${encodeURIComponent(recipeId)}`, {
      token,
    })
  }

  createShoppingList(token: string, request: ShoppingListCreateRequest): Promise<ShoppingList> {
    return this.request<ShoppingList>('/shopping-lists', {
      method: 'POST',
      token,
      body: request,
    })
  }

  listShoppingLists(token: string, status?: ShoppingListStatus): Promise<ShoppingListListResponse> {
    const params = new URLSearchParams()
    if (status) {
      params.set('status', status)
    }
    const query = params.toString()
    return this.request<ShoppingListListResponse>(`/shopping-lists${query ? `?${query}` : ''}`, {
      token,
    })
  }

  getShoppingList(token: string, listId: string): Promise<ShoppingList> {
    return this.request<ShoppingList>(`/shopping-lists/${encodeURIComponent(listId)}`, {
      token,
    })
  }

  updateShoppingListItem(
    token: string,
    listId: string,
    itemId: string,
    purchased: boolean,
  ): Promise<ShoppingListItem> {
    return this.request<ShoppingListItem>(
      `/shopping-lists/${encodeURIComponent(listId)}/items/${encodeURIComponent(itemId)}`,
      {
        method: 'PATCH',
        token,
        body: { purchased },
      },
    )
  }

  askAgent(token: string, messages: AgentMessage[]): Promise<AgentResponse> {
    return this.request<AgentResponse>('/agent/messages', {
      method: 'POST',
      token,
      body: { messages },
    })
  }

  private resolveFetcher(): FetchLike {
    if (this.fetchImpl) {
      return this.fetchImpl
    }
    if (typeof fetch === 'undefined') {
      throw new ApiRequestError(0, 'NETWORK_ERROR', '当前浏览器不支持网络请求。')
    }
    return fetch.bind(globalThis)
  }

  private async request<T>(path: string, options: RequestOptions = {}): Promise<T> {
    const headers: Record<string, string> = { Accept: 'application/json' }
    if (options.token) {
      headers.Authorization = `Bearer ${options.token}`
    }
    const init: RequestInit = {
      method: options.method ?? 'GET',
      headers,
      credentials: 'omit',
    }
    if (options.body !== undefined) {
      headers['Content-Type'] = 'application/json'
      init.body = JSON.stringify(options.body)
    }

    let response: Response
    try {
      response = await this.resolveFetcher()(`${this.baseUrl}/api/v1${path}`, init)
    } catch (error) {
      if (error instanceof ApiRequestError) {
        throw error
      }
      throw new ApiRequestError(0, 'NETWORK_ERROR', '无法连接后端服务，请确认后端已启动。')
    }

    if (!response.ok) {
      throw await toApiRequestError(response)
    }
    if (response.status === 204) {
      return undefined as T
    }
    try {
      return (await response.json()) as T
    } catch {
      throw new ApiRequestError(
        response.status,
        'INVALID_RESPONSE',
        '后端返回内容不是有效的 JSON。',
      )
    }
  }
}

export const cookingApi = new HttpCookingApi()

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function detailMessage(detail: unknown): string | null {
  if (!Array.isArray(detail)) {
    return null
  }
  const messages = detail
    .map((entry) => (isRecord(entry) && typeof entry.msg === 'string' ? entry.msg : null))
    .filter((message): message is string => message !== null)
  return messages.length > 0 ? messages.join('；') : null
}

async function toApiRequestError(response: Response): Promise<ApiRequestError> {
  let code = `HTTP_${response.status}`
  let message =
    response.status === 429 ? '请求过于频繁，请稍后重试。' : `请求失败（HTTP ${response.status}）`

  try {
    const payload: unknown = await response.json()
    if (isRecord(payload)) {
      const error = payload.error
      if (isRecord(error)) {
        if (typeof error.code === 'string') {
          code = error.code
        }
        if (typeof error.message === 'string') {
          message = error.message
        }
      } else {
        const validationMessage = detailMessage(payload.detail)
        if (validationMessage) {
          message = validationMessage
        }
      }
    }
  } catch {
    // Keep the fallback message when the error response is not JSON.
  }

  return new ApiRequestError(response.status, code, message)
}
