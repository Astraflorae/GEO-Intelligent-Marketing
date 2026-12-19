# Architecture

## 产品切面

- **商家 / 诊断 / 知识 / 检索 / 问答**：V6 线。问答可走配置的 LLM；检索不调模型。
- **监测 / 分析 / 实验（V7）**：对官方 AI/搜索 API 提问，保存原文与抽取，再算可见性。与知识库问答分离。
- **DE-GEO（V8）**：只读工具调度诊断/检索/库/监测；双层匹配 + 规则 sufficiency 门控；输出带证据 ID 的动作。商家默认工作台跑流水线 1–10；研究模式看 traces。不改诊断公式，不训练，不自动发布官网。

## 监测适配器

`apps/api/app/monitor/adapters.py` 统一入口 `SearchAdapter.search(prompt) -> AdapterResult`。

每个平台声明：

- `kind`: `plain_llm` | `web_enabled_api` | `consumer_ai_search`
- `web_search`: 该次调用是否启用官方联网工具（plain 必须为 false）
- `connected`: 密钥是否存在
- `paid_unapproved`: 付费 API 未批准时强制 stub

规则：

1. 只用官方 HTTP API。禁止登录、cookie、验证码绕过、消费端页面抓取。
2. Plain LLM 的结果不得标记为 AI 搜索，不得填伪造 citations。
3. 未配置密钥：`status=unconfigured`，`answer=""`，写入 run 表，**不算成功样本**。
4. 禁止把 mock/GSAP 扫描当作监测结果。

## 题库与跑批

- 问题类型：`brand` / `industry_rec` / `geo_rec` / `product_rec` / `competitor` / `decision`。
- 生成器按行业、产品、地点、人群填槽；强调查询默认 **不含商家名**。
- 任务组绑定问题与平台；支持编辑、删除、批量跑、进度、重试、取消、历史。
- Run 字段：全文、model、platform、web_search、citations JSON、时间、status、latency_ms、token 用量、抽取证据。

## 指标（只对 status=succeeded）

失败 / 取消 / unconfigured **不计入「未推荐」**。同时给出 `valid_n` 与 `success_rate`。

见 `apps/api/app/monitor/metrics.py` 公式常量。原始 run 与 `evidence` JSON 保留。

品牌抽取：商家别名 + 竞品名最长匹配与出现顺序，不是裸 `in` 子串。

## V7.2

- **豆包联网**：`ArkResponsesAdapter` 走方舟 Responses API，只挂官方 `web_search`。`doubao-chat` 为同一模型不挂工具。密钥 `ARK_*`，与 DeepSeek / DashScope 分离。
- **对照**：`paired_compare` 要求两侧 `status=succeeded` 才计入 `paired_n`。导出仍走 `/api/monitoring/export`。
- **采集并发**：`PageGate` / `clamp_crawl_concurrency`（1–8，默认 4）；job 记 wait/running/ok/fail、stage、timings、cancel。
- **知识图**：`graph_org.aggregate_entities` 按 `entity_key` 合并证据；分类来自实有 `section_title` 或 kind，不发明空类。`semantic_edges` 恒 0。前端默认 mind，可选 crawl 源图、2D、3D。
- 迁移：`202611260018_monitor_v72_doubao`、`202611260019_crawl_job_progress`。加法，无破坏性 wipe。

## V7.1

- **通义联网**：`DashScopeNativeAdapter` 走 DashScope 原生 `/api/v1`（`enable_search` + `search_info`）。OpenAI compatible-mode 不算本线联网。
- **并发**：`scheduler.py` 自适应批次派发；全局上限 16；429/超时退避；预算预留；成功 job 不重跑。
- **指标**：`metrics.py` 版本 `v7.1-explicit-recommend`。`first_recommend_rate` 来自明确推荐语位次。`POST /api/monitoring/recompute` 只读已保存 answer，不打适配器。
- **视觉**：`apps/web/src/visual/` Canvas 山水 + WebGL 薄雾（`WEBGL_lose_context` 离开时释放）+ `prefers-reduced-motion` / 用户 FX 开关。

## 数据与密钥

- Alembic 加法迁移：`202611250013_monitor_v7` … `202611260019_crawl_job_progress`（V7.2），`202611270020_degeo_v80`（V8：`degeo_runs` + 题库 P/Q 列）。
- Pytest：进程环境里的 `database_url`（独立 `geo` 库）。
- `**/.env` gitignore；`.env.example` 只列变量名。详见 `docs/env.md`。
