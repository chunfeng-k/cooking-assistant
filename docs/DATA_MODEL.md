# 核心数据模型（V1）

## 0. 约定

- 主键使用 UUID；时间使用带时区的 UTC 时间（`timestamptz`）。
- 数量使用 `Numeric`/`Decimal`，API 以十进制字符串传输；禁止用浮点数表示库存重量、体积或数量。
- 枚举值以本文件为准；`source_type` 统一为 `curated / llm_generated / web_retrieved`，`verification_status` 统一为 `draft / reviewed / verified`。
- 删除行为在括号中注明；匿名用户删除采用级联删除，食材被菜谱或清单引用时默认禁止删除。
- 领域规则和状态优先级见 [DOMAIN_RULES.md](DOMAIN_RULES.md)。

## 1. Ingredient

标准食材字典。

- id: UUID
- canonical_name: 标准名称，唯一，非空
- category: 分类，可空
- default_unit: 默认单位（标准 token，可空）
- created_at / updated_at

`default_unit` 只允许标准单位 token（g、kg、ml、l、piece）。中文别名和“个/只/枚”等映射规则见 `DOMAIN_RULES.md`。

用户确认的新食材同样使用 `Ingredient` / `IngredientAlias` 持久化；确认 API 会在同一事务中保存当前用户库存，并把该食材的标准名、类别、默认单位和别名追加到 `backend/seeds/confirmed_ingredients.json`。该确认种子文件与 `ingredients.json` 一并由种子导入加载；解析阶段产生的 `proposed_new_ingredient` 只是响应中的建议，不写入数据库。

## 2. IngredientAlias

- id: UUID
- ingredient_id: FK Ingredient（删除食材时禁止删除/受保护）
- alias: 用户可输入的别名
- normalized_alias: 归一化后的别名（去除首尾空白、统一全半角和大小写）
- locale: 语言/地区，非空
- created_at

约束：`unique(normalized_alias, locale)`。应用层负责归一化，确保同一别名映射到同一个标准食材。

## 3. IngredientSubstitution

已审核的食材替代关系。V1 中替代只用于提示，不自动换算或扣减数量。

- id: UUID
- ingredient_id: 被替代的标准食材
- substitute_ingredient_id: 替代食材（必须不同于 ingredient_id）
- note: 使用说明，可空
- source_reference: 来源说明，可空
- is_reviewed: 是否经人工审核，默认 false
- reviewed_at / reviewed_by: 审核时间、审核人，可空
- created_at / updated_at

约束：`unique(ingredient_id, substitute_ingredient_id)`；`ingredient_id <> substitute_ingredient_id`。未审核记录不参与匹配状态判定。

替代规则种子为 `backend/seeds/ingredient_substitutions.json`，初始为空。模型按需生成的替代建议不写入本表；只有用户在菜谱详情中明确采纳后，才追加/更新 `is_reviewed=true` 的种子记录（审核人记为匿名会话用户，来源为采纳 AI 替代建议），并由导入逻辑同步为本表记录。

## 4. User

V1 的匿名用户。只保存令牌哈希，不保存明文令牌。

- id: UUID
- display_name: 可空
- anonymous_token_hash: 唯一、不可逆的令牌哈希；V1 创建会话时必须存在
- token_created_at: 令牌签发时间
- last_active_at: 最近活动时间；用于 90 天不活动过期清理
- created_at

不保存：令牌明文、对话消息、解析原文。用户删除时，库存、采购清单等属于该用户的数据级联删除。

## 5. UserInventory

- id: UUID
- user_id: FK User（级联删除）
- ingredient_id: FK Ingredient（删除食材时禁止）
- quantity: `Numeric`，可空
- unit: 标准单位 token，可空
- quantity_status: `known / unknown`
- expiry_date: Date，可空
- created_at / updated_at

约束：

- `unique(user_id, ingredient_id)`：同一用户同一食材只有一条记录。
- `quantity_status = 'known'` 时必须满足：`quantity IS NOT NULL AND unit IS NOT NULL`。
- `quantity_status = 'unknown'` 时必须满足：`quantity IS NULL`（单位可以保留）。
- 保存为设定最终数量的语义，不是累加；确认页需提示覆盖影响。

## 6. Recipe

- id: UUID
- name: 菜谱名
- description / cuisine / difficulty: 可空
- cooking_time_minutes: 整数，可空
- source_type: `curated / llm_generated / web_retrieved`
- source_reference: 来源引用或生成信息（curated 的来源说明、LLM 的 Provider/模型/提示词版本等），可空
- source_url / source_title: 真实来源 URL 和标题，网页检索时为必填
- retrieved_at: 检索/生成时间，可空
- extraction_status: `not_applicable / extracted / partial / failed`，默认 `not_applicable`
- verification_status: `draft / reviewed / verified`
- reviewed_by / reviewed_at: 人工审核人和审核时间，可空
- servings: 菜谱份数，正整数、可空（外部未提取到份数时为空）
- created_at / updated_at

约束与规则：

- `web_retrieved` 必须保存真实 `source_url`、`source_title`、`retrieved_at` 和 `extraction_status`；URL 不得由 LLM 生成。
- `curated` 种子入库前必须经过人工审核；人工审核记录审核人/时间。V1 不提供后台审核 UI。
- 只有 `source_type = curated` 且 `verification_status = verified` 的菜谱进入库存推荐池。
- 外部候选（`llm_generated` / `web_retrieved`）为 `draft` 时可保存，供详情和用户选择，不得自动进入推荐池或标为 `verified`。
- 未验证菜谱的采购清单不能生成精确数量。
- 主要索引：`(source_type, verification_status)`；`name` 可按需加索引。

## 7. RecipeIngredient

- id: UUID
- recipe_id: FK Recipe（级联删除）
- ingredient_id: FK Ingredient（删除食材时禁止）
- quantity: Numeric，可空
- unit: 标准单位 token，可空
- amount_text: 非数值用量文本，可空（例如“适量”“少许”）
- role: `required / optional / seasoning`
- notes: 可空
- created_at / updated_at

约束与规则：

- 有数值数量时必须同时有单位；定性用量使用 `amount_text`；两者都为空表示用量未知。
- 数量/单位必须符合 `DOMAIN_RULES.md` 的单位维度规则。
- 食材必须映射到已有 Ingredient；外部候选无法映射时先标记待确认，不自动创建食材。
- 替代关系使用 IngredientSubstitution，不在本表内用分组代替。

## 8. ShoppingList

- id: UUID
- user_id: FK User（级联删除）
- recipe_id: FK Recipe（菜谱删除时置空；清单保留快照）
- recipe_name_snapshot: 创建时的菜谱名
- client_request_id: UUID，可空
- source_servings: 创建时的请求份数，正整数
- recipe_source_type: 创建时的来源类型快照
- recipe_verification_status: 创建时的审核状态快照
- recipe_servings_snapshot: 创建时的菜谱份数快照，正整数、可空
- optional_suggestions: JSON 数组，保存创建时的可选食材建议快照（`ingredient_id`、`canonical_name`、`status`）；不进入采购清单项或 `item_count`
- status: `active / completed`
- created_at / updated_at

约束与规则：

- `unique(user_id, client_request_id)`（只在客户端提供时生效）用于防止重复创建。
- 清单保存来源份数、来源类型、审核状态和计算结果的快照；之后修改菜谱不影响已创建清单。
- 清单创建不自动修改库存；勾选购买状态也不自动修改库存。

## 9. ShoppingListItem

- id: UUID
- shopping_list_id: FK ShoppingList（级联删除）
- ingredient_id: FK Ingredient（删除食材时禁止）
- role: 菜谱角色快照（required / seasoning；可选食材仅出现在建议中，不默认成项）
- required_quantity: Numeric，可空；已知缺失数量（基本单位）
- unit: 基本单位 token，可空
- amount_text: 定性用量文本，可空（例如“适量”）
- item_status: `to_buy / needs_confirmation`
- reason: 可空枚举：`inventory_quantity_unknown`、`unit_incompatible`、`recipe_quantity_unknown`、`recipe_unverified`、`servings_unknown`
- purchased: Boolean，默认 false
- note: 可空
- created_at / updated_at

约束与规则：

- 定量且可计算的缺失量使用 `required_quantity` + `unit`；定性待购项使用 `amount_text`、数量为空。
- 需要确认的项不返回精确缺失数量，并在 `reason` 中说明原因。
- 同一食材缺失量按基本单位汇总；同一食材出现不可换算单位时，该项标记 `needs_confirmation`。
- `purchased` 只记录购买状态，不自动修改库存。

## 10. RecipeDiscovery / 审核相关

V1 不单独建候选表：通过校验且全部配料已映射的外部候选以 `Recipe` 的 `draft` 记录保存，带来源元数据，供发现接口引用；无法映射配料的候选不保存，只在发现响应中返回待确认信息和警告。没有后台审核界面；审核记录通过 `reviewed_by` / `reviewed_at` 保存，人工审核在 V1 通过维护者评审种子数据/数据记录完成。

## 11. Video

V1 可以不长期保存搜索结果；需要缓存时再建表。

- id: UUID
- recipe_id: 可空
- provider: 平台/Provider 标识
- external_video_id: 可空
- title
- url
- thumbnail_url: 可空
- channel_title: 可空
- published_at: 可空
- retrieved_at

如果缓存，必须遵守平台条款、存储期限和来源展示要求；搜索接口的 `result_kind` 必须区分具体视频与平台搜索链接。

## 12. 不持久化的数据（V1）

- 对话消息：由客户端保存，服务端不存表；对话仅通过 `POST /agent/messages` 的无状态请求处理。
- 解析原文：V1 不单独保存解析记录。若后续需要排错或评估，需先定义脱敏、保留期和访问控制的 ADR。
- 明文会话令牌：只在签发时返回客户端，服务端只保存哈希。

## 13. 关键约束汇总

- 数量字段使用 `Decimal/Numeric`；不伪造精确值。
- 不同维度不能直接换算；质量与体积换算需要食材密度数据，V1 不推断。
- 标准食材通过 `ingredient_id` 关联；用户原始文本在解析响应和确认界面中保留，但不自动转成食材记录。
- 所有用户资源按 `user_id` 隔离；越权访问按不存在处理。
- 所有数据库结构变更必须通过 Alembic migration。
- 删除/更新库存、采购清单等数据时考虑事务和并发一致性；重复确认不应产生重复数据。
