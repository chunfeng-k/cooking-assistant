# API 契约草案（V1）

Base URL：`/api/v1`

实现后以 FastAPI 生成的 OpenAPI 为机器可读契约；本文件描述接口语义和约束。接口、字段或状态发生变化时，必须同步更新本文件和 OpenAPI。

## 通用约定

- 请求和响应使用 JSON（UTF-8）。ID 为 UUID，对象自身的主键字段统一为 `id`，跨对象引用使用 `ingredient_id`、`recipe_id` 等名称。数量为十进制字符串；时间使用带时区的 ISO 8601 UTC 时间（以 `Z` 结尾）。
- 单位 token：`g`、`kg`、`ml`、`l`、`piece`。单位维度和换算规则见 [DOMAIN_RULES.md](DOMAIN_RULES.md)。
- 除 `POST /sessions` 外，所有接口都需要 `Authorization: Bearer <anonymous_session_token>`。缺少、无效或过期令牌返回 401。
- 所有用户资源按令牌所属用户隔离；访问其他用户的资源返回 404，不暴露资源是否存在。
- 所有修改用户数据的写接口（保存/修改/删除库存、创建/修改采购清单、删除会话）都由前端在用户明确确认后调用；Agent 不直接调用写接口。解析、推荐、匹配接口只读；发现接口可能保存 `draft` 菜谱候选，但不得改写用户数据。
- 允许的 `limit` 每个接口单独说明；没有分页游标的接口只接受 `limit`，不接收无限列表。
- 写接口的事务要么全部成功，要么全部回滚。

### 通用错误格式

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "请求参数不合法",
    "details": [
      { "field": "items[0].quantity", "reason": "known 数量必须大于等于 0" }
    ],
    "request_id": "uuid"
  }
}
```

- 400：请求格式错误（非法 JSON 等）。
- 401：`UNAUTHORIZED`，缺少或无效的匿名令牌。
- 404：`NOT_FOUND`，资源不存在或不属于当前用户。
- 409：`CONFLICT`，状态冲突或重复提交冲突。
- 422：`VALIDATION_ERROR`，字段/业务校验失败。
- 429：`RATE_LIMITED`，限流；响应带 `Retry-After`。
- 503：`EXTERNAL_SERVICE_UNAVAILABLE`、`AGENT_UNAVAILABLE` 或 `VIDEO_PROVIDER_UNAVAILABLE`。
- 500：`INTERNAL_ERROR`，不向客户端暴露内部堆栈或上游响应详情。

## 1. 会话

### POST /sessions

- 认证：不需要。
- 请求体：无或 `{}`。
- 响应 201：
```json
{
  "token": "opaque-random-session-token",
  "token_type": "Bearer",
  "idle_timeout_days": 90
}
```
- 令牌只在创建时返回一次；服务端只保存哈希。客户端丢失令牌后无法恢复旧数据。

### DELETE /sessions/current

- 认证：需要。
- 立即撤销当前令牌并级联删除该用户的库存、采购清单等数据。
- 响应 204，无响应体。

## 2. 标准食材

### GET /ingredients

查询参数：

- `q`：必填，食材名或别名，长度 1–100。
- `limit`：可选，默认 20，范围 1–50。

响应 200：
```json
{
  "items": [
    {
      "ingredient_id": "uuid",
      "canonical_name": "西红柿",
      "matched_alias": "番茄",
      "category": "vegetable",
      "default_unit": "piece"
    }
  ]
}
```
按标准名/别名匹配；排序需稳定。不自动创建食材。当前匹配为归一化后的包含匹配，精确匹配优先于包含匹配，同等级按标准名排序。

## 3. 食材解析与库存

### POST /ingredients/parse

- 认证：需要。
- 请求：
```json
{ "text": "鸡蛋2个、西红柿3个、猪肉300克" }
```
- `text` 长度 1–2000。
- 响应 200：
```json
{
  "items": [
    {
      "raw_text": "鸡蛋2个",
      "ingredient_id": "uuid",
      "name": "鸡蛋",
      "canonical_name": "鸡蛋",
      "quantity": "2",
      "unit": "piece",
      "amount_text": null,
      "quantity_status": "known",
      "status": "recognized",
      "candidates": [
        { "ingredient_id": "uuid", "canonical_name": "鸡蛋" }
      ],
      "confidence": 0.98
    },
    {
      "raw_text": "盐适量",
      "ingredient_id": "uuid",
      "name": "盐",
      "canonical_name": "盐",
      "quantity": null,
      "unit": null,
      "amount_text": "适量",
      "quantity_status": "unknown",
      "status": "recognized",
      "candidates": [
        { "ingredient_id": "uuid", "canonical_name": "盐" }
      ],
      "confidence": 0.9
    }
  ],
  "needs_review": false,
  "message": null
}
```
- `status`：`recognized`（可映射到标准食材且无明显歧义）、`needs_review`（需用户确认/选择）、`unrecognized`（无法映射）。
- `candidates` 包含解析器找到的全部标准食材匹配；无法识别时为空。名称匹配多个食材时，`ingredient_id` 和 `canonical_name` 为空，`status=needs_review`。
- `status` 不为 `recognized` 的项不得静默丢弃；`needs_review` 为 true 时，至少有一项需要用户处理。
- `confidence` 是解析器建议值，仅用于提示；不能作为跳过用户确认的依据。
- 响应只为候选；**不写入库存**。即使 `needs_review=false`，保存仍必须由用户显式发起 `POST /inventory/items`。
- 解析优先使用确定性词典和规则；对确定性无法识别的片段，可选用 DeepSeek 结构化兜底。LLM 输出必须通过 Pydantic Schema 校验，`ingredient_id` 只能由服务端词典映射到已有 Ingredient，不得自动创建食材。
- 种子支持常见通用调料别名（如 `油` → 食用油、`酱油` → 生抽）和无分隔连写拆分（如 `油盐醋` → 食用油、盐、醋）。LLM 兜底成功的响应会带 `message` 提示“部分食材由 AI 辅助理解，请确认”，其结果仍需用户确认。
- 对确定性解析和 LLM 映射后仍为 `unrecognized` 的项，可调用 DeepSeek Search 检索并用 LLM 研究新食材建议；成功时该项增加可选字段 `proposed_new_ingredient`：
  - `canonical_name`、`category`、`default_unit`、`aliases`、`reason`、`confidence`；
  - `verification`：`web_search`（附真实检索来源）或 `llm_only`（未检索到外部来源，仅为模型建议）；
  - `sources`：`title`、`url`（仅 https）、`retrieved_at`。
  该对象只是待确认建议，不代表食材已入库；**未确认前不创建 Ingredient、不写库存或确认种子库**。
- 数量、单位和模糊表达的规则见 `DOMAIN_RULES.md`。

### POST /ingredients/confirm

- 认证：需要。
- 用途：用户明确确认一个新食材建议后，创建标准食材、保存当前用户库存，并把确认项写入确认种子库。
- 请求：
```json
{
  "canonical_name": "腊肉",
  "category": "腌腊肉制品",
  "default_unit": "g",
  "aliases": ["腊猪肉"],
  "quantity": "500",
  "unit": "g",
  "quantity_status": "known",
  "expiry_date": null
}
```
- `quantity`、`unit`、`quantity_status` 的约束与库存保存一致；数量未知时 `quantity` 为空。
- 响应 201：
```json
{
  "ingredient_id": "uuid",
  "canonical_name": "腊肉",
  "category": "腌腊肉制品",
  "default_unit": "g",
  "aliases": ["腊猪肉"]
}
```
- 副作用：在同一事务中创建 Ingredient 和 IngredientAlias、保存当前用户库存、追加 `backend/seeds/confirmed_ingredients.json`。标准名或任一别名与现有食材冲突时返回 409 `CONFLICT`，不修改任何数据；确认种子库写入失败返回 503 `INGREDIENT_SEED_UNAVAILABLE` 并回滚。
- 该接口只能由用户在库存页或助手动作卡明确确认后调用；`/ingredients/parse` 本身不会调用它。

### POST /inventory/items

- 认证：需要。用户已确认库存内容。
- 请求：
```json
{
  "items": [
    {
      "ingredient_id": "uuid",
      "quantity": "2",
      "unit": "piece",
      "quantity_status": "known",
      "expiry_date": null
    },
    {
      "ingredient_id": "uuid",
      "quantity": null,
      "unit": null,
      "quantity_status": "unknown",
      "expiry_date": null
    }
  ]
}
```
- `items` 非空；同一批次内不允许重复 `ingredient_id`。
- `ingredient_id` 必须对应已有标准食材；不存在时返回 422 `VALIDATION_ERROR`，不自动创建食材。
- 数量状态不变量：`known` 时 `quantity` 和 `unit` 都必须存在；`unknown` 时 `quantity` 必须为 `null`（`unit` 可保留）。
- 返回的数量使用规范十进制字符串，去掉无意义的尾零。
- 保存语义是“设定最终数量”：同一用户同一食材已有记录时，覆盖数量、单位和数量状态；不是累加。
- `expiry_date` 只在请求中提供时更新；传 `null` 表示清空。对已有记录未提供该字段时保持原值。
- 响应 200（批量 upsert 的最终结果）：
```json
{
  "items": [
    {
      "id": "uuid",
      "ingredient_id": "uuid",
      "canonical_name": "鸡蛋",
      "quantity": "2",
      "unit": "piece",
      "quantity_status": "known",
      "expiry_date": null,
      "updated_at": "2026-12-18T10:00:00Z"
    }
  ]
}
```
- 保存前由确认界面提示“将覆盖已有数量/状态”。

### GET /inventory

- 认证：需要。
- 响应 200：
```json
{
  "items": [
    {
      "id": "uuid",
      "ingredient_id": "uuid",
      "canonical_name": "鸡蛋",
      "quantity": "2",
      "unit": "piece",
      "quantity_status": "known",
      "expiry_date": null,
      "updated_at": "2026-12-18T10:00:00Z"
    }
  ]
}
```

### PATCH /inventory/items/{item_id}

- 认证：需要。
- 只允许修改当前用户的库存项。
- 请求字段可省略；省略的字段不变。`quantity`、`unit`、`quantity_status` 属于数量状态相关字段，修改数量时必须提交完整一致的一组。`expiry_date` 可单独提交，传 `null` 表示清空。
```json
{
  "quantity": "3",
  "unit": "piece",
  "quantity_status": "known",
  "expiry_date": "2026-12-25"
}
```
- 响应 200：返回更新后的库存项（字段同 `GET /inventory`）。
- 资源不存在或不属于当前用户返回 404。

### DELETE /inventory/items/{item_id}

- 认证：需要；只允许删除当前用户的库存项。
- 响应 204。

## 4. 菜谱发现、匹配与推荐

### 匹配摘要对象

`POST /recipes/recommend` 的每一项和 `GET /recipes/{recipe_id}/match` 使用相同的匹配摘要结构：

- `match_status`：`ready` / `adaptable` / `missing_required` / `needs_confirmation`。
- `matched_ingredients`：直接满足的食材。
- `missing_required_ingredients`：不满足的必需食材（包括数量不足）。
- `missing_seasonings`：缺失或不足的调味料。
- `missing_optional_ingredients`：缺失或不足的可选食材。
- `needs_confirmation_ingredients`：因库存数量未知、单位不可兼容或菜谱用量未知而无法判定的食材。
- `substitutable_ingredients`：在缺失必需食材中，存在已审核替代食材的项和替代列表。
- 每个食材项至少包含 `ingredient_id`、`canonical_name`、`role`、`status`；`status` 取值为 `enough`、`insufficient`、`missing` 或 `needs_confirmation`。适用时包含 `required_quantity`、`unit`、`amount_text`、`inventory_quantity`、`inventory_unit`。`substitutable_ingredients` 的每项在上述结构之外增加 `substitutes`：
  - `substitutes` 列出当前库存中可用的已审核替代食材，每项包含 `ingredient_id`、`canonical_name`、`inventory_quantity`、`inventory_unit`；替代食材数量不参与换算或自动扣减。
  - 替代食材需要当前库存中存在且数量已知为正数；未审核或数量未知/为零的替代不进入可用替代列表。
  - `substitutable_ingredients` 中的项仍保留其直接匹配结果（通常为 `missing` 或 `insufficient`），不会从 `missing_required_ingredients` 中删除。
- `explanation` 为可读解释；V1 默认使用确定性模板，推荐/匹配接口可调用 DeepSeek 生成更自然的中文解释。LLM 只能替换 `explanation` 文本，不得改变结构化匹配字段、数量、替代关系或 `match_status`。
- LLM 解释失败、超时、输出非法、缺失未知或重复 `recipe_id` 时，保留确定性解释并返回 `degraded=true`。

状态与优先级见 `DOMAIN_RULES.md`，前端不得重新定义状态语义。

### POST /recipes/recommend

- 认证：需要。使用当前用户库存。
- 请求：
```json
{
  "limit": 10,
  "preferences": { "max_cooking_time_minutes": 30 }
}
```
- `limit` 默认 10，范围 1–50；`preferences` 可选。
- 推荐池只包含 `source_type=curated` 且 `verification_status=verified` 的菜谱。
- 推荐结果按 `ready` → `adaptable` → `needs_confirmation` → `missing_required` 排序，同状态按菜名和 id 稳定排序，再应用 `limit`。
- 提供 `preferences.max_cooking_time_minutes` 时，只保留烹饪时间已知且不超过上限的菜谱；时间未知的菜谱不进入该筛选结果。
- 响应 200：
```json
{
  "items": [
    {
      "id": "uuid",
      "name": "番茄炒蛋",
      "source_type": "curated",
      "verification_status": "verified",
      "match_status": "adaptable",
      "matched_ingredients": [],
      "missing_required_ingredients": [],
      "missing_seasonings": [],
      "missing_optional_ingredients": [],
      "needs_confirmation_ingredients": [],
      "substitutable_ingredients": [],
      "explanation": "主要食材具备，缺少可选小葱。"
    }
  ],
  "degraded": false
}
```
- LLM 不可用时仍返回确定性匹配结果；解释降级为确定性模板，`degraded=true`。

### POST /recipes/discover

- 认证：需要。
- 按菜名/菜品描述发现菜谱；先查内部标准菜谱，再按来源策略回退。请求：
```json
{ "query": "宫保鸡丁", "limit": 5 }
```
- `query` 长度 1–100；`limit` 默认 5，范围 1–10。
- 响应 200：
```json
{
  "candidates": [
    {
      "id": "uuid",
      "name": "宫保鸡丁",
      "source_type": "curated",
      "verification_status": "verified",
      "source": {
        "reference": "种子菜谱-2026-12",
        "url": null,
        "title": null,
        "retrieved_at": null,
        "extraction_status": "not_applicable"
      },
      "warning": null
    },
    {
      "id": "uuid",
      "name": "宫保鸡丁（AI 候选）",
      "source_type": "llm_generated",
      "verification_status": "draft",
      "source": {
        "reference": "deepseek:<configured-model>:prompt-v1",
        "url": null,
        "title": null,
        "retrieved_at": "2026-12-18T10:00:00Z",
        "extraction_status": "not_applicable"
      },
      "warning": "AI 生成/待确认"
    }
  ],
  "degraded": false,
  "message": null
}
```
- 候选 `id` 表示已保存菜谱的主键；若外部候选存在未匹配到标准食材的配料，则 `id=null` 且不保存为 `Recipe`。
- 候选包含 `pending_ingredients` 数组：列出未匹配到标准食材的配料名称；没有则为空数组。未匹配配料不会自动创建 Ingredient。
- 外部候选必须是 `draft`（或人工审核后的 `reviewed`），不得标记为 `verified`；UI 必须展示 `source_type`、`verification_status` 和 `warning`。
- 外部候选若无可用用量信息或未审核，后续匹配/清单不得给出精确数量。
- 经 Schema 校验的外部候选可以保存为 `draft` Recipe（供详情/后续引用），但不会进入推荐池；该保存不需要用户确认，因为它不修改用户数据。只有全部配料映射成功的候选才会保存。
- 来源顺序为 `curated` → `llm_generated` → `web_retrieved`；外部来源失败时继续尝试后续来源，返回 `degraded=true` 和明确说明，不编造候选。
- 网页候选的 `source.url`、`source.title` 来自 Search Provider 的真实返回；LLM 不生成或改写来源 URL。`retrieved_at` 和 `extraction_status` 随候选保存。
- 外部 Provider 不可用时返回已有结果和/或说明；`degraded=true`。`candidates=[]` 时 `message` 给出无结果提示。

### GET /recipes/{recipe_id}

- 认证：需要。
- 返回菜谱详情与配料；外部菜谱同时返回来源和审核信息。
- 响应 200：
```json
{
  "id": "uuid",
  "name": "宫保鸡丁",
  "description": null,
  "cuisine": null,
  "difficulty": null,
  "cooking_time_minutes": 30,
  "servings": 2,
  "source_type": "curated",
  "verification_status": "verified",
  "source": {
    "reference": "种子菜谱-2026-12",
    "url": null,
    "title": null,
    "retrieved_at": null,
    "extraction_status": "not_applicable"
  },
  "reviewed_by": "maintainer",
  "reviewed_at": "2026-12-15T00:00:00Z",
  "ingredients": [
    {
      "ingredient_id": "uuid",
      "canonical_name": "鸡胸肉",
      "quantity": "300",
      "unit": "g",
      "amount_text": null,
      "role": "required",
      "notes": null
    }
  ]
}
```
- 未审核菜谱仍需返回来源和审核状态，不能伪装为已验证。
- 不存在或当前用户不可见的菜谱返回 404。

### GET /recipes/{recipe_id}/match

- 认证：需要。使用当前用户库存，返回单个菜谱的匹配摘要（结构同推荐项，但字段 `id` 表示菜谱主键）。
- 响应 200 包含 `id`、`source_type`、`verification_status`、`match_status`、各类食材列表、`explanation` 和 `degraded`。
- LLM 解释失败时保留确定性 `explanation` 并设置 `degraded=true`；匹配状态、数量和替代关系不变。
- 只读；不创建采购清单或库存记录。

### POST /recipes/{recipe_id}/substitution-suggestions

- 认证：需要。用于菜谱存在缺失的必需食材时，让模型结合当前库存思考替代方案。前端在菜谱详情中由用户点击“让 AI 想想替代方案”触发。
- 请求：无请求体。
- 响应 200：
```json
{
  "recipe_id": "uuid",
  "recipe_name": "青椒肉丝",
  "suggestions": [
    {
      "missing_ingredient_id": "uuid",
      "missing_ingredient_name": "猪瘦肉",
      "required_quantity": "200",
      "unit": "g",
      "amount_text": null,
      "substitute_ingredient_id": "uuid",
      "substitute_ingredient_name": "鸡胸肉",
      "inventory_quantity": "500",
      "inventory_unit": "g",
      "reason": "鸡胸肉同为瘦肉，切丝后口感接近，适合快炒。",
      "confidence": 0.82
    }
  ],
  "degraded": false,
  "message": null
}
```
- 只允许引用当前菜谱的 `missing_required_ingredients` 和当前用户库存中数量状态为 known 且大于 0 的已有食材 ID；模型输出经 Pydantic Schema 校验，服务端还会过滤不存在的 ID、自我替代、重复项、已经采纳的替代关系和每种缺失食材超过 3 条的条目。
- 该接口只返回建议：**不写数据库、不写种子库、不改变 `match_status` 或 `substitutable_ingredients`**。没有缺失必需食材、没有可用候选或没有合理建议时返回空 `suggestions` 和 `message`；LLM 不可用时 `degraded=true` 并给出说明。
- 菜谱不存在返回 404；未认证返回 401。

### POST /ingredients/substitutions

- 认证：需要。用户在菜谱详情中明确点击“采纳并加入种子库”后调用。
- 请求：
```json
{
  "ingredient_id": "uuid",
  "substitute_ingredient_id": "uuid",
  "note": "鸡胸肉同为瘦肉，切丝后口感接近，适合快炒。"
}
```
- 响应 201：
```json
{
  "ingredient_id": "uuid",
  "ingredient_name": "猪瘦肉",
  "substitute_ingredient_id": "uuid",
  "substitute_ingredient_name": "鸡胸肉",
  "note": "鸡胸肉同为瘦肉，切丝后口感接近，适合快炒。",
  "source_reference": "用户采纳 AI 替代建议",
  "reviewed_by": "匿名会话用户",
  "reviewed_at": "2026-12-20T12:00:00Z"
}
```
- 服务端校验两个食材存在且不同，替代食材当前在用户库存中数量状态为 known 且大于 0；食材不存在返回 404，库存不可用返回 422。
- 成功后把规则 upsert 到 `backend/seeds/ingredient_substitutions.json`（`is_reviewed=true`、`reviewed_by="匿名会话用户"`、`source_reference="用户采纳 AI 替代建议"`、带时区的 `reviewed_at`），同步写入数据库，并立即参与当前用户后续匹配中的 `substitutable_ingredients` 提示。规则初始种子为空 `[]`。
- 与现有替代对重复时更新同一条规则；并发或唯一约束冲突返回 409；种子写入失败返回 503 并回滚数据库。未采纳的模型建议不会调用此接口，也不会落库。

## 5. 采购清单

### POST /shopping-lists

- 认证：需要。用户已确认菜谱和份数。
- 请求：
```json
{
  "recipe_id": "uuid",
  "servings": 2,
  "client_request_id": "uuid"
}
```
- `servings` 必填，整数 1–20；`client_request_id` 可选，用于防止重复创建。
- 响应 201：
```json
{
  "id": "uuid",
  "recipe_id": "uuid",
  "recipe_name": "宫保鸡丁",
  "status": "active",
  "source_servings": 2,
  "source_type": "curated",
  "verification_status": "verified",
  "items": [
    {
      "id": "uuid",
      "ingredient_id": "uuid",
      "canonical_name": "鸡胸肉",
      "role": "required",
      "required_quantity": "300",
      "unit": "g",
      "amount_text": null,
      "item_status": "to_buy",
      "reason": null,
      "purchased": false
    },
    {
      "id": "uuid",
      "ingredient_id": "uuid",
      "canonical_name": "盐",
      "role": "seasoning",
      "required_quantity": null,
      "unit": null,
      "amount_text": "适量",
      "item_status": "to_buy",
      "reason": null,
      "purchased": false
    }
  ],
  "optional_suggestions": [
    { "ingredient_id": "uuid", "canonical_name": "花生米", "status": "optional_missing" }
  ]
}
```
- `item_status`：`to_buy` / `needs_confirmation`；`needs_confirmation` 时 `required_quantity` 为空，`reason` 说明原因。
- `optional_suggestions[].status`：`optional_missing`（缺失或数量不足）或 `optional_needs_confirmation`（无法确定）；可选食材不进入 `items`，也不计入 `item_count`。
- 只包含未满足的必需食材和调味料；缺失的可选食材只进入 `optional_suggestions`。
- 未验证菜谱的所有清单项必须为 `needs_confirmation`（或按 `DOMAIN_RULES` 无法精确计算的项），不得返回精确数量。
- 相同 `client_request_id` 的重复请求返回已有清单；不重复创建。
- 响应中的结果是创建时快照；之后菜谱修改不改变已有清单。

### GET /shopping-lists

- 认证：需要。
- 查询参数：`status` 可选（`active` / `completed`）。
- 响应 200：
```json
{
  "items": [
    {
      "id": "uuid",
      "recipe_name": "宫保鸡丁",
      "status": "active",
      "source_servings": 2,
      "created_at": "2026-12-18T10:00:00Z",
      "item_count": 3
    }
  ]
}
```
- 只返回当前用户的清单摘要。

### GET /shopping-lists/{list_id}

- 认证：需要；只允许访问当前用户的清单。
- 返回完整清单和清单项（字段同创建响应）。
- 不存在或不属于当前用户返回 404。

### PATCH /shopping-lists/{list_id}/items/{item_id}

- 认证：需要；只允许修改当前用户的清单项。
- 请求：
```json
{ "purchased": true }
```
- 响应 200：返回更新后的清单项。V1 不通过此接口修改数量，也不自动更新库存。

## 6. 视频检索

### GET /videos/search

- 认证：需要。
- 查询参数：
  - `q`：搜索关键词，长度 1–100；与 `recipe_id` 至少提供其一；如果 `q` 为空且提供 `recipe_id`，后端使用菜谱名。
  - `limit`：默认 5，范围 1–20。
  - `recipe_id`：可选。
- 响应 200（Provider 有结果）：
```json
{
  "mode": "provider_results",
  "provider": "bilibili",
  "items": [
    {
      "result_kind": "video",
      "provider": "bilibili",
      "external_id": "real-id-from-provider",
      "title": "家常宫保鸡丁做法",
      "url": "https://provider.example/watch/real-id",
      "thumbnail_url": null,
      "channel_title": "示例频道",
      "published_at": null
    }
  ],
  "message": null
}
```
- 响应 200（回退到平台搜索跳转）：
```json
{
  "mode": "platform_search",
  "provider": "bilibili",
  "items": [
    {
      "result_kind": "search_page",
      "provider": "bilibili",
      "external_id": null,
      "title": "在哔哩哔哩搜索“宫保鸡丁”",
      "url": "https://search.bilibili.com/all?keyword=宫保鸡丁",
      "thumbnail_url": null,
      "channel_title": null,
      "published_at": null
    }
  ],
  "message": "视频接口暂不可用，已提供平台搜索入口。"
}
```
- 当前 V1 的 `bilibili` Provider 使用 DeepSeek Search 的 `site:bilibili.com` 结果过滤真实视频链接；无视频结果或 Provider 失败时返回 `mode=platform_search` 和官方搜索页。Provider 通过 DeepSeek Search 实现的认证、超时和限流由该 Search Provider 处理。
- 视频类结果（`result_kind=video`）的 `url` 必须来自 Provider 返回值，不能由 LLM 生成；回退链接必须标记为 `result_kind=search_page`。示例中的 `provider.example` 和 `real-id-from-provider` 仅为字段格式示意，实际值必须来自 Provider。
- 无结果时返回 200、空 `items` 和提示；Provider 失败且无回退时返回 503 `VIDEO_PROVIDER_UNAVAILABLE`。
- 所有外部链接必须为 https，并经过 scheme/host 校验。

## 7. Agent 助手

### POST /agent/messages

- 认证：需要。
- 请求：
```json
{
  "messages": [
    { "role": "user", "content": "我想做宫保鸡丁，还缺什么？" }
  ]
}
```
- `messages` 必填，最多 20 条；每条 `content` 长度 1–4000；只接受 `user` / `assistant` 角色；最后一条必须是 `user`。
- 服务端不保存对话。客户端负责保存并发送最近历史；服务端不信任客户端提供的 `system` / `tool` 消息。
- 响应 200：
```json
{
  "reply": "我可以帮你查看宫保鸡丁的菜谱和缺失食材。请确认下面这道菜谱。",
  "actions": [
    {
      "type": "show_recipe_candidates",
      "payload": { "candidates": [ { "id": "uuid", "name": "宫保鸡丁", "source_type": "curated", "verification_status": "verified" } ] }
    }
  ],
  "sources": [
    { "source_type": "curated", "title": null, "url": null, "retrieved_at": null }
  ],
  "degraded": false
}
```
- V1 `actions` 是 UI 建议，不是已执行的操作；支持的类型：
  - `propose_inventory_save`：待用户确认/修正的库存项；payload 字段与解析结果一致。
  - `show_recipe_candidates`：发现结果候选。
  - `show_recipe_match`：某菜谱的匹配摘要或跳转到匹配/详情页。
  - `propose_shopping_list`：待用户确认的采购清单预览（包含 `recipe_id`、`servings`）。
  - `show_video_search`：推荐菜谱后的视频教程建议入口（包含 `q` 或 `recipe_id`）。服务端根据 `recommend_recipes` 成功结果中的每道推荐菜补齐/规范化对应 action（`q` 为菜名、`recipe_id` 为菜谱 ID，同一推荐菜不重复；受响应 action 上限约束），不能只给第一道菜生成入口。前端将多个入口合并在同一张“视频教程”卡片中，分别显示“看『菜名』的视频教程”按钮；用户点击某道菜后把确认消息发回同一助手，由助手调用视频工具并返回真实链接，而不是跳转到独立视频搜索页面。
- 客户端必须让用户确认后，调用普通写接口；Agent 不直接调用写接口。所有 action 的 payload 必须经 Schema 校验。
- 当用户询问吃什么、推荐菜或根据库存推荐时，助手必须依据当前库存推荐具体菜谱；推荐后主动询问是否需要视频教程。推荐多道菜时，每道推荐菜都要有视频教程入口；只有用户点击某道菜确认后才调用视频工具查询该菜名，视频链接只能来自工具结果并由服务端 `sources` 返回。
- 助手可以调用只读 Tool（解析/库存查询/菜谱发现/推荐/匹配/视频），不能提供保存库存、修改库存或创建采购清单的工具。
- `sources` 展示来源类型和真实链接；未审核来源必须带 `warning` 或相应状态，不得伪装为已审核结果。
- LLM 不可用时返回 503 `AGENT_UNAVAILABLE`；核心业务 API 不受影响。工具失败但助手仍能回答时，`degraded=true` 并在 `reply` 中说明。
- 限流同其他业务接口；超限返回 429。

## 8. 数量与幂等补充

- `POST /inventory/items` 是批量 upsert（设定最终数量），同一内容重复提交结果一致；不产生重复库存行。
- `POST /shopping-lists` 通过 `client_request_id` 防止客户端重复提交；没有该字段时，服务端仍应保证事务完整。
- 所有数量均为字符串形式；`null` 表示未知/不适用，不能与 `0` 混淆。
- `recipe_id`、`ingredient_id`、`list_id`、`item_id` 如果是随机 UUID，不得作为权限依据；权限只由匿名令牌对应的用户决定。
