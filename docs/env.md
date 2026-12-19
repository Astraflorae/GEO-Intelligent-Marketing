# 环境变量

复制 `apps/api/.env.example` 为 `apps/api/.env`。**不要提交 `.env`。** 密钥只放服务端。

| 变量 | 用途 |
| --- | --- |
| `DATABASE_URL` | Postgres。后端回归请使用 [isolated_check.py](../apps/api/scripts/isolated_check.py) 的一次性实例。直接运行 pytest 可能加载业务库，存在写入和清表风险 |
| `API_BASE_URL` / `API_KEY` / `MODEL_NAME` | V6 问答与 V7 离线 DeepSeek 对照。不是联网搜索 |
| `DASHSCOPE_API_KEY` 及 `DASHSCOPE_*` | V7.1 通义 DashScope 原生联网。与 DeepSeek 密钥分离。空则不得入队联网任务 |
| `ARK_API_KEY` 及 `ARK_*` | V7.2 火山方舟豆包 Responses + 官方 web_search。与 DeepSeek / DashScope 分离。空则不得入队联网任务。须开通模型与「豆包搜索 Custom 版」 |
| `OPENAI_API_KEY` / `PERPLEXITY_API_KEY` / `TAVILY_API_KEY` / `GEMINI_API_KEY` | 其它官方搜索适配器。空则 stub |
| `MONITOR_MAX_RUNS_PER_BATCH` | 默认 40 |
| `MONITOR_BUDGET_CNY` | 默认 5 |

DashScope API 联网 ≠ 通义千问消费端 App。方舟 API 联网 ≠ 豆包 App。无密钥时不得伪造 `search_info` 或 web_search 结果。V8 DE-GEO 不新增付费密钥，只读已存诊断/知识/监测；`GEO_SKIP_EMBED=1` 时仍跳过 BGE。
