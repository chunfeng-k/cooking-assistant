# Cooking Assistant（餐饮智能助手）

一个以食材为入口的智能烹饪助手。用户可以输入已有食材或目标菜品，系统帮助用户发现可做菜品、计算缺失食材、生成采购清单，并检索真实的视频教程链接。

## 当前版本目标

V1 采用 **单 Agent + 多 Tool + 确定性业务 Service**。暂不引入多 Agent、向量数据库或复杂 RAG。

核心原则：

- LLM 负责自然语言理解、意图识别、推荐解释和工具选择；业务规则仍在 Service。
- Python Service 负责库存匹配、数量换算、缺失食材计算等确定性逻辑。
- 数据库保存用户库存、标准菜谱和采购清单。
- 视频链接必须来自真实 Provider 或平台官方搜索入口，不允许由 LLM 编造。
- Agent 不是业务逻辑的唯一入口；核心 Service 必须可独立测试和调用。
- V1 以结构化页面为主、单 Agent 助手为辅；助手工具对用户数据只读，用户数据写入必须由用户在结构化界面确认后调用普通 API（见 [ADR-0003](docs/ADR/0003-v1-assistant-and-anonymous-session.md)）。
- 菜谱发现由独立 `RecipeDiscoveryService` 负责，统一编排内部菜谱库、LLM 候选生成和联网检索；Agent 只通过只读 Tool 调用它。
- 推荐池只包含 `curated` 且 `verified` 的菜谱；外部候选保持 `draft`，并明确标注来源和“AI 生成/待确认”或“未审核”。

## 默认技术选型

| 层 | 技术 |
|---|---|
| 前端 | React + TypeScript + Vite |
| 后端 | Python 3.12+、FastAPI、Pydantic |
| ORM / Migration | SQLAlchemy 2.x、Alembic |
| 数据库 | PostgreSQL |
| Agent | DeepSeek 兼容 tool calling + `agents/` 内轻量 Tool Loop（不引入 LangChain / LangGraph） |
| 测试 | pytest、Vitest、Testing Library |
| 质量 | Ruff、mypy（后端阻塞门禁）、ESLint、Prettier |
| 本地运行 | Docker Compose |
| CI | GitHub Actions |

## 当前状态

已完成 Milestone 0 与 Milestone 1：核心 ORM 模型、首个 Alembic 迁移、Repository 层、数据库 CRUD 测试、单位维度/换算模块，以及食材/菜谱种子目录和可重复导入命令。当前种子包含 62 个标准食材、70 个别名和 20 道菜谱；20 道菜谱已由 `chunfeng-k` 于 2026-12-18 人工审核并全部标记为 `verified`。

已完成外部方案决策（T009/T050/T073）：联网菜谱检索使用 DeepSeek Search API；Bilibili 作为 V1 唯一视频平台，使用 DeepSeek Search 的 B 站视频结果并回退官方搜索页；抖音已移除，详见 [ADR-0004](docs/ADR/0004-search-and-video-providers.md)。

Milestone 2 已完成：匿名会话与 Bearer 认证、外部调用安全基线、食材解析 Schema 与确定性解析 Provider（确定性规则无法识别时使用 DeepSeek 结构化兜底）、`POST /api/v1/ingredients/parse`、`GET /api/v1/ingredients`、库存保存/查询/更新/删除接口，以及解析异常和跨用户隔离测试。

已接入 DeepSeek Search API，并实现 Bilibili 视频搜索 Provider 与 `GET /api/v1/videos/search`：优先返回真实 B 站视频链接，无法获得结果时明确回退到 B 站官方搜索页。该 Provider 现在由助手在推荐菜谱后主动调用，不再作为独立的主导航功能。

同时已新增 DeepSeek LLM Provider Adapter（T069）：模型、密钥、超时来自配置，使用 JSON Output 并经过 Pydantic Schema 校验，支持有限重试和错误降级。菜谱发现 Schema、来源/Provider 接口和 curated 查询 Provider 也已建立（T075）。推荐与单菜谱匹配的解释已接入 DeepSeek（T035），LLM 只替换解释文本；失败或非法输出回退确定性模板并标记 `degraded=true`。

库存-菜谱确定性匹配与推荐已接入：`POST /api/v1/recipes/recommend` 只从 curated + verified 推荐池返回结果，`GET /api/v1/recipes/{recipe_id}/match` 返回单菜谱匹配摘要；使用 Decimal、标准食材 ID 和单位维度换算，不依赖 LLM。已审核替代关系会作为可替代提示输出，但替代数量不换算、不自动扣减。T077 的替代规则种子初始为空：菜谱缺少必需食材时，在详情中可按需让 DeepSeek 基于当前库存生成替代建议；只有用户采纳后才写入种子并用于后续匹配。

Milestone 4 采购清单后端已完成：`POST /api/v1/shopping-lists`、`GET /api/v1/shopping-lists`、`GET /api/v1/shopping-lists/{id}` 和 `PATCH /api/v1/shopping-lists/{id}/items/{item_id}` 可创建、查询清单并勾选购买状态；清单保存来源、份数、食材和可选建议快照，按份数缩放、按基本单位比较，未知数量/单位不兼容/未审核菜谱给出 `needs_confirmation` 及原因，创建支持 `client_request_id` 幂等，勾选不修改库存。CI 工作流已在 GitHub Actions 上运行通过。

菜谱发现链路已完成：`POST /api/v1/recipes/discover` 优先返回 curated 菜谱，无结果时按 `llm_generated → web_retrieved` 回退；网页候选通过 DeepSeek Search 获取真实来源 URL/标题并用 LLM 提取正文，未知配料以 `pending_ingredients` 标记且不自动创建食材、不保存为 Recipe；外部候选只保存为 `draft`。同时新增 `GET /api/v1/recipes/{recipe_id}` 详情接口，已发现候选可继续用于匹配和采购清单。

V1 单 Agent 后端与助手面板已接入（T060–T062/T079/T080）：`POST /api/v1/agent/messages` 使用 DeepSeek 原生 tool calling 和轻量 Tool Loop，只提供库存查询、食材解析、菜谱发现/推荐/详情/匹配、视频搜索等只读工具，不保存服务端对话。Agent 返回 `reply / actions / sources / degraded`；工具失败和无效结构化输出会降级，外部候选不会被标为已验证。前端“助手”标签页将最近 20 条消息保存在浏览器本地，并对库存保存等写入提供用户确认入口。助手会先根据当前库存推荐菜谱，再主动询问是否要看视频教程；服务端会按 `recommend_recipes` 的每道推荐菜生成对应的视频教程按钮（不只是第一道），同一张卡片列出全部入口。用户点击某道菜后，由同一助手调用视频工具查询该菜并在对话中展示真实 B 站视频链接。独立“视频搜索”标签页已从主导航移除。

新食材确认入库（T083）：当确定性解析和现有标准食材映射都失败时，对未识别名称使用 DeepSeek Search 联网检索并由 LLM 生成结构化新食材建议（标准名、类别、默认单位、别名、理由、置信度和实际检索来源）。解析接口只在候选项上返回 `proposed_new_ingredient`，不写库。只有用户在库存页或助手动作卡中明确点击确认后，前端才调用 `POST /api/v1/ingredients/confirm`：创建 Ingredient 及别名、保存当前用户库存，并把确认项追加到 `backend/seeds/confirmed_ingredients.json`；标准名或别名冲突返回 409。未确认不会创建食材、不会写入库存或种子库，种子导入命令会同时加载确认种子文件。

按需 AI 替代建议（T077）：菜谱详情中对缺失的必需食材提供“让 AI 想想替代方案”入口。`POST /api/v1/recipes/{recipe_id}/substitution-suggestions` 只让 DeepSeek 从当前库存中数量已知为正的已有食材里挑选，返回经 Schema 校验的缺失食材 → 替代食材、理由、置信度和库存量；该接口不写数据库、不写种子库、也不改变匹配状态。只有用户点击“采纳并加入种子库”后，`POST /api/v1/ingredients/substitutions` 才写入经审核替代规则和 `backend/seeds/ingredient_substitutions.json`，并立即参与后续匹配。未采纳的建议不会落库。

前端现在可以直接使用已有后端能力：

- 自动创建并复用匿名会话，令牌保存在浏览器本地；会话失效时明确提示并支持重新建立，重置会话需要确认并会删除当前库存。
- 库存：输入自然语言食材，解析后确认食材映射、数量、单位和数量状态；保存前显示覆盖已有库存的影响，未识别项不能保存；支持库存编辑和删除。
- 推荐：展示匹配状态、解释、已拥有/缺失/需确认/可替代分组，并可查看菜谱详情。
- 菜谱详情中的 AI 替代建议：缺少必需食材时让 DeepSeek 结合当前库存生成候选；建议不会自动保存，只有点击采纳后才会写入替代种子并刷新匹配结果。
- 发现：展示来源类型、审核状态、真实来源 URL/标题、警告和未匹配配料；外部候选不显示为已验证。
- 详情与采购清单：详情弹窗同时加载当前库存匹配；从推荐或发现选择菜谱后可确认份数创建采购清单、查看快照、勾选购买状态和可选建议，勾选不会修改库存。
- 助手：根据当前库存推荐菜谱，并在推荐后主动询问是否要看视频教程；每道推荐菜都有独立的“看『菜名』的视频教程”入口，合并在同一张视频教程卡片中。用户点击某道菜后把确认消息发回同一助手，对话内展示该菜的真实 B 站视频链接。本地保存最近 20 条对话并支持清空；展示回复、来源、警告和 UI 动作建议；库存保存建议需要用户点击确认后调用普通 API，采购清单建议进入采购清单页确认份数。
- 已实现 T063、T064、T065、T066 和 T080。

## 快速启动

```bash
cp .env.example .env
docker compose up --build
```

首次使用前需要在 `.env` 中填写 LLM 配置（`LLM_PROVIDER`、`LLM_MODEL`、`LLM_API_KEY`、`LLM_BASE_URL`）；真实密钥不要提交到仓库。

默认服务地址（实际端口以 compose 配置为准）：

- 前端：http://localhost:5173
- API：http://localhost:8000
- Swagger：http://localhost:8000/docs
- PostgreSQL：localhost:5432

打开前端后会自动建立匿名会话。开发环境中 Vite 将 `/api` 代理到后端；若独立部署静态前端，请设置 `VITE_API_BASE_URL` 指向后端地址，或在反向代理中转发 `/api`。

导入种子数据（含食材和已审核菜谱，可重复执行）：

```bash
docker compose exec backend python -m app.seed
```

种子菜谱的审核记录和后续审核流程见 [backend/seeds/README.md](backend/seeds/README.md)。

项目依赖由 Docker 构建。本地直接开发需要 Python 3.12+、Node.js 22.12+ 和 npm。

## 当前仓库结构

```text
.
├── AGENTS.md
├── README.md
├── .env.example
├── docker-compose.yml
├── docs/
│   ├── PRD.md
│   ├── ARCHITECTURE.md
│   ├── DATA_MODEL.md
│   ├── API_CONTRACTS.md
│   ├── DOMAIN_RULES.md
│   ├── TESTING.md
│   ├── TASKS.md
│   ├── VIDEO_PROVIDERS.md
│   └── ADR/
├── backend/
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   ├── alembic.ini
│   ├── seeds/
│   │   ├── README.md
│   │   ├── ingredients.json
│   │   ├── confirmed_ingredients.json
│   │   ├── ingredient_substitutions.json
│   │   └── recipes.json
│   ├── app/
│   │   ├── api/
│   │   │   ├── agent.py
│   │   │   ├── deps.py
│   │   │   ├── errors.py
│   │   │   ├── ingredients.py
│   │   │   ├── inventory.py
│   │   │   ├── middleware.py
│   │   │   ├── recipes.py
│   │   │   ├── sessions.py
│   │   │   ├── shopping_lists.py
│   │   │   └── videos.py
│   │   ├── agents/
│   │   │   ├── __init__.py
│   │   │   ├── prompt.py
│   │   │   └── tool_loop.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── database.py
│   │   │   ├── exceptions.py
│   │   │   ├── external.py
│   │   │   ├── rate_limit.py
│   │   │   └── untrusted.py
│   │   ├── models/
│   │   │   ├── base.py
│   │   │   ├── enums.py
│   │   │   ├── ingredient.py
│   │   │   ├── recipe.py
│   │   │   ├── shopping_list.py
│   │   │   └── user.py
│   │   ├── repositories/
│   │   │   ├── base.py
│   │   │   ├── ingredient.py
│   │   │   ├── inventory.py
│   │   │   ├── recipe.py
│   │   │   ├── shopping_list.py
│   │   │   └── user.py
│   │   ├── providers/
│   │   │   ├── deepseek_llm.py
│   │   │   ├── deepseek_search.py
│   │   │   ├── ingredient_parse_llm.py
│   │   │   ├── ingredient_research.py
│   │   │   ├── recipe_explanation.py
│   │   │   ├── recipe_llm.py
│   │   │   ├── recipe_web.py
│   │   │   └── video.py
│   │   ├── schemas/
│   │   │   ├── agent.py
│   │   │   ├── health.py
│   │   │   ├── ingredient.py
│   │   │   ├── ingredient_creation.py
│   │   │   ├── ingredient_llm_parse.py
│   │   │   ├── ingredient_parse.py
│   │   │   ├── ingredient_proposal.py
│   │   │   ├── llm.py
│   │   │   ├── inventory.py
│   │   │   ├── recipe.py
│   │   │   ├── recipe_discovery.py
│   │   │   ├── recipe_match.py
│   │   │   ├── recipe_proposal.py
│   │   │   ├── seeds.py
│   │   │   ├── session.py
│   │   │   ├── shopping_list.py
│   │   │   └── video.py
│   │   ├── services/
│   │   │   ├── aliases.py
│   │   │   ├── ingredient_creation.py
│   │   │   ├── ingredient_parse_runtime.py
│   │   │   ├── ingredient_parsing.py
│   │   │   ├── ingredient_search.py
│   │   │   ├── ingredient_seed_store.py
│   │   │   ├── inventory.py
│   │   │   ├── recipe_candidate_validation.py
│   │   │   ├── recipe_detail.py
│   │   │   ├── recipe_discovery.py
│   │   │   ├── recipe_discovery_runtime.py
│   │   │   ├── recipe_matching.py
│   │   │   ├── shopping_list.py
│   │   │   ├── shopping_list_planning.py
│   │   │   ├── sessions.py
│   │   │   ├── units.py
│   │   │   ├── video_search.py
│   │   │   └── video_search_runtime.py
│   │   ├── tools/
│   │   │   ├── __init__.py
│   │   │   ├── base.py
│   │   │   └── cooking.py
│   │   ├── seed.py
│   │   ├── main.py
│   │   └── __init__.py
│   ├── tests/
│   │   ├── conftest.py
│   │   ├── test_agent_api.py
│   │   ├── test_agent_loop.py
│   │   ├── test_agent_schemas.py
│   │   ├── test_agent_tools.py
│   │   ├── test_deepseek_llm.py
│   │   ├── test_deepseek_search.py
│   │   ├── test_external_http.py
│   │   ├── test_health.py
│   │   ├── test_ingredient_parse_cases.py
│   │   ├── test_ingredient_creation.py
│   │   ├── test_ingredient_llm_parsing.py
│   │   ├── test_ingredient_parsing.py
│   │   ├── test_ingredient_research.py
│   │   ├── test_ingredient_search.py
│   │   ├── test_inventory.py
│   │   ├── test_models.py
│   │   ├── test_rate_limit.py
│   │   ├── test_recipe_candidate_validation.py
│   │   ├── test_recipe_detail_api.py
│   │   ├── test_recipe_discovery.py
│   │   ├── test_recipe_discovery_api.py
│   │   ├── test_recipe_explanation.py
│   │   ├── test_recipe_matching.py
│   │   ├── test_recipe_matching_api.py
│   │   ├── test_recipe_source_providers.py
│   │   ├── test_repositories.py
│   │   ├── test_seed.py
│   │   ├── test_shopping_list_api.py
│   │   ├── test_shopping_list_models.py
│   │   ├── test_shopping_list_planning.py
│   │   ├── test_sessions.py
│   │   ├── test_units.py
│   │   └── test_video_search.py
│   ├── .dockerignore
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   │   ├── client.test.ts
│   │   │   └── client.ts
│   │   ├── components/
│   │   │   ├── AgentActionCards.tsx
│   │   │   ├── AgentPanel.test.tsx
│   │   │   ├── AgentPanel.tsx
│   │   │   ├── DiscoveryPanel.test.tsx
│   │   │   ├── DiscoveryPanel.tsx
│   │   │   ├── InventoryPanel.test.tsx
│   │   │   ├── InventoryPanel.tsx
│   │   │   ├── RecipeDetailDialog.test.tsx
│   │   │   ├── RecipeDetailDialog.tsx
│   │   │   ├── RecipeMatchDetails.tsx
│   │   │   ├── RecommendationPanel.test.tsx
│   │   │   ├── RecommendationPanel.tsx
│   │   │   ├── ShoppingListPanel.test.tsx
│   │   │   ├── ShoppingListPanel.tsx
│   │   │   ├── VideoSearchPanel.test.tsx
│   │   │   └── VideoSearchPanel.tsx
│   │   ├── test/
│   │   │   ├── fakeApi.ts
│   │   │   ├── recipeFixtures.ts
│   │   │   └── setup.ts
│   │   ├── App.css
│   │   ├── App.test.tsx
│   │   ├── App.tsx
│   │   ├── config.ts
│   │   ├── index.css
│   │   ├── main.tsx
│   │   ├── recipeLabels.ts
│   │   └── vite-env.d.ts
│   ├── .dockerignore
│   ├── .prettierignore
│   ├── .prettierrc.json
│   ├── Dockerfile
│   ├── eslint.config.js
│   ├── index.html
│   ├── package-lock.json
│   ├── package.json
│   ├── tsconfig.app.json
│   ├── tsconfig.json
│   ├── tsconfig.node.json
│   └── vite.config.ts
└── .github/
    └── workflows/
        └── ci.yml
```

## 开发顺序

先阅读 [AGENTS.md](AGENTS.md) 和 [DOMAIN_RULES.md](docs/DOMAIN_RULES.md)，再按 [TASKS.md](docs/TASKS.md) 的顺序执行。每个任务都必须满足对应验收标准，并通过相关测试。

Milestone 0 中的外部平台验证和 Provider 选型是后续任务的决策门槛；不要在未完成结论前先实现依赖它们的代码。

## 当前假设与决策

- V1 是响应式 Web 应用，兼容桌面和手机浏览器。
- 首批菜谱以常见家常菜为主，先使用可审查的种子数据（至少 50 个标准食材、20 道已审核菜谱），不依赖模型记忆充当权威配料表。
- 匿名用户使用服务端签发的不透明会话令牌（只保存哈希），通过 Bearer 传递，默认 90 天不活动过期；数据按用户隔离；清除浏览器数据或丢失令牌后无法恢复。V1 提供当前会话数据删除接口；详见 [ADR-0003](docs/ADR/0003-v1-assistant-and-anonymous-session.md)。
- 对话历史由客户端保存，服务端不存对话；数字和状态以 [DOMAIN_RULES.md](docs/DOMAIN_RULES.md) 为准。
- 视频平台仅保留 Bilibili（抖音已移除）；B 站搜索由 DeepSeek Search 的站内结果实现，失败或无结果时回退 Bilibili 官方搜索页，不将 `dsh-web-scout` 作为生产依赖。
- 联网菜谱检索使用 DeepSeek Search API，复用现有 DeepSeek API Key；Search/Fetch 按成功请求计费（ADR-0004）。
- 更多外部方案决策详见 [ADR-0004](docs/ADR/0004-search-and-video-providers.md)。
- V1 暂不做图片识别、营养治疗建议、在线下单、自动采购、社交分享。
- V1 不做注册登录；需要明确匿名数据丢失的影响和当前会话删除行为。

更多细节：

- [PRD](docs/PRD.md)
- [ARCHITECTURE](docs/ARCHITECTURE.md)
- [API_CONTRACTS](docs/API_CONTRACTS.md)
- [DATA_MODEL](docs/DATA_MODEL.md)
- [DOMAIN_RULES](docs/DOMAIN_RULES.md)
- [TESTING](docs/TESTING.md)
- [TASKS](docs/TASKS.md)
