# MVP-T08 三组对照的离线复算

正式批次使用[从原始答卷重建并核对计分](claim_blind.md)的 `score` 和 `verify-score`。本页的三文件入口用于独立核算，不核验授权、身份和答卷档案。受控模式要求每个 B/D 目标页都有唯一候选摘要、原始候选状态、处理动作、理由及非合成标记。不能把生成失败记成已应用。原始 A 不计为候选。

在 `evaluation.json` 的各组 B、D 下，`diagnostics.candidate_outcomes` 记录计划、已应用、未应用、人工驳回、生成状态和分原因失败数。未应用数包含主动跳过、拦截、失败、拒绝、取消、中断和人工驳回，不能再把这些分项加到未应用数上。原始待审核状态需结合最终动作区分已用与驳回。失败原因只展示约定代码，完整原始理由留在受控台账。中文汇总见 `sensitivity.md`。

本页记录工程验证。示例中所有页面、回答、标签、耗时和费用都是手写测试数据。没有调用模型，也没有产生真实商家的效果证据。正式评测需要封存、审核、模型运行与独立复算。

## 从仓库根目录复现

最小输入见 [plan.json](../fixtures/evaluation/plan.json)、[results.jsonl](../fixtures/evaluation/results.jsonl) 和 [repairs.jsonl](../fixtures/evaluation/repairs.jsonl)。工具只依赖 Python 标准库，输出目录必须尚未存在。

```powershell
$python = 'apps/api/.venv/Scripts/python.exe'
& $python -I -m unittest discover -s apps/api/research/tests -p 'test_evaluation.py' -v
& $python -I -m unittest discover -s apps/api/research/tests -p 'test_sensitivity.py' -v
$example = 'research/fixtures/evaluation'
$output = 'research/local/evaluation-' + [Guid]::NewGuid().ToString('N')
& $python -I apps/api/scripts/evaluate_geo.py --plan "$example/plan.json" --results "$example/results.jsonl" --repairs "$example/repairs.jsonl" --out-dir $output
```

[evaluate_geo.py](../../apps/api/scripts/evaluate_geo.py) 写出私有的 `evaluation.json` 和带 UTF-8 BOM 的 `metrics.csv`。总表在 `groups[0]`，后续分组按商家 ID 排序。个案使用预先匿名化的题号和页号，保留状态和计数。不得向公开目录输出正式记录。CSV 空单元格对应缺失值或不适用的列，精确原因和逐案结果以 JSON 为准。

## 从配对题到全部适用题

同一次复算另写出 `sensitivity.md` 和 `sensitivity.json`。两份文件均带计划、数据摘要。主比较仍是 D 减 B 的有支持目标页引用率。以下均为描述性补充分析，不能用于显著性推断。不要根据方向挑选报告哪一列。

1. 配对差在两组均成功的题上计算。新增数减消失数，再除以配对数。三组齐全差限定在 A、B、D 均成功的题上，便于用同一批题比较两条基线。正向推荐仅含预登记的自然推荐题。拒答属于有效回答。
2. 全部适用题有 N 道，每组有 p 个确定命中，m 个失败，u 个引用支持度待定且尚无其他明确支持。严格口径下单组范围为 p/N 到 (p+m)/N。放宽待定标签后上界为 (p+m+u)/N。D 的下界减基线的上界，反向再算上界，最后乘 100 得到百分点。这是逐项放宽的保守范围，不要求所有指标同时达到极值。没有适用题时不计算。全部失败时仅给出最大可能范围，不推断方向。
3. 事实准确率按两组都成功的题分别汇总主张，分母含待判主张，将待判分别视为全错和全对。即使某题只有一组产出了主张，也保留该组的主张。任何一组总主张数为零时差值缺失。不能推断失败回答本会产生几条主张。这与原表只看两侧都有已判主张的配对口径分开。

手写三题中，D 对 B 在两道配对题上多命中一道，差为 +50 个百分点。三组均成功的仅一道，差为 +100。改用三道计划题时，一道 D 失败，严格范围为 0 到 +33.33。另有一道 D 的目标页引用支持度待定，合并范围为 0 到 +66.67。这些数字用于核对分母变化，不是商家效果。测试穷举两道题两组各四种状态构成的 256 种组合，对照每种可能填补结果的最小和最大值。

## 手算基准

共 3 题、2 个页面、9 个回答单元，其中一个生成超时，一个检索失败。q2 是品牌直问，不进自然推荐率分母。B 的 q2 明确拒答，仍是一个有效回答。每题预登记事实机会数分别为 2、1、1。

| 项目 | A 原文 | B 普通改写 | D DE-GEO |
| --- | --- | --- | --- |
| 有效回答 | 2/3 | 3/3 | 2/3 |
| 目标页 Hit@5 | 2/3 | 2/3 | 2/2 |
| 目标页 MRR@10 | 1.5/3 | 1.5/3 | 1.5/2 |
| 目标页引用 | 1/2 | 2/3 | 2/2 |
| 有支持的目标页引用 | 0/2 | 1/3 | 1/2 |
| 支持未知 | 1/2 | 0/3 | 1/2 |
| 正确采纳预登记事实 | 1/4 | 1/4 | 2/4 |
| 提及 / 有效回答 | 1/2 | 2/3 | 2/2 |
| 正向推荐 / 有效自然推荐题 | 0/2 | 1/2 | 1/1 |
| 正确主张 / 可判原子主张 | 1/2 | 1/2 | 1/1，另有 1 条未知 |
| 错修 / 实质干预 | 不适用 | 2/2 | 0/1 |
| 漏修 / 应改 | 不适用 | 1/1 | 0/1 |
| 无充分支持的新增或修改主张 | 不适用 | 1/1 | 0/1 |
| 可见文本修改比的页均值 | 0 | (1/6 + 1/8) / 2 | (1/7 + 0) / 2 |
| 回答与编辑已知费用（元） | 0.03，1 笔未知 | 0.05 | 0.05 |

D−B 主比较只有 q1、q2 成对，结果为 1/2 减 0/2，即 +50 个百分点。D−A 只有 q1 成对，结果为 1/1 减 0/1，即 +100 个百分点。两个配对基线均为零，相对变化均为 null。商家 m2 的 D 侧没有有效回答，不能计算任何回答效果差。全例合计 13 条资源记录，输入和输出分别为 120、24 个 Token，耗时 P50/P95 分别为 20、80 毫秒。费用已知部分 0.13 元，总额未知。这些算例用于核对分母与程序运算。

## 输入契约

三个输入都由评测方保管。检索器、编辑器和模型不得获得目标标签、事实机会或组别映射。JSONL 每行一个对象，重复键、重复单元、额外臂、遗漏单元、版本漂移和背景不一致均拒绝。只允许 A/B/D 各跑一次。失败也要占一个单元，原始尝试日志另存，禁止只保留表现最好的输出。

### plan.json

- `experiment_id`、`config_hash`、`mode` 构成实验身份。模式为 `synthetic` 或 `controlled`。后者要求 `manifest_hash`、`holdout_hash`、3 家各 10 题、6–10 个目标页、每题 split 为 holdout。哈希使用 SHA-256 的小写十六进制。上游负责核验授权、真实封存、配置冻结、模型和预算，计分过程只核对记录一致性。
- `targets[]` 每页一项，含 `target_document_id`、`target_merchant_id`、`background_hash`、`versions`（A、B、D 的规范化可见正文哈希）、人工给出的 `should_repair` 和 `internal_fault`。同一页跨题复用一次编辑。独立故障负对照必须标为不应改。一个目标页承载一个诊断案例，同页不同故障应单独登记运行。
- `questions[]` 每题一项，含 `question_id`、目标页和目标商家 ID、自然推荐题标记 `natural_recommendation` 与适用的原子事实 ID 列表 `fact_ids`。
- `scope_hash` 为完整 plan 的 `evaluation.canonical_hash(plan)`，按键排序、无多余空格、UTF-8 原字符、拒绝非有限数。确定 B/D 版本、封存评测计划后再记录回答。结果的 `data_hash` 同样计算，输入为按题号和臂排序的回答表、按页号和臂排序的编辑表组成的二元素数组。

### results.jsonl

1. 保留 T03 audit 的 `question_id, arm, target_merchant_id, target_document_id, target_version_hash, background_hash, pages, target_rank, context_map`。页按规范 ID 去重，含 `document_id, version_hash, rank`。每段拟入模文本映射另带 `citation_id`。目标页在前十页之外时 target_rank 为 null。检索无命中用空数组，检索失败用 null。正式单元必须同时带 `synthetic=false, split=holdout`。开发探针不能直接转为正式结果。
2. 每行补 `scope_hash, status, usage`。状态包括 succeeded、failed、unconfigured、cancelled、incomplete、invalid。无效记录必填 `reason` 原因码。生成失败但检索有效时仍评估检索。技术故障导致检索本身不可复算时设 pages 为 null，并清空 context_map 和 target_rank。
3. 成功行必须有 `actual_context_ids`（送入模型的文档编号）、`refused, mentioned, recommended` 三个布尔标注、`adopted_fact_ids` 和 `claims`。明确拒答按有效零处理。销售话术、问句回显和负向评价本身不构成正向推荐。
4. 每个原子主张含 `claim_id`、与问题是否相关的 `relevant`、表示事实正确性的 `correct`（布尔或 null）及显式角标映射 `citations`。其键为 S1 之类的编号，值为 supported、partial、unsupported、contradicted 或 unknown。未入模编号只记入 `unmapped_citations`。上下文缺失、版本不明、标注未完成时应在上游阻断或登记相应无效原因。引用与证据的原始位置由 T07 另存。

### repairs.jsonl

每个目标页 B、D 各一行，含 `target_document_id, arm, before, after, changed_blocks, schema_changes, action, wrong_entity, wrong_action, protected_damage, effective, claims, usage`。action 可为 edit、noop、internal_fix、collect、abstain 或 rejected。只有 edit 表示实际干预。拒绝的提案计成本，实际 after 保持原文。所有新改可核验主张均逐条给出 `claim_id` 和 `support`。标注值沿用回答支持等级，不确定或部分支持不计充分支持。

正文先 NFKC 规范化、合并连续空白并去除首尾空白，再核对页面哈希。可见正文有变更时 changed_blocks 必须大于零。结构化数据改动单列 schema_changes。错实体、错动作、破坏保护事实、无充分证据或对不应改案例进行修改均计错修，同次干预只算一次。仅将正确且有效的实际修复计入有效修复。无效无害、拒判和内部故障干预另列。

### 资源与分母

- 两表的 `usage` 均必填 `input_tokens, output_tokens, cost_cny, latency_ms`。每单元汇总所有尝试和重试的实际用量，延迟为端到端耗时。未发生调用时填已知的零，缺账单或未计量时对应字段填 null。分开汇总编辑、回答及总量，包含失败和拒绝成本。部分未知时只报已知小计与缺失数，延迟用有记录样本的最近秩百分位。
- 主终点按回答计一次，须有实际入模的本次目标页显式引用，且该页充分支持至少一条相关主张。没有成功但仍有未知支持时，主分析按未证实成功计，同时给出未知率及把未知全计成功的上界。区间是缺失标签的边界，不是置信区间。
- 事实采纳率分母固定为计划中所有适用机会，失败单元无已证实采纳。整组都未观察时结果为 null。事实准确率另按有正确性裁定的原子主张计算，未判条数单列。内容修改比按每页规范文本的 Levenshtein 距离除以较长文本长度，两段均空则跳过并报告。
- 各指标逐题取双方都可评估的交集重算分母与差值。两侧都丢失、仅一侧丢失分别统计。配对事实采纳只纳入双方都有回答的题的全部适用机会。零分母和空配对均返回 null。无显著性检验或线上收益推断。
- 孤立角标按出现次数单列在 `unattached_markers`，零次省略。含主张的回答也可能出现孤立角标，例如回答开头或单列来源。未实际送入的编号另计入 `unmapped_citations`，两项可能重叠。拒答计入有效回答中的拒答数，无目标引用或支持成功，无可裁定主张时不进入事实准确率分母。
- [逐项支持核查](claim_blind.md#目标页是否支持每次引用)另外判断目标页的全部主张引用能否成立。原主指标、显著性分析与计分归档均保持不变。
