# 视频检索 Provider 设计

## 目标

为菜品搜索返回真实、可访问、来源明确的视频教程链接。若平台的官方接口无法满足 V1 的搜索和展示需求，V1 可以提供明确标注的平台搜索跳转链接作为回退，但不得把搜索页伪装成具体视频结果。

## Provider 接口

统一为：

- `search(query: str, limit: int) -> list[VideoSearchResult]`

`VideoSearchResult` 字段：

- `result_kind`：`video` 或 `search_page`
- `provider`：平台/Provider 标识
- `external_id`：平台外部 ID（`search_page` 可空）
- `title`
- `url`
- `thumbnail_url`（可空）
- `channel_title`（可空）
- `published_at`（可空）
- `description`（可选）

API 层的响应同时给出 `mode`：

- `provider_results`：至少返回一个 `video` 类型结果。
- `platform_search`：没有可用视频结果，返回平台搜索跳转链接。
- `result_kind=search_page` 的链接必须使用平台官方搜索 URL 格式，并在 UI 明确标注“平台搜索”，不得让用户误以为是具体视频。

## 选型前需要确认

1. 目标用户所在地区及主要视频平台。
2. 平台是否提供官方搜索 API。
3. API 是否允许当前用途及链接展示。
4. API Key 申请方式、配额、费用。
5. 是否允许保存缩略图/元数据及缓存期限。
6. 失败、限流和地区不可用时的降级策略。
7. 是否存在合规、稳定的平台搜索入口作为回退。

## 安全与真实性

- `result_kind=video` 的 URL 必须来自 Provider 返回数据，不得由 LLM 生成或补全。
- 对外链做 scheme/host 校验，只允许 https；拒绝非法重定向。
- 视频结果的 `thumbnail_url`（如有）也必须来自 Provider 返回或允许的官方资源。
- 不允许模型生成一个看似真实的视频 URL。
- 搜索结果应显示平台来源；平台搜索链接必须显示“平台搜索”。
- Provider 不可用、无结果或限流时按 API 契约返回明确提示或回退，不伪造结果。

## V1 目标平台与 Provider 决策（2026-12-19）

目标平台：Bilibili（抖音已由产品决定移除）。

T050/T073 已确认：

- Bilibili 官方公开关键词搜索能力尚未确认，V1 暂不申请 Bilibili 开放平台授权。
- 首个视频 Provider 标识为 `bilibili`：底层使用 DeepSeek Search API 查询 `site:bilibili.com`，只保留 `www.bilibili.com/video/<BV 或 av 标识>` 的真实视频结果。
- 作者、封面、播放量等字段可能无法从通用搜索结果获得；对应字段允许为 `null`。
- Provider 无结果或失败时，回退 Bilibili 官方搜索页，响应 `mode=platform_search`、`result_kind=search_page`。
- 不将 `dsh-web-scout` 作为项目生产依赖；其 B 站能力依赖非官方站内 Web 接口，只能作为开发期调研工具。
- 后续若获得 Bilibili 官方关键词搜索权限，可作为增强 Provider 接入，不改变现有回退顺序和来源真实性要求。

实现状态（2026-12-19）：T051–T054 已实现；Bilibili Provider 通过 DeepSeek Search 的站内结果过滤真实视频链接，失败或无结果时返回官方搜索页。视频搜索 API 为 `GET /api/v1/videos/search`，需要 Bearer 鉴权。

后续若申请官方权限，需继续核实：

- 官方开放接口是否覆盖全站关键词搜索与展示，而不只是授权账号稿件。
- 应用资质、授权范围、调用配额、审核要求。
- 是否允许返回标题、作者、封面、播放链接及缓存元数据。
- 对未登录用户、地区限制、年龄限制和不可播放内容的处理。

## 失败与降级

- Provider 返回视频结果：`mode=provider_results`，`result_kind=video`。
- Provider 无结果或不可用：若 T073 决策启用了回退，返回 `mode=platform_search`、`result_kind=search_page` 和说明；否则无结果返回空列表与提示，Provider 失败返回 503 `VIDEO_PROVIDER_UNAVAILABLE`。
- 不得用 LLM 生成标题/URL 来填充空结果。
- 不保存搜索结果（V1 默认不建缓存表）；若后续缓存，必须遵守平台条款和缓存期限。

## 测试要求

- 验证所有 `result_kind=video` 的 URL 均来自 Provider 返回值。
- 验证回退链接的 `result_kind=search_page` 和平台来源标识。
- 验证 https/scheme/host 校验、超时、限流、无结果、Provider 失败时的 API 响应。
- Mock Provider 应覆盖分页、字段缺失、非法 URL 和异常返回。
