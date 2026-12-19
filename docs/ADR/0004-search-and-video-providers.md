# ADR-0004：V1 联网检索与 B 站视频 Provider 决策

- 状态：Accepted
- 日期：2026-12-19

## 背景

T009 需要确定联网菜谱检索的 Search Provider，T050/T073 需要确定视频平台、首个 Provider 和回退方案。用户已确认：

- 暂不申请 Bilibili 官方开放平台授权
- 不再考虑抖音
- 复用现有 DeepSeek API Key 的联网检索能力

2026-12-19 使用项目当前 DeepSeek API Key 验证了 DeepSeek Search API：`POST https://api.deepseek.com/v1/tools/search` 返回 HTTP 200 和相关结果；使用 `site:bilibili.com` 查询时返回了真实的 `www.bilibili.com/video/BV...` 链接。

## 决策

### 联网菜谱检索

- V1 的 Search Provider 选择 **DeepSeek Search API**，接口为 `POST https://api.deepseek.com/v1/tools/search`；网页正文抓取可使用 DeepSeek Fetch API，或经过安全校验的独立抓取。
- 复用现有 DeepSeek API Key；`SEARCH_API_KEY` 为空时使用 `LLM_API_KEY`。
- 官方文档当前说明 Search 和 Fetch 分别按成功请求计费，价格为每 1,000 次成功请求 5 元；失败、空结果或超时不计费。账户级 QPS 当前为 Search 100、Fetch 25，以 DeepSeek API 文档为准。
- V1 只保存检索结果元数据中与来源追溯必要的字段（URL、标题、检索时间、提取状态）和必要的来源快照；不长期缓存完整网页正文。
- 不得使用 LLM 生成或补全来源 URL；`source_url` 必须来自 Search/Fetch 或等价的真实 Provider 返回值。

### B 站视频搜索

- V1 目标平台只保留 **Bilibili**；抖音已由产品决定移除。
- Bilibili 官方公开关键词搜索能力尚未确认，V1 不申请官方授权。
- 首个视频 Provider 标识为 `bilibili`：内部使用 DeepSeek Search API 查询 `site:bilibili.com`，只保留 URL host 为 `www.bilibili.com`、路径为 `/video/<BV 或 av 标识>` 的真实视频结果；作者、封面、播放量等字段可能为空。
- 回退顺序：
  1. 返回 DeepSeek Search 得到的真实 B 站视频结果；
  2. 无可用视频结果或 Provider 失败时，返回 Bilibili 官方搜索页，标记 `result_kind=search_page`，不得伪装为具体视频；
  3. 不使用 LLM 生成标题、URL 或缩略图补空。
- `dsh-web-scout` 不作为项目生产依赖；其 B 站能力依赖非官方站内 Web 接口。需要时可由维护者作为 DSH 调研工具使用，并单独记录，不改变项目运行架构。
- 如果后续获得 Bilibili 官方关键词搜索权限，可将其作为增强 Provider 接入，但不得改变 `curated`/`verified` 菜谱边界和已有回退契约。

## 后果

- 项目不需要额外的搜索服务 API Key，也不需要 Bilibili 开放平台账号；检索成本按 DeepSeek Search/Fetch 成功请求计费。
- 联网结果质量取决于 DeepSeek 的通用搜索索引；B 站视频缺少官方结构化字段时，对应字段返回 `null`。
- 外部调用必须遵守 T081 的超时、有限重试、降级、URL 校验、限流和密钥不入日志要求。
- DeepSeek 价格、QPS 和接口字段可能变化，后续以官方文档和实际实现为准。
