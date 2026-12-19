# T09 文件运行器的离线核验

2026-12-19，开发分支 `codex/geo-delivery`，Python 3.14.3。已验证 [T03 检索](bm25_engineering.md)、[T04/T06 局部修改](patches_engineering.md)、提示记录、恢复执行和 [T07 引用核对](attribution_engineering.md) 之间的接口。仅使用虚构餐饮资料。真实模型调用 0 次，实际生成回答 0 条，费用 0 元。正式无线鼠标实验仍未执行。

## 两个可复跑的例子

在仓库根目录使用以下命令。默认仅输出计划。每个独立演示使用新的私有子目录。续跑时要复用同一路径、场景、种子和故障注入参数。

```powershell
$py = 'apps/api/.venv/Scripts/python.exe'
$runner = 'apps/api/scripts/run_geo_trial.py'
& $py -I -m unittest discover -s apps/api/research/tests -p test_trial.py -v
& $py -I $runner
$run = 'research/local/trial-' + [Guid]::NewGuid().ToString('N')
& $py -I $runner --mode synthetic --out-dir $run --limit 4 --fail-at 2
& $py -I $runner --mode synthetic --out-dir $run --resume --fail-at 2
```

默认场景读取 [餐饮测试计划](../fixtures/trial/plan.json)，从原版、手写 B 组和按规则验证并模拟审核的 D 组副本发起检索。每题每组各一次，每次使用独立消息。来源文本总上限为 96 个 Unicode 码点，最后一个片段容许取前缀。合成回答只摘录第一条来源的首句并附角标，无来源时给出固定拒答。没有真实模型或语义判断，回答不代表商家的表现。

实测共 6 题 18 个单元。指定第 2 个单元模拟故障后，前 4 个单元登记 3 次合成成功、1 次失败。续跑仅执行后 14 个单元，最终得到 17 项待核对任务，失败原因仍在账本中。其回答与任务哈希和同配置一次性执行相同。再次续跑未调用模拟器。

```powershell
$case = 'research/local/citation-' + [Guid]::NewGuid().ToString('N')
$labels = 'research/fixtures/attribution'
& $py -I $runner --mode synthetic --scenario attribution --out-dir $case
& $py -I apps/api/scripts/attribute_geo.py --plan "$case/plan.json" --audit "$case/audit.jsonl" --contexts "$case/contexts.jsonl" --answers "$case/answers.jsonl" --reviews "$labels/reviews.jsonl" --out-dir "$case/review"
& $py -I apps/api/scripts/evaluate_geo.py --plan "$case/plan.json" --repairs "$labels/repairs.jsonl" --results "$case/review/results.jsonl" --out-dir "$case/evaluation"
```

第二个场景逐条回放 T07 已有的 3 条合成回答及其实际来源片段。提示按记录重建，用于检查数据流。预写回答、标注和仲裁均为测试材料。重新核对得到与原样例一致的三种情况，即未送入的角标、与回答矛盾的引用、能支持主张的引用。仅第三条计入有支持目标页引用的分子。不能据此比较真实方法的效果。

## 记录、恢复与核验

- [组装器](../../apps/api/app/research/trial.py) 在执行前验证 A/A、T03 轨迹、题文、背景和目标版本、拟用来源及预写记录。按种子排序题目并轮换分组，分三轮交错。另有 30 个虚构编号的排程测试，验证 90 个唯一单元及每轮各组 10 个，未生成 90 份回答。
- `trial.json` 保存运行身份、种子、模拟器类型、预算、提示及代码指纹。完整 `plan.json` 的规范哈希与 T07/T08 的 `scope_hash` 一致。`schedule.jsonl` 是评测侧的执行顺序。`audit.jsonl`、`contexts.jsonl` 记录原始候选和拟用片段。不得把带分组、目标或金标的评测文件放入提示。
- [本地账本](../../apps/api/app/research/trial_store.py) 用操作系统文件锁限制同一目录的并发写入。执行前先将提示、实际请求编号和内容哈希写入 `journal.jsonl` 并刷盘，完成后追加响应、费用字段及本地耗时。事件含 UTC 时间和前一条哈希。完成标记前不向下游提供整批结果。
- `--resume` 核对输入、代码、已登记记录和输出。成功、失败、取消或不完整结果都不会被替换。只留下请求记录的单元按 `interrupted_after_claim` 结案，实际收到的来源无法确认时不补填。日志破损或版本漂移会停止。该机制只适用于保留原始账本的本地目录，不防止手工删除所有记录，也不能证明外部提供商是否计费。
- 全部单元对账后，`answers.jsonl` 提供 T07 所需的来源、回答或失败原因和费用字段，`review_tasks.jsonl` 只含可核对的合成成功样例。最后生成 `summary.json`。复算对比 `run_hash`、`answer_ledger_hash` 和 `review_tasks_hash`。含时钟信息的 `journal_tail` 每次独立运行可以不同。

本次 13 项单测通过，覆盖交错顺序、来源截断、权限拒绝、受损日志、输入变化、异常、写入互斥、断点续跑、失败留存和 T07/T08 衔接。[命令行](../../apps/api/scripts/run_geo_trial.py) 仅允许将演示写到 `research/local` 或 `.local/goal` 的子目录。`--mode controlled` 一律拒绝。正式实验仍需独立核验语料许可、留出题封存、预算和模型授权，另需实现获准模型的实际请求、用量对账及盲码管理。修改配置中的布尔字段无法开启正式运行。
