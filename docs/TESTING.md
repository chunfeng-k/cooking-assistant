# 测试策略

领域规则和状态定义以 [DOMAIN_RULES.md](DOMAIN_RULES.md) 为准。

## 1. 测试分层

- Unit：纯函数、Service、单位换算、食材匹配、采购清单计算。
- Integration：Repository + PostgreSQL、Service + Repository、迁移。
- API：请求校验、响应结构、认证、错误码、资源归属/越权。
- Agent：Mock LLM / Mock Tool 的流程测试；真实 DeepSeek 仅做手动评估。
- Provider：Mock 外部视频/搜索/LLM；真实 API 测试单独标记。
- Frontend：组件和用户流程测试（Testing Library/Vitest）。
- Security：URL/SSRF、提示注入、限流和越权场景。

默认测试不依赖真实外部网络。真实 Provider/模型测试使用 `live` 或 `eval` 标记并手动运行；CI 只运行 Mock/Fake 版本。

## 2. 必测业务边界

### 解析与库存

1. 已知数量、未知数量、定性用量（“适量”）分别解析。
2. 区间（“2-3个”）、歧义单位（“一把/一勺”）不被猜成精确值。
3. 无法识别项、低置信项明确标记且不静默丢失。
4. 解析接口不写库；确认后才保存。
5. 同一用户同一食材只有一条库存；保存为覆盖语义。
6. 别名映射到同一个标准食材。
7. 数量状态不变量：known 必须有数量和单位；unknown 数量为空。
8. 无效/不存在/跨用户的库存项返回正确错误且不泄露存在性。
9. 重复确认/并发提交不产生重复库存行。

### 单位与匹配

10. g 与 kg、ml 与 L 可换算。
11. g 与 ml 在没有密度信息时不可换算；g 与 piece 不可换算。
12. required 缺失→`missing_required`；required 数量不足→`missing_required`。
13. required 数量未知/单位不可兼容/用量未知→`needs_confirmation`。
14. 可选食材缺失不阻止“可制作”（`adaptable`），可选食材不改变必需食材的缺失判定。
15. 调味料缺失不阻止为 `missing_required`，但影响整体状态。
16. 已审核替代项参与判定；未审核替代不参与。
17. 替代只提示、不自动换算/扣减。
18. 未审核菜谱不得得出 `ready` 或精确采购数量。
19. 无库存/无菜谱/所有食材满足等边界场景。

### 来源与发现

20. `curated/llm_generated/web_retrieved` 和 `draft/reviewed/verified` 状态正确。
21. 推荐池只包含 curated + verified。
22. 外部候选不能被 API/Agent 自动转为 verified。
23. 网页来源元数据（URL/标题/检索时间/提取状态）保存正确。
24. 外部 Provider 超时/无结果/报错时按策略降级，不编造来源或候选。
25. LLM 生成配料不能绕过食材映射；未知食材不自动创建标准食材。
26. 发现回退顺序正确：curated 优先，按配置回退。

### 采购清单

27. 库存足够/不足/缺失/未知数量的计算与 `to_buy`/`needs_confirmation` 状态。
28. 份数缩放、Decimal 计算和四舍五入规则。
29. 已验证菜谱的定性用量（如“适量”）处理。
30. 未验证菜谱不产生精确数量。
31. 可选食材只进入建议，不进入默认采购项。
32. 清单创建时保存快照；菜谱修改不影响旧清单。
33. 勾选购买不自动修改库存。
34. `client_request_id` 重复提交不产生重复清单。
35. 清单/清单项跨用户访问返回 404。

### 视频

36. 返回的视频 URL 全部来自 Provider。
37. Provider 不可用/无结果时返回回退或明确错误，不伪造。
38. `result_kind` 区分 `video` 与 `search_page`；平台搜索链接使用官方搜索格式。
39. 外部 URL 只允许 https，经过 host/scheme 校验。
40. 超时、限流、分页和空查询处理。

### Agent 与安全

41. Mock LLM 正确选择工具；超出白名单/步数/超时的调用被拒绝。
42. Agent 不写库存/采购清单；只返回 UI 动作建议。
43. 客户端提供 `system`/`tool` 消息被拒绝；客户端历史长度校验。
44. 网页/视频/菜谱文本中的指令不会改变系统提示或工具白名单。
45. 无效/过期/缺失匿名令牌返回 401；跨用户资源访问返回 404。
46. 删除会话后级联删除并撤销令牌；令牌哈希不泄露。
47. 解析、发现、视频、助手接口触发限流返回 429 和 `Retry-After`。
48. 外部调用超时/失败时核心确定性流程仍可用；Agent 返回明确错误。
49. SSRF 防护：私网地址、非法重定向、非 https、过大响应被拒绝。
50. 日志和错误响应不包含密钥、令牌明文或完整上游响应。

## 3. Agent 评估集

固定用例至少覆盖：食材推荐、指定菜品采购、只问做法、视频搜索、信息不足追问、无关问题、来源/审核状态说明、替代/未知数量解释。

每个用例记录：

- 用户输入和上下文。
- 预期意图。
- 允许调用的工具。
- 预期工具参数。
- 不允许出现的错误行为（例如编造 URL、绕过确认写入、越权、把外部候选标为 verified）。
- 结果人工评分。
- 模型/Provider 名称、提示词版本、运行日期。

通过标准（首轮）：至少 20 条固定用例；禁止类行为为 0；核心意图/工具选择正确率 ≥ 90%；工具参数 Schema 合法率 100%。结果写入交付说明；未通过时不得声称 Agent 功能验收通过。

## 4. 本地质量门禁

后端（`backend/`）：

```bash
ruff check .
ruff format --check .
mypy app
pytest
```

前端（`frontend/`）：

```bash
npm run lint
npm run format:check
npm run typecheck
npm test
npm run build
```

- mypy 是后端阻塞门禁（V1 覆盖 `app/`）；格式检查、lint、typecheck、测试和构建失败都阻塞提交。
- 数据库集成测试需要本地或 CI 提供的 PostgreSQL；真实外部 Provider/模型测试使用 `live`/`eval` 标记，不计入默认快速测试。
- 前端关键确认交互（解析确认、未知项、覆盖提示、写入确认）用 Testing Library 做集成测试；完整浏览器人工走查在 T082 记录。若后续引入浏览器自动化工具，需在 TASKS 中新增任务和依赖说明。

## 5. CI 要求

- 使用 PostgreSQL 服务，从空库执行 `alembic upgrade head`。
- 运行后端 Ruff、format、mypy、pytest（unit + integration，不含 live/eval）。
- 运行前端 lint、format、typecheck、test、build。
- 上传测试结果和迁移结果；失败阻塞 PR 合并。
- 任何真实密钥不得进入 CI 日志或环境输出。
