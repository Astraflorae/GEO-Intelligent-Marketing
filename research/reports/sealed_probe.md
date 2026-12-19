# 私有题库封存后的检索复核

2026 年 12 月 19 日。现有无线鼠标资料未通过[封存前预检](intake_engineering.md)。正式留出题 0 道，正式回答 **0/90**。本次没有访问未授权页面、生成私有留出题、代签审核、调用模型或运行正式检索。

[只读模块](../../apps/api/app/research/sealed_probe.py)供独立评测员核对原始授权、封存结果和 A/B/D 检索输入。原有 [T03 开发检索器](../../apps/api/app/research/bm25_probe.py)仍只接收开发题。评测侧在同一份 BM25 实现上重建索引。开发组不能据此查看留出题或按排名调整副本。

## 评测员准备的私有材料

仅使用已确认可用于本次工作的资料。目录放在团队获准的受控位置。仓库内仅允许 `research/local/` 或 `.local/goal/` 下的私有目录。下列名称对应 `load_sealed(bundle, custody, config, seal)` 的四个路径参数。

| 参数 | 期望内容 |
| --- | --- |
| `bundle` | 开发资料原目录，含七张元数据表、权限记录、凭据、原始快照和开发审核记录 |
| `custody` | 独立评测目录，不能与开发目录嵌套。包含 `questions.jsonl`、`competition.jsonl`、`review.json` 与下述 `release/` |
| `config` | 预检时同一份离线准备配置，保留原始安全开关。不能修改它来开启模型调用 |
| `seal` | 位于评测目录内、由独立评测员实际运行 [T01 封存](../../apps/api/scripts/seal_geo_holdout.py)生成的文件 |

1. 在独立审查前为每道私有题明确登记 `natural_recommendation` 为布尔值。此值决定推荐率是否纳入该题，不按模型回答或意图文本推断。事实编号使用已审的 `expected_evidence_ids`。题目不能含品牌、型号、目标链接或金标答案。目标只保存在评测侧。
2. 独立评测员按[预检说明](intake_engineering.md)复核并生成 `custody/release/`。这七张表包含合并后的竞争对照和核准正文，另有 `intake.json`。私有题原文留在评测目录。开发审核日期、单题注明的审核日期都不得晚于独立审核日期。
3. 以 `release/` 为数据集，用同一评测员代号封存原题。通过 [prepare_geo_dataset.py](../../apps/api/scripts/prepare_geo_dataset.py) 生成 `release/manifest.json`，再用 [validate_geo_dataset.py](../../apps/api/scripts/validate_geo_dataset.py) 传入相同配置、私有题、封存文件并启用 `--require-ready`。正式执行前需要核实人员独立性、时间、材料来源与审批原件。文件一致性不能确认这些事实。

## 二次核验及输入投影

`load_sealed` 首先重跑准入检查。在原始许可、采集时间和凭据通过前不会读取原始快照或发布目录中的正文。它逐项对比当前预检与发布回执、七表记录、开发审核、题库审核、竞争对照、题目、封存结果、T01 清单、Git 提交和工作树。回执可来自更早日期，但复核当日授权和事实仍须有效。跟踪文件的删除与原 T01 一样按缺失项记录。如果工作树与封存时不同，须先调查差异，不能直接替换历史回执。

返回的 `Sealed` 仅供评测侧使用。其 `review_scope` 对应开发审批范围，`custody_at` 保留独立审核的时区时间。总摘要 `scope_hash` 绑定 T01 清单、封存文件原字节、开发审批范围、独立题目及审核摘要、原版索引和本模块协议版本。执行方应在每次复用前调用 `revalidate()`，核对在内存中的记录与按原路径重新验证的输入。封存文件重排、配置信息变化、许可失效或审批撤换时，旧范围不能沿用。摘要不证明审核人身份或文件不会被整套替换。

`build_probe(sealed, variants, controls, probe_ids=...)` 要求调用方提供已完成独立审核的[副本核验结果](../../apps/api/app/research/controlled_edits.py)。每个目标页显式提交 B 与 D 两个版本，保留原版也要提交版本记录。控制字段为 `should_repair` 和 `internal_fault`，内部故障不能同时登记为应改网页。输入再次经过私有封存核验。检索模块核对版本、审核标识与原文绑定，审批链和费用由执行方另行核验。

- 三家同业商家各十题。每题依次核对 A 原文、B 普通改写和 D 选择性修改。建立两个独立排序的原版索引，比对索引摘要和每题全部 A/A 命中。B/D 各自只替换该题的目标页，其他页面全部取自原版，并核对背景摘要。每个目标和组别相同的索引在本次只读检索内可复用。检索无命中时保留空列表。
- 返回的 `plan` 与 `probe.audit` 只供内部复算。仅 `probe.contexts` 投影为盲码、问题和按来源编号排列的正文片段。模型端只需要问题、来源编号与片段。不能向其发送评测键、目标页、组别、真实商家编号、排名、事实清单或审核身份。片段本身仍可能含可识别信息，必须在授权范围内使用。
- 首次生成的盲码来自随机 16 字节。续跑时由调用方从原始私有账本还原 `(question_id, arm)` 到 32 位小写十六进制码的映射。键必须完整，值不能重复。复查映射和原计划摘要后才能继续。检索摘要排除随机码，不能代替包含盲码的完整账本。盲码格式检查不能证明提交者确实随机生成，调用方须保管原始映射、审批和执行记录。

## 验证范围

在仓库根目录运行以下 PowerShell 命令。使用 Python 标准库，不加载业务配置。

```powershell
$py = 'apps/api/.venv/Scripts/python.exe'
foreach ($pattern in 'test_sealed_probe.py','test_bm25.py','test_attribution.py','test_evaluation.py','test_intake.py','test_manifest.py','test_trial.py') {
    & $py -I -B -S -X utf8 -m unittest discover -s apps/api/research/tests -p $pattern
    if ($LASTEXITCODE) { throw $pattern }
}
& $py -I -B -S -X utf8 -m unittest discover -s research/tests -p test_dataset.py
```

以上测试共 128 项通过，含 [14 项本模块测试](../../apps/api/research/tests/test_sealed_probe.py)。使用内存中明确标为 `synthetic` 与 `dev` 的测试输入，三家虚构商家共六个目标页、三十个背景页和三十道开发题。九十条检索轨迹逐条与旧开发路径一致，复用盲码后结果相同。额外检查空检索、单页替换、背景漂移、A/A 失败、盲码缺失或重复、T07 来源映射、跨时区审核顺序和清单变化。未使用虚构批准让正式入口通过。**这次验证只证明内部检索逻辑与拒绝分支的程序行为。** 合格真实材料的完整正向核验、人工盲审和正式回答仍待实施。
