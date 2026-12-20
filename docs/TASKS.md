# 开发任务清单（按依赖排序）

状态：`[ ]` 待办、`[x]` 完成。一次只领取一个小任务；完成后更新状态。

说明：任务 ID 保持稳定，编号不表示执行顺序；请按本文档的章节顺序执行。新增任务使用未占用的编号。每个 Milestone 的“退出条件”是该阶段进入下一阶段的门槛；未满足时不要开始依赖它的任务。领域规则以 [DOMAIN_RULES.md](DOMAIN_RULES.md) 为准。

## Milestone 0 — 工程基础与关键决策

- [x] T001 创建仓库目录和 README。  
  验收：目录结构与 README 一致；README 中的文档链接有效；本地启动步骤与后续实现一致。
- [x] T002 初始化 FastAPI 应用和健康检查 `/health`。  
  验收：本地和容器启动后 `GET /health` 无鉴权返回 200 及 `{"status":"ok"}`。
- [x] T003 初始化 React + TypeScript + Vite。  
  验收：开发服务器可访问；`npm run build` 通过。
- [x] T004 配置 PostgreSQL、Docker Compose 和 `.env.example`。  
  验收：一条命令启动前后端和数据库；数据库健康检查通过；`.env.example` 覆盖数据库、LLM、搜索、视频、外部调用超时、限流、Agent 步数/历史限制和会话 TTL 配置；`.env` 被忽略。
- [x] T005 配置 Ruff、mypy、pytest、ESLint、Prettier、Vitest。  
  验收：后端 Ruff/mypy/pytest 与前端 lint/format/typecheck/Vitest 命令可运行；README、TESTING 与任务中的命令一致；mypy 作为后端阻塞门禁（V1 覆盖 `app/`）。
- [x] T006 配置 GitHub Actions。  
  验收：PR 自动运行后端 Ruff/format/mypy/pytest、前端 lint/typecheck/test/build；配置 PostgreSQL 服务；Alembic upgrade 步骤在 T011 提供 `alembic.ini` 后自动生效；任一失败阻塞合并。
- [x] T007 记录并确认 V1 交互入口、写入确认、Agent 会话与匿名会话决策。  
  验收：ADR-0003 已列入仓库；PRD、ARCHITECTURE、API_CONTRACTS、DOMAIN_RULES、TASKS、README 中的 Agent 入口、客户端会话、写入确认、Tool 边界和匿名令牌方案一致。
- [x] T009 完成联网菜谱检索的 Search Provider 选型与合规验证。  
  验收：记录候选 Provider 的可用性、条款、费用、配额及元数据存储许可；确定一个可用 Provider 或明确记录无可用方案；必要时按决策延期 `web_retrieved` 并同步 PRD/TASKS。  
  决策（2026-12-19）：选用 DeepSeek Search API（复用现有 DeepSeek API Key）；Search/Fetch 按成功请求计费，账户级 QPS 以官方文档为准；V1 只保存必要的来源元数据和来源快照，不长期缓存完整正文。详见 ADR-0004。
- [x] T050 完成 Bilibili 视频搜索可行性与替代方案验证（抖音已移除）。  
  验收：核实 Bilibili 官方搜索/展示接口的授权、配额、条款和地区限制；验证通用搜索发现 B 站视频的可行性；输出验证记录和替代路径。  
  验证（2026-12-19）：Bilibili 官方公开关键词搜索能力未确认，暂不申请官方授权；改用 DeepSeek Search API 的 B 站结果并保留官方搜索页回退；抖音已由产品决定移除。详见 ADR-0004。
- [x] T073 形成视频 Provider 接入决策记录。  
  验收：确定首个视频 Provider 和回退顺序；明确具体视频结果与平台搜索跳转链接的区分、UI 标识和 PRD 验收；VIDEO_PROVIDERS、PRD 与 API 契约同步。  
  决策（2026-12-19）：首个 Provider 为 `bilibili`（DeepSeek Search 站内结果过滤），失败或无结果回退 Bilibili 官方搜索页 `search_page`；不使用 `dsh-web-scout` 作为生产依赖。

Milestone 0 退出条件：T007 确认；T009、T050、T073 均有书面结论；若视频平台都不可用，回退方案已纳入验收标准；若搜索 Provider 不可用，`web_retrieved` 已在范围内明确处理。

## Milestone 1 — 数据基础、单位与种子数据

- [x] T010 创建 Ingredient、IngredientAlias、User、UserInventory ORM 模型。  
  验收：字段、唯一约束和数量状态约束符合 DATA_MODEL；User 只保存匿名令牌哈希、不保存明文；数量使用 Decimal/Numeric。
- [x] T012 创建 Recipe、RecipeIngredient、IngredientSubstitution 模型。  
  验收：包含来源与审核字段、`role`、数值/定性用量表示、替代约束；符合 DATA_MODEL；不使用 `substitution_group` 代替替代关系。
- [x] T011 配置 Alembic 首个 migration。  
  验收：从空数据库执行 `alembic upgrade head` 成功；CI 执行迁移；初始 schema 包含 T010/T012 的模型与约束。
- [x] T014 实现 Repository 和基础 CRUD 测试。  
  验收：基础查询/写入/事务测试通过；唯一约束和外键错误可预期；Repository 不包含业务规则。
- [x] T030 实现单位维度与换算模块。  
  验收：支持 g/kg、ml/l、piece 的维度换算；使用 Decimal；支持明确的中文单位（克/千克/公斤/斤/两、毫升/升、个/只/枚）；不明确的“勺/碗/把/适量”不猜测；不同维度不换算；测试覆盖 DOMAIN_RULES 第 1 节。
- [x] T013 准备首批人工审核的种子食材和菜谱数据。  
  验收：至少 50 个标准食材、20 道已审核菜谱；每道菜谱有来源说明、食材角色、用量/定性用量和份数；`curated` 种子数据全部为 `verified`；种子可重复执行且可 diff；审核人和审核时间可追溯。  
  审核记录（2026-12-18）：20 道菜谱由 `chunfeng-k` 审核，全部标记为 `verified`；审核时间 `2026-12-18T11:34:20Z`。

Milestone 1 退出条件：迁移可从空库重建；单位与种子数据测试通过；数据层不依赖外部服务。

## Milestone 2 — 匿名会话、食材解析与库存

- [x] T008 实现匿名会话签发、认证依赖和数据隔离。  
  验收：`POST /sessions` 生成高熵随机令牌，数据库只保存哈希；业务接口通过 Bearer 令牌识别用户，无效/过期返回 401；所有用户资源按令牌用户过滤；不接受客户端 `user_id`；`DELETE /sessions/current` 级联删除数据并撤销令牌；令牌不写日志。
- [x] T081 实现外部调用安全与可靠性基线。  
  验收：外部 HTTP 调用具备连接/读取超时、有限重试和降级；网页抓取仅允许 https，拒绝私网/保留地址和非法重定向，限制响应大小；匿名请求限流并返回 429/Retry-After；密钥不进入日志；提示注入防护规则落地；测试覆盖。  
  实现（2026-12-19）：新增安全 HTTPS 客户端（超时、有限重试、仅 https、拒绝私网/保留地址和非法重定向、响应大小限制）、API 限流中间件（429/Retry-After）及外部内容不可信包装；当前限流为单进程内存实现，多实例部署需替换为共享存储。
- [x] T020 定义 IngredientParseResult Pydantic Schema。  
  验收：包含原始文本、ingredient_id（可空）、名称、标准名、数量、单位、数量状态、解析状态、候选和 confidence；`needs_review` 规则明确；无法识别项不被静默丢弃；解析不写库。  
  实现（2026-12-19）：新增 `IngredientParseResult`、`IngredientParseItem` 和候选 Schema；`needs_review` 在任一解析项不是 `recognized` 时为 true。
- [x] T021 实现食材文本解析 Provider 接口和实现。  
  验收：确定性词典/别名/规则优先；LLM 仅作可选补充且输出经过 Schema 校验；区间、模糊量、未知单位标记 `needs_review` 或未知；不保存库存；测试覆盖中文单位、别名和未知项。  
  实现（2026-12-19）：新增 `IngredientParseProvider` 接口和确定性词典/别名/规则 Provider；接入 `POST /api/v1/ingredients/parse`，测试覆盖中文数量/单位、别名、区间、模糊量、未知食材和歧义候选。2026-12-20 增强：种子补充 `油` → 食用油、`酱油` → 生抽 别名，支持无分隔连写拆分（如 `油盐醋`）；确定性规则仍无法识别的片段改用 DeepSeek 结构化兜底，输出经 Schema 校验且由服务端词典映射，不自动保存库存或创建食材；库存页和 Agent 的 parse_ingredients 工具都使用该服务。
- [x] T025 实现标准食材查询接口。  
  验收：`GET /ingredients` 支持 q/limit；按标准名和别名匹配并稳定排序；需要令牌；参数越界返回 422；不自动创建食材。  
  实现（2026-12-19）：新增 `GET /api/v1/ingredients`，支持标准名/别名归一化包含匹配，精确匹配优先并按标准名稳定排序；需要 Bearer 鉴权，不自动创建食材。
- [x] T022 实现解析结果确认保存接口。  
  验收：只有用户显式确认的 `POST /inventory/items` 才写入；校验 ingredient_id、数量和单位的一致性；同一用户同一食材为“设定最终数量”的 upsert；不自动由解析接口触发保存；重复提交不产生重复库存行。  
  实现（2026-12-19）：新增 `POST /api/v1/inventory/items`，支持批量最终数量 upsert、重复/未知食材校验、数量状态不变量和 `expiry_date` 省略/清空语义；写入前先完成全部校验。
- [x] T023 实现库存查询、更新、删除 API。  
  验收：`GET /inventory`、`PATCH /inventory/items/{id}`、`DELETE /inventory/items/{id}` 符合契约；PATCH 保持数量状态不变量；只能操作当前用户资源，越权返回 404；测试覆盖。  
  实现（2026-12-19）：新增库存查询、单项更新和删除接口；PATCH 只允许 expiry 单独更新或完整的数量状态三元组；跨用户资源返回 404。
- [x] T024 实现别名归一化和解析异常测试。  
  验收：别名映射到同一个标准食材；解析异常项有明确状态；至少 20 条预设输入测试（含歧义、未识别、未知数量、中文单位）；无法识别项不得被丢弃或静默猜成精确值。  
  实现（2026-12-19）：新增 22 组种子目录预设输入，并补充别名同一标准食材、歧义候选、未知单位不猜测等专项测试；未识别项保留在结果中。
- [x] T074 实现匿名会话缺失、重置和跨用户隔离测试。  
  验收：无/无效/过期令牌返回 401；跨用户读取、修改、删除库存返回 404；删除会话后旧令牌失效、数据被级联删除；越权测试覆盖。采购清单的隔离测试在 T043 中补齐。  
  实现（2026-12-19）：覆盖库存接口缺失/无效/过期令牌 401、跨用户列表隔离及修改/删除 404（库存列表无单项读取接口，按用户过滤）、会话删除级联清理和旧令牌失效、新会话数据重置。

Milestone 2 退出条件：无 LLM 条件下完成文本解析到用户确认保存；跨用户隔离测试全部通过；无越权访问；外部调用安全基线（超时、限流、URL 校验）已建立。

## Milestone 3 — 菜谱发现、匹配与推荐

- [x] T069 接入 DeepSeek Provider Adapter。  
  验收：模型名/密钥/超时来自配置；结构化输出经 Pydantic 校验；Mock Provider 测试成功、超时、错误和无密钥场景；不硬编码凭据；不记录密钥。  
  实现（2026-12-19）：新增 `DeepSeekLLMClient`，使用 OpenAI 兼容的 `/chat/completions` 和 JSON Output，输出通过传入的 Pydantic Schema 校验；支持超时、有限重试和明确 Provider 错误；测试覆盖成功、超时、非法输出、鉴权失败、无密钥和无模型。
- [x] T075 定义 RecipeDiscoveryService 的输入/输出 Schema 与来源策略接口。  
  验收：Schema 和 SourceStrategy/Provider 接口明确；可脱离 Agent 和服务端会话，通过 Fake Repository/Provider 单元测试；来源、审核和元数据字段完整。  
  实现（2026-12-19）：新增 `RecipeDiscoveryQuery`、`RecipeCandidate`、`RecipeDiscoveryResult` 和来源元数据 Schema；定义 Repository、CandidateProvider、SourceStrategy 接口，并实现使用 Fake Repository 可测试的 `CuratedRecipeProvider`。
- [x] T070 实现菜谱来源策略。  
  验收：实现 curated / llm_generated / web_retrieved 来源策略和回退顺序；来源类型和元数据正确；外部候选保持 draft，不得自动 verified；测试 fallback 顺序。  
  实现（2026-12-19）：新增 LLM 与网页菜谱 Provider、`OrderedRecipeSourceStrategy` 和 `RecipeDiscoveryService`；按 curated → LLM → 网页顺序回退，来源失败时继续回退并标记 `degraded`；外部新候选只保存为 `draft`，测试覆盖顺序、失败回退、无结果和数量限制。
- [x] T071 实现联网菜谱检索适配层。  
  验收：仅使用 T009 确定的合规 Search Provider；保存真实来源 URL、标题、检索时间和提取状态；不把 LLM 生成的 URL 当来源；遵守条款和抓取限制；失败/超时按决策降级。  
  实现（2026-12-19）：网页 Provider 仅使用 DeepSeek Search 适配器获取带正文的检索结果；来源 URL/标题取自 Search 返回值，检索时间由服务端记录，LLM 只做正文提取且不生成 URL；正文按不可信内容包装并截断，搜索/提取失败抛出降级错误。
- [x] T072 实现菜谱候选字段校验和人工确认状态机。  
  验收：候选统一 Schema 校验；配料映射到已有 Ingredient，未知配料标为待确认且不自动建食材；状态只允许 draft/reviewed/verified；任何用户 API 或 Agent 路径都不能把外部候选转为 verified；审核记录审核人/时间；V1 不提供后台审核 UI。  
  实现（2026-12-19）：新增 `RecipeProposal` Schema 和 `RecipeCandidateValidator`；配料按标准名/别名映射，未知或歧义配料进入 `pending_ingredients` 且候选不落库、不创建食材；新外部候选固定为 `draft`，审核字段为空；V1 无审核 API/UI，现有 curated 审核记录保留在种子数据中。
- [x] T076 实现 RecipeDiscoveryService 的 V1 顺序和降级。  
  验收：优先 curated，按需回退到 llm_generated / web_retrieved；外部失败不编造结果；外部候选不进入推荐池；来源标记、审核状态和元数据正确；Fake Provider 测试覆盖。  
  实现（2026-12-19）：服务按来源顺序编排 Provider；来源错误转成明确降级信息，无结果时返回空候选和提示；外部候选只写 `draft`，不会进入 curated+verified 推荐池；Fake Provider 测试覆盖顺序、降级、无结果和 limit。
- [x] T077 实现按需 AI 食材替代建议、用户采纳与种子入库。
  验收（2026-12-20 产品调整）：替代规则种子初始为空；菜谱缺少必需食材时可按需调用 LLM 基于当前库存生成替代建议；建议经 Schema 校验且只引用提供的库存食材 ID，未采纳不写库、不改变匹配状态；用户明确采纳后才写入经审核的 IngredientSubstitution 种子并立即用于后续匹配；测试覆盖建议过滤、降级、采纳和匹配更新。
  实现（2026-12-19）：匹配服务已支持读取已审核替代关系并返回可替代项；未审核替代不参与判定，替代数量不换算、不扣减。2026-12-20：新增 `ingredient_substitutions.json`、`IngredientSubstitutionSeed`、引用/重复/审核元数据校验、幂等导入与移除规则清理，并接入 `python -m app.seed`。产品调整后：新增 DeepSeek 替代建议 Provider、`POST /api/v1/recipes/{recipe_id}/substitution-suggestions` 和 `POST /api/v1/ingredients/substitutions`；菜谱详情可按需让模型基于当前库存候选给出建议，只有用户采纳才写入已审核规则和确认种子并立即参与匹配；种子初始为空 `[]`。
- [x] T031 实现 required/optional/seasoning 匹配规则。  
  验收：按 DOMAIN_RULES 判定每条食材需求和菜谱整体状态（ready/adaptable/missing_required/needs_confirmation）及优先级；可选食材缺失不阻断可制作；未知数量/单位不兼容/用量未知为需确认；测试覆盖所有状态。  
  实现（2026-12-19）：新增纯函数匹配引擎，覆盖定量/定性/未知用量、单位换算、未知库存、单位不兼容、必需/调味料/可选角色及四种整体状态优先级；未审核菜谱的定量需求按需确认处理，并保留明确缺失必需食材的判定。
- [x] T032 实现库存与菜谱匹配 Service。  
  验收：使用标准食材 ID、单位换算和 Decimal；不依赖 LLM；可在无 LLM 环境单测；输出每项结果和菜谱整体状态。  
  实现（2026-12-19）：新增 `RecipeMatchingService`，按标准食材 ID 加载当前用户库存、菜谱和已审核替代规则，使用 Decimal/基本单位计算；匹配引擎与数据库、LLM 解耦，可在无 LLM 环境单测。
- [x] T033 实现推荐 API 和单菜谱匹配查询 API。  
  验收：`POST /recipes/recommend` 只返回 curated+verified 菜谱；`GET /recipes/{id}/match` 返回同一匹配摘要结构；字段符合 API 契约；LLM 不可用时仍能返回确定性结果。  
  实现（2026-12-19）：新增 `POST /api/v1/recipes/recommend` 与 `GET /api/v1/recipes/{recipe_id}/match`；推荐池只查询 curated+verified，支持 `limit`、可选烹饪时间偏好和稳定排序；解释使用确定性模板，不依赖 LLM。
- [x] T034 编写匹配边界和回归测试。  
  验收：覆盖库存充足/不足/缺失、未知数量、单位不兼容、可选缺失、替代、用量未知、无库存、无菜谱、优先级冲突。  
  实现（2026-12-19）：新增纯匹配引擎单元测试和 API 集成测试，覆盖充足/不足/缺失、kg/g 与 l/ml 换算、未知库存、单位不兼容、可选/调味料缺失、定性/未知用量、未审核菜谱、已审核/未审核替代、无库存、空推荐池、推荐池过滤、参数校验和跨用户库存隔离。
- [x] T035 接入 LLM 生成推荐解释（不参与最终数量计算）。  
  验收：解释与确定性匹配结果一致；LLM 失败/超时/输出非法时使用确定性模板；不得生成或修正数量、替代关系或匹配状态。  
  实现（2026-12-19）：新增 `DeepSeekRecipeExplainer` 和仅包含 `recipe_id`/`explanation` 的响应 Schema；推荐与单菜谱匹配在确定性结果生成后按 id 替换解释文本，结构化匹配字段保持不可变；LLM 失败、超时、非法输出、缺失/未知/重复 id 均回退确定性解释并设置 `degraded=true`；提示词不向模型提供数量字段，且匹配摘要按不可信内容包装。
- [x] T078 实现菜谱发现 API。  
  验收：`POST /recipes/discover` 按菜名先查 curated，再按策略回退；返回来源、审核状态和警告；外部失败给出降级说明；外部候选不得标 verified；可与详情、匹配和采购清单串联。  
  实现（2026-12-19）：新增 `POST /api/v1/recipes/discover`，返回候选、来源元数据、审核状态、警告、待确认配料和降级信息；外部候选保存时提交事务；新增 `GET /api/v1/recipes/{recipe_id}` 详情接口，已保存的外部 `draft` 可继续用于匹配和采购清单，测试覆盖 curated 优先、外部降级、未授权和参数校验。

Milestone 3 退出条件：无 LLM/无外部 Provider 时推荐闭环仍可运行；外部候选有明确来源与审核状态；匹配规则测试通过。

## Milestone 4 — 采购清单

- [x] T040 实现目标菜品配料与库存比较。  
  验收：按 requested_servings / recipe_servings 缩放；按标准 ID 和兼容单位比较；未审核菜谱、用量未知、数量未知、单位不可兼容均标记需确认且不给精确数；结果符合 DOMAIN_RULES 第 6 节。  
  实现（2026-12-19）：新增纯函数采购计划器，按标准食材 ID 分组、Decimal 缩放和基本单位换算；处理定量、定性、未知用量、未审核菜谱、菜谱份数未知、库存未知、单位不兼容、同食材汇总和可选食材建议，缺失量四舍五入到 4 位小数。
- [x] T041 实现 ShoppingList / ShoppingListItem 模型与迁移。  
  验收：字段包含来源快照、来源份数、item_status、reason、purchased 和 client_request_id 去重约束；删除/级联行为符合 DATA_MODEL。  
  实现（2026-12-19）：新增 `ShoppingList`/`ShoppingListItem` 模型、状态/原因枚举、用户关系、约束和 Alembic 迁移；保存来源快照、份数、可选建议 JSON 快照、item 状态/原因/购买状态，支持用户级联删除和菜谱删除后保留清单。
- [x] T042 实现采购清单创建、查询和勾选 API。  
  验收：`POST /shopping-lists` 在用户确认后创建并支持 `client_request_id` 幂等；提供 `GET /shopping-lists`、`GET /shopping-lists/{id}`、`PATCH .../items/{id}`；越权返回 404；不自动修改库存。  
  实现（2026-12-19）：新增 `POST/GET /api/v1/shopping-lists`、`GET /api/v1/shopping-lists/{id}` 和 `PATCH .../items/{id}`；创建时保存食谱、库存和可选建议快照，相同用户相同 `client_request_id` 返回原清单；查询和勾选按当前用户隔离，勾选只修改 `purchased`。
- [x] T043 编写清单边界和回归测试。  
  验收：覆盖未知数量、单位不兼容、未审核菜谱、缩放/四舍五入规则、清单快照、可选食材、幂等和跨用户隔离。  
  实现（2026-12-19）：新增规划器、模型和 API 测试，覆盖缩放/四舍五入、库存充足/不足、未知用量、单位不兼容、同食材汇总、未审核菜谱、可选建议、快照与菜谱删除、幂等、参数校验、跨用户隔离和购买勾选不改库存。

Milestone 4 退出条件：清单可以创建、查询和勾选；不产生伪造的精确数量；快照和幂等测试通过。

## Milestone 5 — 视频检索

- [x] T051 定义 VideoSearchProvider 接口和统一响应 Schema。  
  验收：包含 provider、external_id、title、url、thumbnail_url、channel_title、published_at、result_kind；区分 `video` 与 `search_page`；Fake Provider 测试。  
  实现（2026-12-19）：新增 `VideoSearchProvider` 接口、视频/搜索页结果 Schema 和 `mode` 响应；使用 Fake Provider 覆盖具体视频结果与搜索页回退。
- [x] T052 实现首个 Provider Adapter（或平台搜索回退 Adapter）。  
  验收：按 T073 决策实现；处理认证、分页、限流和字段映射；不未经许可抓取；视频 URL 来自 Provider 或平台官方搜索 URL 格式。  
  实现（2026-12-19）：Bilibili Provider 通过 DeepSeek Search 的 `site:bilibili.com` 结果过滤真实 `/video/BV...` 或 `/video/av...` 链接；无结果/失败回退 Bilibili 官方搜索页；不抓取 Bilibili 站内接口。
- [x] T053 实现视频搜索 API、超时和无结果处理。  
  验收：`GET /videos/search` 支持 q/limit/recipe_id；响应符合契约；Provider 失败/无结果/限流有明确降级或错误；不伪造视频。  
  实现（2026-12-19）：`GET /api/v1/videos/search` 支持 q/limit/recipe_id、Bearer 鉴权和参数校验；Provider 无结果/失败时返回 `mode=platform_search`；无回退时返回 503 `VIDEO_PROVIDER_UNAVAILABLE`。
- [x] T054 编写链接真实性和回退测试。  
  验收：测试所有 `result_kind=video` 的链接均来自 Provider 返回；回退链接标记为 `search_page` 且使用平台官方搜索格式；测试 https/host 校验、超时、限流和未授权访问。  
  实现（2026-12-19）：测试覆盖视频 URL 的 https/host/路径校验、Provider 过滤与去重、搜索页回退、DeepSeek Search 重试/超时、API 鉴权、限流和参数校验。

Milestone 5 退出条件：至少一种视频链路可用或按 ADR 完成回退；链接真实性测试通过；视频结果与平台搜索链接在 UI/API 中可区分。

## Milestone 6 — Agent 与前端闭环

- [x] T060 定义 Agent 输入输出、消息历史限制、意图和 UI 动作类型。  
  验收：消息/动作 Schema 与 API 契约一致；Agent 动作只是 UI 建议，不执行写入；不保存服务端对话。  
  实现（2026-12-20）：新增 Agent 历史消息、请求、最终答复、响应、来源及 5 种 UI 动作的 Pydantic Schema；只接受 user/assistant 消息并限制最多 20 条/单条 4000 字符、最后一条必须为 user；定义意图枚举。动作不含写操作，只建议前端确认后调用普通 API。同步扩展 DeepSeek Provider 原生 tool calling（tools/tool_calls/tool 消息、多调用解析）作为 T062 前置，并补配置项 `AGENT_MAX_STEPS`、`AGENT_MAX_HISTORY_MESSAGES`。
- [x] T061 实现 Tool Adapter，复用现有 Service。  
  验收：工具对用户数据只读；有工具白名单和参数 Schema；`parse_ingredients` 不写库；不提供库存/采购清单写工具；不复制业务逻辑。  
  实现（2026-12-20）：新增 `CookingToolRegistry`，提供 parse_ingredients、get_inventory、discover_recipes、recommend_recipes、get_recipe_details、calculate_missing_ingredients、search_cooking_videos 七个只读适配器；用户来自当前会话，工具参数不接受 user_id；所有参数都经过 Pydantic Schema 校验，不提供任何库存或采购清单写工具。发现工具复用 RecipeDiscoveryService 并只可能保存共享 draft 菜谱，不修改用户数据；同时抽出 RecipeDetailService 与发现/视频运行时构造器，供 HTTP 与 Agent 共用。
- [x] T062 实现单 Agent Tool Loop。  
  验收：使用 DeepSeek 工具调用与轻量循环（不引入 LangChain/LangGraph）；白名单、最大步数、超时、参数校验和一个错误降级齐全；外部内容不能改变指令；LLM 不可用时明确失败；Mock LLM 测试覆盖。  
  实现（2026-12-20）：新增 `CookingAgent` 轻量循环，使用 DeepSeek 原生 tool calling 和 `final_answer` 终止工具；工具白名单由 `CookingToolRegistry` 强制，参数经 Pydantic Schema 校验，循环受 `AGENT_MAX_STEPS` 和 `AGENT_MAX_HISTORY_MESSAGES` 限制。LLM 超时/错误转为 `AgentUnavailableError`；工具失败、参数错误、无效 final_answer 会记录降级并继续，超步数返回降级答复。工具结果中的外部内容按不可信内容包装，sources 仅由工具结果生成，外部候选动作不允许伪造 verified；Mock LLM 测试覆盖直接答复、工具调用、失败降级、步数限制、历史限制与动作清理。
- [x] T079 实现 Agent API。  
  验收：`POST /agent/messages` 符合契约；Bearer 鉴权；仅接受 user/assistant 历史和长度限制；服务端不存对话；返回 reply/actions/sources/degraded；动作须经前端确认后调用普通 API；限流和错误处理正确。  
  实现（2026-12-20）：新增 `POST /api/v1/agent/messages`，Bearer 鉴权，按请求构建带当前匿名用户上下文的 Agent；不保存服务端对话。请求历史由 Schema 限制为 user/assistant、最多 20 条、单条 4000 字符且 user 收尾；LLM 不可用映射 503 `AGENT_UNAVAILABLE`，配置历史超限映射 422；工具只读，动作仅为 UI 建议。已用真实 DeepSeek 做“我现在有哪些食材？”API 冒烟测试（degraded=false）并清理会话；限流由现有全局中间件覆盖。
- [x] T080 实现匿名会话初始化和前端助手入口/面板。  
  验收：前端创建和携带匿名令牌；支持清除当前数据；助手面板在本地保存最近消息并可清除；展示动作建议、来源和警告；调用普通确认接口完成写入；无服务端对话；错误/降级和移动端可用。  
  实现（2026-12-20）：新增“助手”标签页和 `AgentPanel`；历史仅保存在浏览器 localStorage（最多 20 条），支持清空并在会话重置/失效时清除；发送时只带 user/assistant 历史；展示 reply、degraded、sources、warning 和五类动作建议。`propose_inventory_save` 经用户确认后调用普通 `POST /inventory/items` 并刷新库存，`propose_shopping_list` 带 servings 进入采购清单页由用户确认；`show_recipe_match` 打开现有详情与匹配弹窗。产品调整后，助手会基于库存先推荐，再主动询问视频教程；`show_video_search` 变成“看这道菜的视频教程”按钮，点击后把确认消息发回同一助手并展示真实视频链接；独立“视频搜索”标签页从主导航移除。匿名会话初始化、令牌携带和重置能力沿用既有实现。
- [x] T063 实现前端库存录入和确认界面。  
  验收：可输入文本并展示解析结果；可修改食材映射、数量、单位、未知状态；未识别项不能静默保存；确认前显示覆盖已有库存的影响；保存后列表更新；移动端可用。  
  实现（2026-12-19）：新增库存录入/解析确认界面，支持候选映射、数量/单位/数量状态编辑、未识别项禁用保存、覆盖已有库存提示、保存后列表更新，以及库存编辑、删除确认和响应式布局；覆盖解析确认与编辑/删除流程测试。
- [x] T064 实现菜品推荐、目标菜品发现和详情页面。  
  验收：展示 match_status、已拥有/缺失必需/缺失调料/可选/待确认/可替代项、解释、来源和审核状态/警告；外部候选不显示为已验证；可查看菜谱详情并基于当前库存查看匹配。  
  实现（2026-12-19）：新增推荐、发现和详情弹窗组件；推荐卡片展示匹配状态、解释、来源/审核状态和全部匹配分组，发现页展示来源元数据、警告和待确认配料，详情弹窗同时加载菜谱详情与当前库存匹配；外部候选明确显示 draft/待确认，不伪装为 verified；标签页按需挂载，避免隐藏页面触发请求。
- [x] T065 实现采购清单界面。  
  验收：按份数创建清单；展示待购/需确认/原因/可选建议；可勾选购买状态；空状态和错误提示；不自动修改库存；移动端可用。  
  实现（2026-12-19）：新增采购清单面板，支持从推荐/发现选择菜谱后确认份数创建、查看清单快照、展示待购/需确认/原因与可选建议、勾选购买状态（只更新购买标记，不修改库存）、空状态/错误提示和响应式布局。
- [x] T066 实现视频结果列表和外链跳转。  
  验收：展示真实标题、来源平台、原始链接和可用的封面/频道信息；区分具体视频与平台搜索跳转；外链安全属性；无结果/失败明确提示；移动端可用。  
  实现（2026-12-19）：新增视频搜索面板，展示 Provider 标题、平台、原始链接及可用封面/频道信息；具体视频与官方搜索页使用不同标签和链接文案；外链使用 `target="_blank"` 与 `rel="noopener noreferrer"`；覆盖空关键词、Provider 失败和回退展示测试。
  2026-12-20 产品调整：视频 Provider 与 `VideoSearchPanel` 组件保留，但独立视频搜索不再出现在主导航；助手推荐后主动询问并调用视频工具，在对话来源中展示真实链接。

Milestone 6 退出条件：表单路径和助手路径都能走通核心流程；所有用户数据写入都经过用户确认；对话不落服务端。

- [x] T083 实现确认式新食材检索和入库。
  验收：种子库没有的食材名称返回待确认建议；建议包含标准名、类别、默认单位、别名、理由和真实检索来源；未确认不创建食材、不写库存或种子库；用户确认后同一事务创建 Ingredient/别名、保存当前用户库存并写入确认种子文件；冲突/失败可降级且不覆盖已有数据。
  实现（2026-12-20）：新增 DeepSeek Search + LLM 新食材研究 Provider（`proposed_new_ingredient`，区分 `web_search` 与 `llm_only`）；确定性解析和已有食材映射失败后研究并返回建议；新增 `POST /api/v1/ingredients/confirm`，校验标准名/别名冲突，在同一事务中创建 Ingredient、别名、当前用户库存并追加 `backend/seeds/confirmed_ingredients.json`，导入器会合并确认种子；库存页和助手库存动作卡展示建议并只在用户点击确认后调用该 API。真实解析验证 `腊鱼腊肉笋干` 返回三条含检索来源的建议。
- [x] T084 为每道推荐菜生成视频教程入口。
  验收：助手推荐多道菜时，不能只有第一道菜有视频入口；服务端根据 `recommend_recipes` 的成功结果补齐/规范化每道菜的 `show_video_search` 动作，前端在同一视频教程卡片中列出所有按钮；点击某道菜后只查询该菜名。
  实现（2026-12-20）：`CookingAgent` 记录当前轮成功推荐结果中的 `(recipe_id, name)`，最终应答时按推荐顺序去重补齐 `show_video_search`（最多 10 个 action），LLM 已有的同菜入口替换为规范化入口；前端合并展示多个视频按钮。Agent 提示词更新为 `cooking-agent-v4`，新增多菜逐项入口要求。

## Milestone 7 — 验收与回归

- [ ] T067 完成端到端用户流程测试。  
  验收：覆盖流程 A、B 和助手流程；确认前不写库；LLM、搜索、视频 Provider 不可用时，库存/匹配/清单核心流程仍可用；前端集成测试和构建通过；真实浏览器关键流程走查在 T082 记录。
- [ ] T068 建立并运行首批 Agent Evals 用例。  
  验收：至少 20 条固定用例，覆盖意图、缺信息追问、工具调用、来源标注和禁止行为；记录模型/Provider、提示词版本和运行结果；禁止类行为（编造链接、绕过确认写入、越权、把外部候选标为 verified）为 0；核心意图/工具选择正确率 ≥ 90%；工具参数 Schema 合法率 100%。
- [ ] T082 执行首轮人工验收并记录 PRD 成功指标。  
  验收：按 PRD 第 8 节执行 20 条解析、20 个匹配组合、10 个视频用例和 Agent Evals，记录结果与偏差；浏览器走查覆盖移动端和基本可访问性（键盘操作、表单标签、对比度）；阻断级问题清零或明确记录；交付说明包含遗留问题。

Milestone 7 退出条件：PRD 成功指标有记录；阻断级问题清零；形成首轮验收结论。

## Definition of Done

每项任务必须满足：

1. 有明确代码改动和验收结果；实现符合任务描述和验收标准。
2. 输入输出经过 Schema 校验；API 契约和 OpenAPI 同步更新。
3. 对应测试通过；新增 Service 逻辑有单元测试，新增 API 有成功、参数错误、资源不存在/越权测试。
4. Ruff、ESLint、Prettier、mypy（后端阻塞）和格式检查通过。
5. 文档同步：PRD、ARCHITECTURE、DATA_MODEL、API_CONTRACTS、DOMAIN_RULES、ADR 或 TASKS 中受影响的文档已更新。
6. 涉及用户资源时验证匿名用户隔离；涉及外部调用时验证超时、失败降级和安全边界。
7. 未引入密钥、虚构外部数据或未声明依赖；未覆盖用户已有修改。

## 已确认决策

- LLM：DeepSeek；通过 LLM Provider Adapter 调用。
- Agent：V1 单 Agent + 多 Tool；结构化页面为主、助手为辅；客户端保存对话历史；工具对用户数据只读；写操作由用户确认后调用普通 API（ADR-0003）。
- 匿名用户：服务端签发不透明令牌，只存哈希，Bearer 传递，90 天不活动过期；清除浏览器数据会丢失访问能力（ADR-0003）。
- 视频平台目标：Bilibili；抖音已移除（2026-12-19）。首个 Provider 使用 DeepSeek Search 的 B 站结果，失败或无结果回退 B 站官方搜索页；不申请官方授权（ADR-0004）。
- 联网菜谱检索：DeepSeek Search API（复用现有 DeepSeek API Key）；按成功请求计费；不长期缓存完整正文（ADR-0004）。
- 菜谱来源与审核、匹配状态、单位、库存覆盖和清单状态：以 DOMAIN_RULES 为准。
