# Architecture

## 产品切面

- **商家 / 诊断 / 知识 / 检索 / 问答**：V6 线。问答可走配置的 LLM；检索不调模型。
- **监测 / 分析 / 实验（V7）**：对官方 AI/搜索 API 提问，保存原文与抽取，再算可见性。与知识库问答分离。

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

## 数据与密钥

- Alembic 加法迁移 `202611250013_monitor_v7`。
- Pytest：进程环境里的 `database_url`（独立 `geo` 库）。
- `**/.env` gitignore；`.env.example` 只列变量名。
