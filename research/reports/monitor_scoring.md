# 监测计分规则与回归记录

业务监测从 `v7.1-explicit-recommend` 升级为 `v7.2-entity-citations`。本次验证使用构造回答和一次性 PostgreSQL，未查询业务库，未发起付费模型请求。下文的分数只用于复现规则差异，不代表商家营销效果、真实平台表现或标注集准确率。

## 四个可复现的单回答样例

设目标为松涧小厨，别名含 ABC，竞品含白瓷小馆，配置官网为 `www.official.test`。每行独立作为一个成功联网请求计算。末行的角标仅映射到 `https://third.test/reviews?ref=abc`。

| 回答 | v7.1 | v7.2 | 差异来源 |
| --- | ---: | ---: | --- |
| 松涧小厨位置较远，更推荐白瓷小馆。 | 75 | 25 | 推荐只属于竞品，目标仅获提及分 |
| 松涧小厨口碑好。 | 85 | 35 | 记录正向评价，推荐和首位均为零 |
| 松涧小厨很近。推荐松涧小厨。 | 35 | 85 | 第二次出现才有推荐，且为首个明确推荐 |
| 松涧小厨在附近[1]。 | 50 | 35 | 第三方地址包含别名，计为已映射引用，官网分为零 |

四行由 [test_reported_single_answer_examples](../../apps/api/tests/test_monitor_scoring.py) 逐项断言。新旧分数均使用同一组业务权重，分差来自规则变化。

## 判定与分母

- [实体识别](../../apps/api/app/monitor/extract.py) 沿用 [两期配对规则](../../apps/api/app/monitor/paired_mentions.py) 的名称规范化、最长匹配、分句、并列列表和局部推荐判定。英文会忽略大小写，M650 不匹配 M650L。链接目的地址与引用编号不参与提及判定。目标的多个别名合并，目标和竞品同名只记提及。疑问句不计推荐。任一目标别名出现明确否定会撤销整条回答中的目标推荐，竞品否定仅影响对应竞品。
- `mention_rank` 与兼容字段 `rank` 记录首次提及次序。`positive` 记录明确推荐。`recommend_rank` 按未被撤销的首次推荐事件排序，第一位对应 `first_recommend` 和 `first_place`。排名只覆盖配置的目标及竞品。逐处证据见 `evidence.events`，含负向、提及和推荐候选。最终判定见 `brands` 与回答级字段。极少数 Unicode 组合字符无法可靠回溯原文位置时，偏移量记为 -1。
- `positive_sentiment` 记录“口碑好”“手感不错”等明确好评词，允许与明确推荐独立出现。分母 `positive_sentiment_valid_n` 仅计该字段为布尔值的成功回答。缺失时不作负例，分母为零时比率为 null。该指标不进入综合分。
- [业务汇总](../../apps/api/app/monitor/metrics.py) 的顶层指标按联网请求统计，离线对照单列。各切片分母 `valid_n` 为状态成功的回答数，失败、取消、未配置、排队和运行中均排除。联网请求成功不保证已经执行检索，搜索执行率另列。整体可见性涵盖多类问题，汇报自然问推荐率需使用 `eval_kinds.organic`。两期研究沿用其独立的样本资格和配对规则。
- 综合分为 100 × (0.25 × 提及率 + 0.30 × 推荐率 + 0.20 × 首位推荐率 + 0.15 × 官网引用率 + 0.10 × 竞品空隙)。有目标提及时，竞品空隙为 1 减竞品推荐率，否则为零。未配置完整竞品时该项容易偏高。沿用业务权重，未做外部效度或因果校准。

## 引用证据

| 记录 | 条件 | 能支持的解释 |
| --- | --- | --- |
| `citation_evidence.url_present` | 正文、来源或引用负载中存在有效 HTTP(S) 地址 | L1 URL 出现 |
| `cited` 与 `citation_urls` | 平台已映射的 `cited_urls` 中至少有一个有效地址，按地址去重 | 答复含引用，可与目标提及独立出现 |
| `official_cite` | 有效映射引用命中商家配置官网主机或子域 | L2 配置域名匹配 |
| `citation_evidence.claim_support` | 自动抽取保留 null | L3 需结合原文主张、页面片段与独立核查记录 |

千问角标只能映射到唯一来源地址，重复编号对应不同地址时不计。豆包使用平台返回的 URL 引用标注。检索列表、裸链接、URL 路径或参数中的品牌词均不能单独触发官网分。[域名判定](../../apps/api/app/monitor/dashscope.py) 处理大小写、IDNA、www 前缀、末尾点和端口，拒绝凭据、无效端口及非 HTTP(S) 地址。官网按商家填写的站点识别，共享主机、第三方店铺和错误配置仍需核对域名归属。自动识别不能证明网页支持特定主张。

## 题型、历史与对照

[执行和手动重算](../../apps/api/app/monitor/service.py) 按原问题快照核对题型。仅对有明确题型、完整关键元数据且实际提示与快照原文一致的自然问执行点名检查。显式非自然题型优先。名称按最长匹配，单字符不触发改类，点名目标归品牌事实，点名竞品归对比。两类均出现且可分别识别时优先归品牌事实。仅命中共享名称归待核对，排除在自然问分母之外。原题快照保持不变，`prompt_classification` 保存原值、调整值和原因。缺信息时不擅自推断。短名称与通用词的歧义仍需抽查。

历史数据不会自动改写。新证据以 `legacy_v71` 保存[兼容规则](../../apps/api/app/monitor/extract_v71.py)在同一输入上的输出，旧规则无法解析畸形输入时记录不可用。手动重算沿用保存的回答与来源、当前商家配置，保留原始标记和前次标记，兼容结果可能与当年使用其他配置的记录不同。原始快照可在 `audit.original` 查看。

汇总按成功记录列出 `scoring_versions`，`legacy_n` 包括旧版和未知版本。单一版本保留原标签，缺失标记为 unknown，无成功回答时为 null。混合版本标为 mixed，仅保留描述性统计，不输出综合分和趋势。[可比性检查](../../apps/api/app/monitor/comparability.py) 拒绝跨计分版本及跨别名、竞品或官网配置的趋势。平台逐题配对排除两侧版本或配置不同的样本。两侧均缺版本的旧配对仅可回看。旧记录若均缺配置快照，历史配置变化无法追溯。

## 隔离复核

在仓库根目录 PowerShell 运行以下命令。

```powershell
$testFiles = Get-ChildItem -Path apps/api/tests/test_*.py |
    Where-Object { $_.Name -match '^test_(paired|monitor|question|claim|merchant_isolation|history)' } |
    ForEach-Object { "tests/$($_.Name)" }
& apps/api/.venv/Scripts/python.exe -I apps/api/scripts/isolated_check.py @testFiles
```

本次运行覆盖 15 个测试文件，196 项通过，另有一条 Starlette TestClient 的 httpx 弃用警告。用例覆盖餐饮、无线鼠标、别名与否定、新旧计分口径、检索来源与引用、快照完整性、两期配对、主张复核、历史关联及商家隔离。构造样例验证实现行为，真实语料上的误判率仍需单独评估。
