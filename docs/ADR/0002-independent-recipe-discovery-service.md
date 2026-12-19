# ADR-0002：菜谱发现逻辑采用独立 Service

- 状态：Accepted
- 日期：2026-12-15
- 修订：2026-12-18（补充来源状态、审核边界和联网检索前置条件）
- 修订：2026-12-19（T009 已确认 DeepSeek Search API，见 ADR-0004）

## 背景

V1 需要从内部标准菜谱库、LLM 知识生成和联网网页检索等不同来源发现菜谱。若将来源选择、搜索回退和结果校验直接写入 Agent 或 Tool，后续更换模型/搜索供应商、增加检索方式或引入菜谱研究 Subagent 时，会使编排层与外部依赖产生不必要的耦合。

## 决策

V1 正式采用独立 `RecipeDiscoveryService`，统一编排菜谱发现流程。Agent 通过只读 Recipe Tools 调用该 Service；API 通过发现接口调用该 Service；Service 通过 Repository 和 Provider Adapter 访问内部菜谱库、LLM 与网页搜索。

V1 只实现满足当前需求的简单策略：

1. 优先查询 `curated` 且 `verified` 的标准菜谱。
2. 没有合适结果时，按需调用 LLM 生成 `llm_generated` 候选。
3. 在 T009 确认合规 Search Provider 的前提下，联网检索真实网页，形成 `web_retrieved` 候选；否则 V1 禁用该来源并记录决策。
4. 使用统一 Schema 校验候选，将配料映射到已有 `Ingredient`，记录来源和审核状态。
5. 外部候选保持 `draft`；只有经过人工审核的 `curated` 种子进入推荐池。用户 API、Agent 或发现流程都不能自动把外部候选标记为 `verified`。
6. 外部候选可保存为 `draft` Recipe 供详情和用户选择，但不得产生精确采购数量；无法映射的配料进入待确认，不自动创建食材。

## 不在本次决策范围内

- 不引入微服务。
- 不实现多模型/多搜索引擎动态路由。
- 不引入向量数据库或复杂 RAG。
- 不引入多 Agent 或菜谱研究 Subagent。
- 不在 V1 建设复杂的可信度评分系统。
- 不在 V1 提供后台审核 UI；人工审核通过维护者评审记录/种子数据完成。

## 后果

优点：

- Agent 只关心工具契约，不绑定菜谱发现实现细节。
- 搜索供应商、模型供应商和内部数据源可以独立替换。
- Service 可脱离 Agent 单独测试，便于未来接入 Evals 或 Subagent。
- 来源、审核状态和数量可信度边界明确，避免把模型生成内容当作已验证菜谱。

代价：

- V1 需要维护清晰的 Service、Repository 和 Provider 边界。
- 即使只有一个搜索/模型供应商，也需要少量接口与适配代码。
- 外部候选的可用性受审核流程和 Provider 合规性约束；没有合规搜索 Provider 时需要缩小 V1 的来源范围。
