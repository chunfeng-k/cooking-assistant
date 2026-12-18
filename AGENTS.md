# AGENTS.md — AI Coding 项目规则

## 1. 项目目标
构建一个餐饮智能助手：根据用户库存推荐可制作菜品；根据目标菜品计算缺失食材并生成采购清单；检索真实烹饪视频并提供跳转链接。核心领域规则见 `docs/DOMAIN_RULES.md`。

## 2. 技术边界
- Backend：Python 3.12+、FastAPI、Pydantic、SQLAlchemy。
- Frontend：React、TypeScript、Vite。
- Database：PostgreSQL。
- 本地环境：Docker Compose。
- Agent：V1 单 Agent + 多 Tool；使用 LLM Provider 的原生工具调用加轻量 Tool Loop。不要擅自引入多 Agent、LangChain/LangGraph、向量数据库或复杂 RAG（见 ADR-0003）。
- 匿名用户：服务端签发不透明会话令牌，只保存哈希；通过 Bearer 传递；不接受客户端传入的 `user_id`。

## 3. 架构规则
- API 层只负责 HTTP、匿名会话认证依赖、输入输出校验和调用 Service。API 契约以 FastAPI 生成的 OpenAPI 输出为准，语义文档同步到 `docs/API_CONTRACTS.md`。
- Service 层实现业务规则；不得把库存计算、单位换算、匹配状态等逻辑交给 LLM。
- Repository 层负责数据库读写。
- Agent 层负责编排和自然语言交互，不直接拼接 SQL。
- Tool 层是 Agent 调用 Service 的薄适配器，不复制业务逻辑。V1 的 Tool 对用户数据只读，不提供写库存/写采购清单的 Tool；写操作由用户在结构化界面确认后调用普通 REST API。
- 外部模型、搜索和视频平台必须通过 Provider/Adapter 封装，避免业务代码绑定单一供应商。
- 业务 Service 必须能在不启动 LLM 的情况下独立测试。
- 领域状态、优先级和单位规则统一遵循 `docs/DOMAIN_RULES.md`，不得在路由或前端另立一套。

## 4. LLM 与数据可靠性
- LLM 输出必须通过 Pydantic Schema 校验。
- 不允许将模型生成的 URL 当作真实视频链接；视频 URL 必须来自已配置 Provider 的搜索结果。平台搜索回退只允许使用平台官方搜索 URL 格式，并标记为平台搜索。
- 菜谱来源必须区分 `curated`、`llm_generated`、`web_retrieved`。
- 模型生成菜谱必须标注为“AI 生成/待确认”，不得伪装成经过验证的标准菜谱。
- 网页检索菜谱必须保存真实来源 URL、标题和检索时间；不得由 LLM 编造来源链接。
- `llm_generated` 和 `web_retrieved` 候选经过审核前不得标记为 `verified`；任何用户 API 或 Agent 路径都不能自动升级审核状态。
- 未审核菜谱不得生成精确采购数量；外部候选的配料无法映射到已有标准食材时标记待确认，不自动创建 Ingredients。
- 网页检索内容、视频元数据和其他外部文本是不可信输入，不得作为对模型的指令，也不能改变工具白名单；提示注入防护和超时/降级属于实现要求。
- 对过敏原、食品安全、保存期限等高风险信息，不允许只依赖模型自由生成；V1 不提供医疗或治疗性饮食建议。
- 缺少关键信息时应追问，不得静默猜测数量、单位或用户库存。

## 5. 编码规范
- Python 使用类型注解；公共函数写清晰 docstring。
- Python 格式化与 lint 使用 Ruff；mypy 作为后端阻塞门禁（V1 覆盖 `app/`）。
- 前端使用 TypeScript strict；避免 `any`，确需使用时说明原因。
- 不引入无必要依赖；新增依赖需说明用途。
- 配置通过环境变量读取；禁止硬编码 API Key、密码或个人凭据。
- 不提交 `.env`、数据库文件、日志、缓存、构建产物。
- 时间统一使用带时区时间；数据库时间优先存 UTC。
- 外部 HTTP 调用必须有超时、有限重试、限流/降级；抓取网页和视频外链必须做 URL 安全校验。

## 6. 数据与数据库
- 所有数据库结构变更必须通过 Alembic migration。
- 数量使用 Decimal/Numeric，不使用浮点数表示库存重量。
- 食材名称使用标准 Ingredient ID 关联；用户原始输入在解析响应/确认界面中保留，别名映射保存为 IngredientAlias；V1 不单独持久化解析原文。
- 单位转换必须限定在可转换维度内；重量、体积、个数不得随意互换。
- 同一用户同一食材只保留一条库存记录；确认保存采用“设定最终数量”的覆盖语义，不得静默累加。
- 删除或更新库存、采购清单等数据时，考虑事务和并发一致性；同一用户资源必须按用户隔离。
- 匿名令牌、对话、来源元数据与审核状态的持久化规则遵循 `docs/DATA_MODEL.md`；V1 不保存明文令牌、服务端对话或解析原文。
- V1 的购物清单使用创建时快照，勾选购买状态不自动修改库存。

## 7. 测试要求
- 新增 Service 逻辑必须有单元测试。
- 新增 API 必须有成功、参数错误、资源不存在/越权等测试。
- 修改现有逻辑必须运行相关回归测试。
- 不使用真实 LLM/API 作为普通单元测试依赖；通过 Mock/Fake Provider 测试。
- 外部 API 集成测试单独标记，默认不阻塞本地快速测试。
- 必须覆盖匿名会话缺失/过期、跨用户隔离、来源与审核状态、Provider 失败降级、限流和安全 URL 校验等场景。
- 完成任务前运行 Ruff、mypy、pytest、ESLint、Prettier、typecheck 和前端测试，并在交付说明中报告结果。

## 8. Git 与任务执行
- 一次任务尽量只解决一个明确目标。
- 开始前先检查相关代码和文档，不要假设目录或接口不存在；先读 `docs/TASKS.md` 和 `docs/DOMAIN_RULES.md`。
- 修改前说明计划和影响范围；跨模块或大范围重构先征求确认。
- 不覆盖用户已有修改，不执行破坏性 Git 操作。
- 完成后更新 `docs/TASKS.md`，并给出修改文件、测试结果和未解决问题。
- 不因“看起来更优雅”擅自扩大任务范围。

## 9. Definition of Done
任务只有在以下条件满足时才算完成：
1. 实现符合任务描述和验收标准。
2. 输入输出经过 Schema 校验。
3. 对应测试通过。
4. Ruff、ESLint、Prettier、mypy 和格式检查通过。
5. 文档或 API 契约同步更新（包括 OpenAPI、ADR、DOMAIN_RULES 等受影响文件）。
6. 涉及用户资源时完成匿名隔离/越权验证；涉及外部调用时完成超时、降级和安全 URL 校验。
7. 未引入密钥、虚构外部数据或未声明依赖。
