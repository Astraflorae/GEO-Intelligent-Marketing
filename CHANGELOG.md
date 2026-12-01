# Changelog

## 8.0.0

DE-GEO：独立实现 Diagnose-then-Repair 思想（AgentGEO 论文思路，不复制无 LICENSE 仓库），接到见引已存诊断 / 双层供给 / 监测。S2G 风格规则 judge（sufficient、gaps、evidence_ids、uncertainty、next_action），有界缺口检索，结构化动作与 traces。IntentGEO P/Q 只作评测轴。`/optimize` 默认商家级 GEO Agent（选商家+监测批次后自动分析），研究模式保留算法 traces。加法迁移 `202611270020`、`202612010021`。

- 诊断 `jianyin-geo-tech-v1` 只读，不改权重。
- 商家默认工作台：场景标签、双层摘录、事实核对、任务 A/B/C（官网优化 / 系统内修复 / 进一步调查）。P/Q 仅研究模式。未配置监测 ≠ 未被推荐；尚未采集 ≠ 质量 0。
- 严格标签：`missing_site` / `crawl_gap` / `extract_gap` / `retrieve_gap` / `insufficient` / `unknown`。有限采集 ≠ 整站缺失。两层过阈值且事实成立记为已覆盖，不是「无法判定」。
- 不训练大模型；特征行可导出。`GEO_SKIP_EMBED=1` 仍跳过 BGE。
- 无密钥适配器保持 stub。DeepSeek 仍为离线对照。不自动改站。`semantic_edges` 仍为 0。
- 实验夹具与 synthetic 故障；指标分 real_labeled / synthetic。禁止用同批重算冒充 GEO 提升。
- **不是** AgentGEO CR=79.52 / MIMIQ / HTML 工具复现，也不是 S2G-RAG LoRA 复现。

DK-Gap / keyword / BGE / 单层缺口 / AgentGEO-style 诊断基线保留为实验对照。

## 7.2.0

关闭：PR #7 `cursor/feature-v7.2-3d01` 合入 `main`（merge `4f4ca12`，非 squash）。标签 `v7.2` = `4f4ca12`。勿覆盖历史标签 `v7.1` / `v7.0` / `v6.4.2` / `v6.4.2-final`。

- 火山方舟豆包官方联网：Responses API + `web_search` 工具、`sources=["doubao"]`。密钥与 DeepSeek / DashScope 分离（`ARK_API_KEY` 等）。同一模型可关联网作离线对照。不是豆包消费端 App。无密钥不得入队、不得伪造联网结果。
- 跨平台对照：千问联网 vs 豆包联网成对成功样本（`paired_n`）、分平台指标、CSV/JSON 导出。
- 采集有界并发（默认 4，上限 8）、阶段耗时、取消状态。加法迁移 `202611260018`（`search_call_count`）、`202611260019`（crawl 进度列）。不 wipe。
- 知识组织：默认脑图（商家→实有分类→实体摘要→证据），采集源图仍可选；2D 力导向 / 3D。语义边恒为 0。页面标签不用重复商家名。导航栏产品列表不入库为商品。

本环境不购买、不充值、不调用付费方舟/千问。方舟 API 联网 ≠ 豆包 App。

## 7.1.0

关闭：PR #5 `feature/v7.1` 合入 `main`（merge `1770cc1`，非 squash）。标签 `v7.1` = `1770cc1`。勿覆盖历史标签 `v7.0` / `v6.4.2` / `v6.4.2-final`。

- DashScope 原生协议接入通义千问联网：`search_info`、搜索来源、角标引用。密钥与 DeepSeek 分离（`DASHSCOPE_API_KEY` / 地域 / Base URL / 模型 / 搜索策略）。同一模型可关联网作离线对照。题库只生成消费者问句，品牌名仅出现在品牌直问。Run 持久化原文、真实来源 vs 角标 URL、是否请求/执行检索、模型版本、参数、时延、token、费用（若返回）。指标分联网/离线。连接检查默认不发付费请求。批次估价、调用上限、预算。密钥只在服务端。
- 批次自适应并发（默认目标 8，可升至 16；可固定 1–16）。平台队列 + 全局上限、429/超时退避、预算预留后再派发。成功不重跑。未完成指标「待检测」。
- GEO 指标：首位改为明确推荐位次（非首次提及）；零曝光不加竞品空隙分；`POST /api/monitoring/recompute` 只用已保存原文重算、不调适配器。历史累计 vs 最新批次分开展示。
- 见引视觉：画坊 `/art`、青绿山水 Canvas、自写 WebGL 薄雾（失败回退画布）、墨晕换页、磁吸卡片、FX 开关 + `prefers-reduced-motion`。

本环境不购买、不充值、不调用付费千问接口；无密钥时不得入队，不得伪造联网结果。DashScope API 联网 ≠ 通义千问消费端 App。

## 7.0.0

真实 AI 搜索可见性监测：统一适配器、题库（手工 + 按行业/产品/地点/人群生成，强调不含商家名的问题）、真实跑批（全文、模型、平台、`web_search`、引用、时延、token、状态）、指标公式（提及 / 正向推荐 / 负向 / 引用 / 首位 / 均位 / 竞品 / 可见性；失败不计入「未推荐」）、品牌别名抽取、实验与 CSV/JSON 导出。监测与分析页去掉示意扫描，无数据为空态。

未配置的付费搜索 API 只 stub，不写假成功结果。

## 6.4.2-final

- Git：PR #3 合入 `main`（merge `90e0582`）。功能 tip：`7c64bb5`。
- 标签：`v6.4.2-final` = `7c64bb5`。**不要覆盖** 已有 `v6.4.2`（`27bbc08`，PR #2）。
- 人工 UX 验收：通过（检索/问答分流、流式、停止、空态文案等）。
- 自动化：独立库 pytest 当时记录约 65 passed（跳过 embed/OCR/部分 Playwright）；`npm run build` 通过。
- 云 DeepSeek：**未用于 live 分数**。无 `.env` 密钥时未伪造回答或 citation 指标。

### V6 维护项（非阻断，不再开质量战役）

- 历程 / 简介类宽问句召回仍不稳（停用词切空、页面薄）。
- OCR 为可选通道；云上常 `GEO_SKIP_OCR=1`，纯图页明确失败而非假抽取。
- 链家 `lianjia.com` → 城市分站被子域策略拒绝，属架构待核实。
- 名创「商品」gold 启发式噪声（隐私政策等）。
- `nayuki.cn` DNS 无记录；德克士站点取回失败；爱尔部分 crawl 页数偶发。
- 喜茶 hold-out 品牌页薄，未用来调参。
- Live QA / citation 仍依赖本机 `API_BASE_URL` / `API_KEY` / `MODEL_NAME`。

## 6.4.x

知识库采集、混合检索、接地问答、流式与截断恢复。详见历史提交 `fix(v6.4.2): …`。
