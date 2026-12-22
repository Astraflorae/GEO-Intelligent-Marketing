# MVP-T07 核对模型实际看到的证据

这个离线工具把 T03 的检索日志、运行器留存的实际上下文和逐条审核记录对齐，再生成 [T08 计分输入](evaluation_engineering.md)。它检查编号、版本及文本位置。事实是否正确、是否构成推荐、原文能否充分支持主张，均由审核者判断。程序不能证明审核者的独立性，也无法替代运行器如实记录送入模型的文本。

## 一条餐饮问题的工程验证

运行下列命令会重新执行 [T03 合成检索](../fixtures/bm25/queries_dev.jsonl) 的 q1“周末营业时间和儿童餐椅的安排是什么？”，然后用预先编写的 [合成回答](../fixtures/attribution/answers.jsonl) 和 [合成审核记录](../fixtures/attribution/reviews.jsonl) 检查三种情况。所有店铺、回答、评审账号、分歧、仲裁和页面标签均为虚构。未调用模型，无人工实验结果。

| 组别 | 证据核查 | 目标页引用 | 充分支持 |
| --- | --- | --- | --- |
| A | 排第 3 的目标页没有送入模型，回答却写了 [S3]。尽管营业时间正确，引用无效。 | 0 | 0 |
| B | 模型收到的 [S3] 写明晚八点结束营业，回答却写成晚九点。模拟双标发生分歧，第三份模拟裁决保留“矛盾”。 | 1 | 0 |
| D | 排第 2 的目标页只有第一句进入模型。该句明确包含 20:00，足以支持回答中的关店时间。 | 1 | 1 |

示例设计用于检查三种分支，不能据此判断改写策略优劣。q1 未预登记为自然推荐题，即使回答出现“推荐”字样，其自然推荐率分母仍为零。

```powershell
$py = 'apps/api/.venv/Scripts/python.exe'
$example = 'research/fixtures/attribution'
$run = 'research/local/attribution-' + [Guid]::NewGuid().ToString('N')
& $py -I -m unittest discover -s apps/api/research/tests -p 'test_attribution.py' -v
& $py -I apps/api/scripts/attribute_geo.py --demo --out-dir "$run/attribution"
& $py -I apps/api/scripts/evaluate_geo.py --plan "$example/plan.json" --repairs "$example/repairs.jsonl" --results "$run/attribution/results.jsonl" --out-dir "$run/evaluation"
```

## 评测和复算

1. 正式研究先完成[受控运行核验](controlled_run.md)，再按[双人复核说明](claim_blind.md)以 controlled 模式发放和回收。运行包含计划、T03 的 audit.jsonl 和 contexts.jsonl 以及 T09 的 answers.jsonl。每条记录以随机的 probe_id 关联，覆盖全部计划问题和 A/B/D 三组。[合成计划](../fixtures/attribution/plan.json)只用于程序测试。
2. 管理员将两份 HTML 分别交给两名审核人，另附中立说明和获准核查资料。保留私有映射和原始文件。不得向模型或改写者提供跨组映射、目标页、审核结果或适用事实清单。审核页面没有候选排名、组别和目标标签。答案或原文所含的实体名称仍可见。
3. 两人分开完成审核，管理员原样保留两份答卷。意见不同则由第三人裁决并记录依据。使用复核工具从原始票据重建 reviews.jsonl。单独使用 `attribute_geo.py` 可以在受限目录重建任务或重算给定标签，无法证明身份或完成正式收卷。复核版本变更、题文变化、标记冲突、证据位置、重复或遗漏等报错并保留原记录。禁止替换不利回答。
4. 输出 results.jsonl 供 T08 使用，evidence.jsonl 保留原始两份标签、仲裁、页版本和双重位置，summary.json 记录运行与一致性。仅在程序正常退出并出现 summary.json 后消费输出。输入与证据文件可能含原文、审核人标识或未公开答案，保存在忽略目录或其他受限位置，不能直接发布。

## 记录和审核规则

- T09 每行必须带 `probe_id`、`scope_hash`（完整计划的规范哈希）、`synthetic`、`status` 和 [usage](evaluation_engineering.md)。成功时另有 `answer` 和 `actual_sources`，后者为实际送入请求的 `{citation_id, text}` 列表。只接受检索片段原文或其非空前缀，截短后以实际字符为证据上限。失败、取消、未配置或断流保留原因码 `reason`，不生成待审核任务，不计入有效回答。正式记录要求计划、探针、回答的 split 均为 holdout，且 `synthetic=false`。
- 每个任务有 `probe_id` 和绑定题文、实际上下文、答案、角标位置的 `task_hash`。审核记录沿用两者，`kind` 为 human 或 synthetic。数组 `reviews` 必须有两个不同的 `reviewer_id`。正式人审记录还需带时区的 ISO 8601 `reviewed_at`。如果两份 labels 不同，必须给出第三名审核者的 `decision`，含独立编号、时间、`reason` 和完整 labels。初审一致时不接受改判。审核代号按 Unicode NFKC 归一化并忽略大小写后须互异，不能使用隐形字符。裁决不可早于初审。模拟流程与人工流程不可混用。
- 一切位置均按 Python 字符下标计，0 起算，左闭右开，直接定位留存文本，不再做全半角、空白或大小写变换。每个 span 使用 `start, end, quote`，摘录必须等于原文切片。正式计划的 `source_urls` 提供文档 ID 到规范网址的映射。证据链接保留本次版本哈希、片段内位置与规范化页面绝对位置。
- `labels.mentions` 逐实体列出 `merchant_id` 和提及 span。正向推荐另给包含该实体的 `recommendation` span。提及、转述、否定推荐、赞美或复述问题不自动算正向推荐。明确纯拒答用 `refused=true`、空主张、空提及和 `no_claim_reason`。没有可核验主张时也要解释原因。
- `labels.claims` 每条含 `claim_id`、原子主张 span、`correct`（真、假、未知 null）、`relevant`（与问题相关）、`adopted_fact_ids` 和 `citations`。只有正确主张才能采纳预登记事实。主张摘录不含引用号。审核员应单独核实实体、数值、单位、条件和时间，不能把“与原文相似”直接当作正确或充分支持。
- 显式编号使用 [S1]、[S2] 等格式，多个引用可连写。同一主张重复出现同一编号时须逐处核对，保留各处证据且支持判断一致。不能重复提交同一位置。普通网址或同文不构成显式引用。每条 citation 用角标左方括号的 `start` 关联前面的主张，必须紧跟主张，仅允许空白、标点及相邻引用号。未实际入模的编号只能标为 unknown 且证据为空。
- “无法确定。[S1]”一类纯拒答没有可以核对的主张。两位审核员仍须在 `labels.unattached_markers` 逐个记录位置与理由，如 `[{"start":5,"reason":"仅说明无法回答"}]`。无角标可省略此项。
- 非纯拒答也可能有孤立角标。例如“[S1] 周末营业。”的首个角标记录为 `{"start":0,"kind":"unlinked","reason":"位于回答开头，前面没有主张"}`。仍须圈出后面的主张。两类孤立角标都不计为主张引用或支持。不得把紧随主张的角标改标为孤立，也不能把部分括号或编号划入主张。
- `support` 取 supported、partial、unsupported、contradicted、unknown。充分支持、部分支持或矛盾均需要实际上下文中的 `evidence` span 数组。无支持或不可判须说明 `reason`。只有与问题相关且获目标页充分支持的主张才计入主终点。部分支持仍须保留供复核。

## 一致性和局限

初始双标按审核人对分别计算提及、正向推荐和拒答的原始一致率与 Cohen κ。支持等级仅比较主张起止位置和来源编号一致的配对，同一主张多次引用同一来源仅计一次，按“不支持或矛盾、部分支持、充分支持”三级计算线性加权 κ，未知另计。无共同有效项或期望分歧为零时 κ 为空。主张位置另报严格匹配的微平均 F1。上述统计使用裁决前的标注，不衡量真实模型性能。

工具依赖受控运行器和完整来源记录。不能自动判断是否漏标了一个无角标的事实、原子的切分是否合理、同一事实是否属于另一个 SKU、审核人是否独立，也无法证明材料已经获准使用。真实标签覆盖与盲审仍须由项目组核实。
