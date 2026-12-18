# ADR-0001：V1 采用模块化单体与单 Agent + 多 Tool

- 状态：Accepted
- 日期：2026-12-15

## 背景
V1 功能范围明确，核心是库存、菜谱匹配、采购清单和视频检索。过早引入多 Agent 或微服务会增加调试和部署成本。

## 决策
采用 FastAPI 模块化单体；业务 Service 独立；Agent 通过 Tool 调用 Service；外部能力通过 Provider Adapter 接入。

## 后果
优点：
- 本地开发和测试简单。
- 核心业务逻辑不依赖 Agent 框架。
- 后续可以替换 Agent 框架或增加 Subagents。

代价：
- 初期需要明确模块边界。
- 单体代码库需要持续维护依赖方向。
