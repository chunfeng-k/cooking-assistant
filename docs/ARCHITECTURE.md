# 系统架构说明

## 1. 架构原则

V1 采用模块化单体（Modular Monolith）+ 单 Agent + 多 Tool。

- 不拆微服务；Agent 不持有核心业务规则；Service 可以脱离 Agent 独立运行。
- 业务领域规则集中在 Service 和 `DOMAIN_RULES.md`，不散落在路由、前端或模型提示词里。
- 外部模型、搜索和视频平台都必须通过 Provider/Adapter 封装。
- 核心流程（库存、匹配、采购清单核对）在 LLM 不可用时仍可运行。
- 本文与 ADR-0003 共同约束 Agent、匿名会话和写入确认；若有冲突，先更新 ADR 和对应文档再实现。

## 2. 逻辑架构

```mermaid
flowchart TD
    U[React Web UI] --> API[FastAPI]
    API --> S[Application Services]
    API --> A[Cooking Agent]
    A --> T[Tool Adapters]
    T --> S
    S --> R[Repositories]
    R --> DB[(PostgreSQL)]
    S --> RD[Recipe Discovery Service]
    RD --> RR[Recipe Repository]
    RD --> LLM[LLM Provider Adapter]
    RD --> SP[Search Provider Adapter]
    S --> V[Video Provider Adapter]
    API --> AUTH[Anonymous Session / Auth]
```

前端以结构化页面为主入口；Agent 是补充入口。助手请求只携带客户端保存的最近消息，服务端不持久化对话。

## 3. 后端分层

以下代码均位于 `backend/app/`：

- `api/`：HTTP 路由、匿名会话认证依赖、请求响应、错误映射。
- `schemas/`：Pydantic 输入输出模型；Agent 动作建议和 API 契约也在这里。
- `models/`：SQLAlchemy ORM。
- `repositories/`：数据访问，不包含业务规则。
- `services/`：业务逻辑；包括库存、匹配、采购清单、菜谱发现、视频编排等。
  - 菜谱发现逻辑独立在 `services/recipe_discovery_service.py`，统一编排内部菜谱库、LLM 和联网检索。
- `agents/`：Agent 初始化、提示词、意图/工具选择和轻量 Tool Loop。
- `tools/`：Agent Tool Schema 与 Service 薄适配，不复制业务逻辑，不提供用户数据写工具。
- `providers/`：`llm/`、`search/`、`video/` 等外部服务适配器。
- `core/`：配置、日志、异常、数据库连接、限流、安全 URL 校验等基础设施。
- `backend/tests/`：单元、集成、API、Provider 和 Agent 测试。

依赖方向：`api → services → repositories`；`api → agents → tools → services`。业务 Service 不得依赖 Agent 框架或 HTTP 路由。

## 4. Agent 工作方式

Agent 负责：

- 判断用户意图。
- 抽取食材/菜品/偏好等结构化信息。
- 选择需要调用的只读 Tool。
- 将 Tool 结果组织成自然语言答复和结构化操作建议。

Agent 不负责：

- 直接计算库存差额或单位换算。
- 自行编造标准菜谱配料数量或来源。
- 生成、猜测或补全视频 URL。
- 绕过 Service 直接操作数据库。
- 直接保存库存、修改库存或创建采购清单；这些写入必须由用户在结构化界面确认后通过普通 API 完成。

实现方式（见 ADR-0003）：

- V1 使用 DeepSeek 的 OpenAI 兼容 tool calling，在 `agents/` 中实现轻量 Tool Loop；不引入 LangChain / LangGraph。
- 对话历史由客户端发送，服务端不保存。服务端只信任自己生成的 Tool 消息；客户端只能提供 `user` / `assistant` 消息。
- Tool Loop 必须有工具白名单、最大调用步数、超时、参数 Schema 校验和错误降级。
- 网页内容、视频标题/描述、外部菜谱文本都是不可信数据，不得作为指令修改系统提示或工具白名单。

## 5. 主要 Tool（V1）

- `parse_ingredients`：把文本解析成候选食材结构，可按需返回待确认的新食材检索建议；只读，不保存库存或创建食材。
- `get_inventory`：读取当前匿名用户的库存摘要。
- `discover_recipes`：调用 `RecipeDiscoveryService`，返回带来源和审核状态的菜谱候选。
- `recommend_recipes`：调用推荐 Service。
- `get_recipe_details`：查询菜谱详情。
- `calculate_missing_ingredients`：调用确定性匹配 Service。
- `search_cooking_videos`：调用 Video Provider 编排。

V1 不提供 `save_inventory`、`create_shopping_list` 等 Agent 写工具。用户确认后由前端调用对应 REST API；新食材建议也必须由用户确认后调用 `POST /api/v1/ingredients/confirm`，该普通 REST API 同时创建标准食材/别名、保存库存并追加确认种子库。

## 6. 菜谱发现架构（V1 正式采用）

菜谱发现由独立的 `RecipeDiscoveryService` 统一编排。Agent 不直接调用数据库、LLM 或网页搜索 Provider，也不在 Agent 提示词/工具函数中实现菜谱搜索策略。

调用链：

```text
Cooking Agent / API
  -> Recipe Tools / Recipe API（薄适配层）
    -> RecipeDiscoveryService
      -> RecipeRepository（内部标准菜谱）
      -> LLM Provider（模型知识生成候选）
      -> Search Provider（联网检索真实网页）
      -> Recipe Candidate Validator（结构校验、食材映射、来源与状态标记）
```

V1 的服务内部采用简单、可测试的策略：

1. 优先查询内部 `curated` 且 `verified` 的标准菜谱。
2. 没有合适结果时，可请求 LLM 生成候选，标记 `llm_generated`。
3. 按 T009 决策通过 DeepSeek Search API 联网检索真实网页，标记 `web_retrieved`，保存标题、来源 URL、检索时间和提取状态；来源 URL 必须来自 Provider 返回值。
4. 通过统一 Schema 校验外部候选，并将配料映射到已有 `Ingredient`；无法映射的项进入待确认，不自动创建食材。
5. 模型生成或网页提取的结果在审核前保持 `draft`，不得标记为 `verified`。V1 的人工审核通过维护者评审/种子文件完成，不提供后台审核 UI。
6. 外部候选可以保存为 `draft` Recipe 供详情和用户选择，但不进入推荐池；推荐池只包含 `curated` 且 `verified` 的菜谱。
7. 动态菜谱若缺少可靠用量、来源未审核或食材映射不完整，不得生成精确采购数量；采购清单项应标记 `needs_confirmation`。

V1 只实现一个服务和必要的 Provider Adapter，不实现多搜索引擎调度、复杂评分、向量数据库或复杂 RAG。未来增加模型/搜索供应商、向量检索或菜谱研究 Subagent 时，尽量只扩展 Service 内部策略或 Provider，不改变 Agent 面向的工具契约。

## 7. 视频 Provider 策略

- 定义统一接口 `search(query, limit)`，返回标准化的 `VideoSearchResult`。
- 结果使用 `result_kind` 区分具体的视频结果（`video`）和平台搜索跳转链接（`search_page`）；两者不得混为一谈。
- 平台适配器处理认证、分页、限流、字段映射和 URL 校验。
- 视频类 URL 必须来自 Provider 返回；平台搜索链接必须使用平台官方搜索 URL 格式，并在界面标注为“平台搜索”。
- 首个 Provider、接入方式和回退顺序见 ADR-0004：Bilibili 使用 DeepSeek Search 的站内视频结果，失败或无结果时回退 Bilibili 官方搜索页。暂不申请 Bilibili 官方授权，也不采用未经许可的爬取方式。
- Provider 不可用或无结果时，应按决策实现的回退方式处理；不得伪造视频结果。

## 8. 安全、可靠性与降级

- 匿名用户会话使用服务端签发的不透明令牌，只保存哈希；所有资源按令牌对应用户隔离。详见 ADR-0003 和 `DOMAIN_RULES.md`。
- 对外调用设置连接/读取超时、有限重试、限流和费用/配额上限；超限返回明确错误和 `Retry-After`。
- 抓取网页、访问外部接口时执行 URL 校验：仅 https、拒绝私网/保留地址和非法重定向、限制响应大小；避免 SSRF。
- 所有外部内容按不可信数据处理，进入模型或 Agent 时统一通过 `wrap_untrusted_content` 标记，不能作为指令；不得执行其中的指令、改变工具白名单、泄露密钥或信任其中的 URL。工具调用必须经过白名单和 Schema 校验。
- 密钥只通过环境变量注入，不进代码、日志或前端。
- 核心确定性流程必须在 LLM、搜索或视频 Provider 不可用时仍可运行；Agent 助手不可用时返回明确错误，不编造结果。
- 匿名会话、解析、菜谱发现、视频和助手接口按令牌/IP 限流。当前 V1 的限流器是单进程内存滑动窗口；部署多 worker/多实例时应替换为共享存储。

## 9. 数据与存储

- PostgreSQL 保存库存、菜谱、采购清单等业务数据；详见 `DATA_MODEL.md`。
- 不对服务端保存对话消息；V1 不单独保存解析原文。
- 匿名用户数据在令牌 90 天不活动后由清理任务删除；`DELETE /api/v1/sessions/current` 立即级联删除。
- 来源元数据和审核状态必须随菜谱保存，具体字段见 `DATA_MODEL.md`。

## 10. 后续演进到多 Agent

未来可把复杂菜谱研究、营养规划等独立为子 Agent，但子 Agent 应复用现有 RecipeDiscoveryService、领域 Service 和 Provider 接口。迁移时主要调整 `agents/` 编排层，不重写业务层。该演进不在 V1 范围。

## 11. 已确认的供应商与用户模式

- LLM Provider：DeepSeek。通过统一 LLM Adapter 封装，避免业务层直接依赖供应商 SDK。
- Video Providers：V1 仅面向 Bilibili（抖音已移除）；首个 Provider 使用 DeepSeek Search 的 B 站视频结果，失败或无结果回退 Bilibili 官方搜索页 `search_page`；不依赖 B 站官方授权，也不把 `dsh-web-scout` 作为生产依赖（ADR-0004）。
- Search Provider：联网菜谱检索使用 DeepSeek Search API，复用现有 DeepSeek API Key；Search/Fetch 按成功请求计费，外部调用需遵守 T081 的安全基线（ADR-0004）。
- V1 无注册登录：采用服务端签发的匿名会话令牌。数据跨设备不可同步；清除浏览器数据或丢失令牌后无法恢复。V1 提供当前会话数据删除接口。
