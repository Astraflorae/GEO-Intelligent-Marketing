# 见引 GEO Intelligent Marketing

本地可运行的 GEO（生成式引擎优化）工作台：商家档案、官网诊断与知识库、检索/问答、**V7 真实 AI 搜索可见性监测**，以及 **V8 DE-GEO**（双层证据 Diagnose-then-Repair，sufficiency 门控）。不是 AgentGEO 论文数字复现，也不会自动改商家网站。

当前产品线版本：**v8.0 DE-GEO**（待合入）。V7.2：`main` @ `47ad1c4` / merge `4f4ca12`，标签 `v7.2`。V7.1：PR #5，标签 `v7.1` @ `1770cc1`。V7.0：PR #4，标签 `v7.0` @ `55606db`。请勿覆盖历史标签。

## 诚实边界

- **V6 人工 UX 验收已通过**；自动化测试以当时记录为准。云环境 **未使用 DeepSeek 做 live 问答打分**，没有编造 citation/LLM 分数。
- **V7 监测不伪造消费级 AI 搜索结果。** 无官方 web-search 密钥时，适配器记 `unconfigured` / stub，绝不用普通聊天冒充「联网搜索」或 Perplexity / ChatGPT Search / Google AI Mode 等消费端产品。
- 云环境默认 **没有付费搜索 API Key**。本仓库交付适配器、公式、题库、实验、单测与本地 live 脚本；未批准的付费 API 只 stub。
- 自动化测试使用独立 Postgres（默认 `geo`），不碰用户 `.local/pgdata`。`.env` 已 gitignore。

## 能力分层（V7）

| 层 | 含义 | 可否当「AI 搜索监测」 |
| --- | --- | --- |
| Plain LLM | 官方聊天补全，无 web 工具 | 否。可记录为「无联网聊天」实验，`web_search=false` |
| Web-enabled API | 供应商官方联网/检索工具（如 OpenAI `web_search`、通义 `enable_search`、Tavily、Gemini grounding） | 是，且仅在密钥已配置时真正请求 |
| Consumer AI search | 消费端搜索产品官方 API（如 Perplexity Sonar） | 是；未付费/未批准则 stub，禁止登录绕过或验证码绕过 |

## 本地启动

见 `docs/progress.md`、`docs/env.md`。API：`apps/api`；前端：`apps/web`。

## V6 维护（非阻断，不再开质量战役）

历程/简介召回、OCR 可选、链家子域跳转、名创 gold 噪声等列入 changelog 维护段，不作为 V7 范围。
