# Progress

## 大创研发阶段（2026-12-19）

已核对 GitHub PR #10 并从 `ed5d02c` 创建 `codex/geo-delivery`。下方保留历史各阶段的原始说明。当前进度以[验收记录](acceptance.md)为准。重点为跨行业小案例、图谱与检索对照、可撤销副本和监测评分复核。正式留出实验和平台效果仍未完成。

## V8.0 DE-GEO（原分支开发记录）

- 分支 `feature/v8.0`。独立 Diagnose-then-Repair + 双层证据 + S2G 规则门控。不复制 AgentGEO_Code。
- `/optimize` 默认商家 GEO Agent（批次自动分析、摘录、A/B/C 任务）；研究模式保留 traces。不自动改站。
- 诊断权重冻结。`semantic_edges=0`。DeepSeek 离线对照。无付费 live API。
- 不做 V9。

## 关闭的 V6

- `origin/main` @ merge PR #3 `90e0582`。
- `v6.4.2-final` @ `7c64bb5`（勿改 `v6.4.2` @ `27bbc08`）。
- 人工 UX：通过。自动化：以 V6 记录为准。云 DeepSeek live 分数：未跑。
- 剩余非阻断见 `CHANGELOG.md`「V6 维护项」。**不再开 V6 质量战役。**

## V7.2（已关闭）

- 分支 `cursor/feature-v7.2-3d01`，PR #7 合入 `main`（merge `4f4ca12`）。标签 `v7.2` @ `4f4ca12`。
- 方舟豆包官方联网 + 千问对照、成对样本与导出；采集并发与阶段耗时；知识脑图 / 2D / 3D。
- 不调用、不充值付费方舟或千问。不做 V8。
- 环境变量见 `docs/env.md` 与 `apps/api/.env.example`。

## V7.1（已关闭）

- 分支 `feature/v7.1`，PR #5 合入 `main`（merge `1770cc1`）。标签 `v7.1` @ `1770cc1`。
- DashScope 原生通义联网（search_info / 来源 / 角标），与 DeepSeek 环境分离。自适应并发、指标重算、监测 UI、见引视觉系统。
- 不调用、不充值付费千问。V7.2 已关闭；不做 V8。
- 环境变量见 `docs/env.md` 与 `apps/api/.env.example`。

## V7.0

目标：真实 AI 搜索监测，而不是示意扫描。

已交付：统一适配器目录；题库与生成；跑批状态机；指标与别名抽取；监测/分析/总览改为真实数据或空态；实验导出；单测（本环境 72 passed）+ `scripts/live_monitor.py`。

未交付（需用户批准密钥后才能 live）：OpenAI web_search、Perplexity、Tavily、Gemini grounding 等付费调用。无密钥时适配器 stub。

不做：V8、模型训练、消费端抓取。
