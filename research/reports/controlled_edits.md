# 普通改写与 DE-GEO 副本交接核验

截至 2026 年 12 月 19 日，[核验器](../../apps/api/app/research/controlled_edits.py)只验收受控目录中的已有记录。没有代填许可、调用模型、建立真实实验版本或发布网页。计数仍为正式回答 0/90。

核验器在研究端读取同一批[准入](intake_engineering.md)资料的商家、文档、事实和来源记录。接口为 `verified_edits(tables, folder, scope_hash=review_scope)`。取开发侧准入返回的 `review_scope`，交给[受控检索](sealed_probe.md)前还须由保管者核验独立性、封存、实验环境及时间顺序。不要把留出问题交给开发侧，不要把以下私有文件交给模型或放进 Git。

## 私有目录和先后次序

以下文件名相对于一个独立的私有文件夹。命令在仓库根目录执行。只在范围和预算均已核实后准备请求，并由获准的离线操作人保管凭证。

1. **准备 T05 输入。** `inputs.json` 的字段为 `mode=controlled`、`documents`、`cases`、`budget` 和 `approval`。原样取自已准入数据的全部目标文档，包括批准的可见全文。每个目标一份人工复核的案例，标记 `origin=manual_review`。冻结 A 原文、锚点和保护项。先用 `candidates.scope_hash(documents, cases, candidates.Budget(**budget))` 得出待核摘要。授权方在 [T05 格式](candidates_engineering.md)的批准文件中另记 `origin=manual_review` 和带时区的 `reviewed_at`。预算按全部 12–20 个槽位预留，每个槽位最多一次，跳过的名额不可转移。
2. **保存初次导出。** 用 `prepare_geo_candidates.py --inputs <输入> --out-dir <私有目录>/frozen` 导出原页、账本、摘要及分开的两组请求。将后文的设计摘要交预注册复核人核实后记录到 `design.json`。复核前不得生成。只向模型提供对应请求内容，普通改写端不能读诊断、隐藏对照、候选版本及分组账本。
3. **按请求逐条回收。** 所有实际请求各有一条 T05 响应，另含不重复的 `execution_id`、`model_hash`、`settings_hash`、`started_at`、`finished_at` 和 `usage_reference`。记录失败、拒答和取消，保留相应实际调用次数和用量。调用必须能对账输入、输出、耗时和费用，未调用则输入、输出、费用均为零。失联导致用量未知时须先对账，不能记成零。用 `--inputs <输入> --responses <响应> --batch-id <冻结编号> --out-dir <新目录>` 生成待审清单。
4. **分别审核。** 待审记录按 `candidate_id` 逐条使用 T05 审核格式，并附 `origin=manual_review`、`reference` 和 `reviewed_at`。按上一步的原响应、原编号，再加 `--reviews <审核文件>`，这次把 `--out-dir` 指向全新的 `returned` 目录。核验器将重新推演输入、原页、账本、请求、响应、候选、审核和两个摘要，要求与两次保存的结果逐项相同。
5. **冻结实际副本。** `decisions.jsonl` 每槽一行，覆盖接受、驳回、失败、跳过和无须修改。经 T05 审核通过的用 `action=use_candidate`，其他一律显式 `action=retain_original`。每行记录 `candidate_id`、`origin=manual_review`、`reviewer_id`、`reviewed_at`、`reason`、`reference`、`version_checked`，实际版本的 `version_hash`（规范文本）和 `raw_hash`（UTF-8 原文），逐项判断 `wrong_entity`、`wrong_action`、`protected_damage` 和 `effective`。新增原子主张填入 `claims`，按 `claim_id` 与采用的事实 ID 一一对应并标注 `support`。未新增用空数组。安全核对不通过须驳回，不能发布不实版本。无修改时不将有效修复置真。
6. **最终复核。** 将下述最终核对摘要交给负责人，留存 `release.json`。所有时刻均含时区，所有日期仍须有效。依次核对先获准、再冻结、再执行、再审候选、再审各槽实际版本、最后核准。仅有采集日且无时区时，保守取最晚可能采集时刻。事后拼填顺序不构成独立证明。

## 摘要怎样填写

`design.json` 与 `release.json` 均由复核人确认 `origin=manual_review`、`approved`、`reference`、`reviewer_id`、`reviewed_at`、`expires_at` 和对应的 `scope_hash`。另在设计中保留 `controls`。其中的 `targets` 以目标文档编号作键，每项仅有两项布尔判断 `should_repair`、`internal_fault`。内部故障属于负对照。还要登记相同的 `model_hash`、`settings_hash`（冻结模型文件和设置摘要），逐项确认 `no_holdout_access`、`block_and_facts_checked`、`conditions_checked`、`protected_complete`。摘要计算不含待填的审批结果。

以下为供获准操作人复用的 Python 片段，导入路径为 `apps/api`。`root` 是私有目录的 Path，`tables` 由资料准入提供，`controls` 是设计人已填写、尚未加入签批的对象。各段应按实际办理次序分别执行。

```python
from app.research import candidates, controlled_edits as ce
from app.research.evaluation_io import read_json, read_jsonl

i = read_json(root / "inputs.json")
batch = candidates.prepare(i["documents"], i["cases"], candidates.Budget(**i["budget"]),
                           approval=i["approval"])
design_scope = ce.design_hash(review_scope, batch, controls)

# 先有设计核准和执行记录，才计算最终核对摘要。
release_scope = ce.release_hash(
    review_scope, batch, read_json(root / "design.json"),
    read_jsonl(root / "returned/responses.jsonl"), read_jsonl(root / "returned/reviews.jsonl"),
    read_jsonl(root / "decisions.jsonl"))
# 留存最终核准后，才产生用于下游绑定的 edit_hash。
result = ce.verified_edits(tables, root, scope_hash=review_scope)
```

## 证据边界与核查

每条拟用证据必须能回到已获准留存和改编的第一方原文。来源、实体、原句偏移、审核人、有效期、保护项和用量须可逐一核对。来源根须标明一方，或登记为官方公开资料。缺口证据须独立于目标页。受限数量入口支持条件明确的正整数克、毫米、按键或设备数。事实的 `condition.copy_condition` 须与核准的原句条件逐字对应，包含电池、接收器、线材等条件也要一致。沿用 T05 原句语法，部分表格、区间、近似值、否定或不含某物的表述无法进入。不得为了通过程序而改写原始证据。缺证时可明确走无证据跳过。网页演示中另外的营业时段、连接方式模板未作为该实验的正整数策略。

输出 `variants` 供三臂检索，`controls` 为逐页判断，`repairs` 可按 T08 的修复口径逐槽复算。安全审核会排除一部分不合格候选，分析实际版本时须同时报告原始拒绝、失败和未应用的候选，不能从最终文本安全倒推生成过程无错。摘要核对只能验证记录之间的一致性，不能验证操作者身份、未经登记的重试或计费凭证真实性。

[12 项测试](../../apps/api/research/tests/test_controlled_edits.py)及 T05、补丁、评价、准入相关 67 项测试通过。使用虚构内存账本验证需要修改、人工拒绝、模型拒绝、内部故障和无需修改，对日期、预算、版本、重复登记、模型设置及证据条件注入异常。没有以虚构许可验证正式入口成功。运行示例为 `apps/api/.venv/Scripts/python.exe -I -B -S -m unittest discover -s apps/api/research/tests -p test_controlled_edits.py`。
