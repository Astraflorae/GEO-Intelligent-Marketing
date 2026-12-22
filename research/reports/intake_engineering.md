# 无线鼠标资料导入与独立封存前预检

导入前可先用[逐页资料清单](../../docs/delivery/rights_check.md)排查缺失记录。工具不读取凭据和快照文件，不能替代下文的正式审核。

2026-12-19。当前候选清单**不能封存**。七张表的结构检查通过，获准核心商家、获准全文页、已审可用事实、已审开发题和独立留出题均为 0。未读取任何未经授权的真实全文，未访问网站、数据库或模型，未生成留出题、授权书或正式回答。

## 复算现有清单

在仓库根目录运行。无参数时[命令行](../../apps/api/scripts/intake_geo.py)只读[候选七表](../datasets/wireless_mouse_v1/README.md)和[既有配置](../configs/wireless_mouse_v1.json)。退出码 1 表示仍有缺口，2 表示输入无效或前置检查失败。只有计算范围摘要成功或私有材料通过相应阶段时才返回 0。摘要本身不构成审批。

```powershell
$py = 'apps/api/.venv/Scripts/python.exe'
$tool = 'apps/api/scripts/intake_geo.py'
& $py -I -B -S $tool
$LASTEXITCODE
foreach ($pattern in @('test_intake.py','test_manifest.py','test_bm25.py','test_trial.py')) {
    & $py -I -B -S -m unittest discover -s apps/api/research/tests -p $pattern
    if ($LASTEXITCODE) { throw $pattern }
}
& $py -I -B -S -m unittest discover -s research/tests -p test_dataset.py
```

本次返回 1。按配置的 3 家、9 张目标页、36 张背景页、18 道开发题、30 道留出题计算差额。开发题已有 6 条拟稿，距离数量目标还缺 12 条，距离已审目标还缺 18 条。通用设计允许 6–10 张目标页、30–50 张背景页，调整具体计划需新配置并重新绑定审核记录。

|核对项|现存材料和本次发现|
|---|---|
|商家与页面|4 家候选，11 条页面元数据及 11 条来源记录。11 页均未分配正式角色、未核研究与本地留存许可，尚无已绑定的全文快照。|
|产品身份|11 个产品都缺 SKU 或审核后可替代 SKU 的识别依据。绿联 M520、MU102 的版本为 unresolved，9 条相关事实保留待确认标记。|
|事实|45 条摘录事实待人工审核，冲突状态均未评定。原值能在已存摘录中定位，不足以确认官网全文和有效性。|
|开发题|6 道均待审核。询问产品净重能否确认包含电池的一题没有确定证据，保留未知，无法用作肯定性竞争对照。|
|竞争覆盖|6 条题目对照均未列齐其他两品牌。共列 6 项待审候选，其中 3 项无法逐条肯定所问条件。由机器核对通过的部分也不自动取得人工认可。|
|留出与运行|0 道独立留出题，未封存。配置为禁止生成、禁止联网、0 元预算，实际生成 0。|

三项候选缺口可由 `competition.jsonl` 和 `facts.jsonl` 的关联复查。`dev-weight-light` 所引 MU102 重量没有说明是否排除接收器和线缆。`dev-weight-included` 所引 MT760NL 的电池计入状态未知。`dev-approximate-weight` 所引 MT760NL 未标近似值。三例都要回到授权原文核实。缺少适用条件不能作为明确违反条件的困难干扰证据。

与 [T01 审计](data_readiness.md) 的三项摘要一致。逻辑数据为 `4f6b16231756ae133c4a4ee632ba3d2c08c11c36106451598c588174b8f83373`，逐表记录为 `4a851f2f1fd09a3baa4b5bd65c30ed19ad1334223f3bbd6858f86482d650f78b`，配置为 `0dab0a3ab044d947f6f0c065f2a287ae25c73c19820239fd8999c44e06817b06`。同一页面可同时有多项缺口，各检查的计数不能相加作为样本量。

## 私有导入约定

以下是有真实凭据后的离线操作契约，未在真实许可材料上执行。[导入模块](../../apps/api/app/research/intake.py)复用 T01 验证器、严格 JSON 读取和 T03 原文索引。公开目录不接受私有输入输出。可使用仓库外受限目录，仓库内仅允许 `.local/goal` 或 `research/local` 下的私有目录。忽略版本控制不能取代文件访问权限。命令示例中 `$batch` 和 `$custody` 分别由资料管理员、独立评测员在各自受限环境配置，不能相互嵌套。可用 `--config` 指向另行审核的离线配置，所有步骤须保持同一版本。

1. 资料管理员准备符合[原标注指南](../datasets/wireless_mouse_v1/annotations/ANNOTATION_GUIDE.md)的七表。只保留本次授权范围内的正式页面。开发侧 `competition.jsonl` 仅含开发题。文档表仅存元数据，不内嵌 `text`。每条记录要求 `origin=observed`、`content_scope=full_text`、`capture_method`、原字节 `full_text_hash`、归一化 `normalized_text_hash`、目标或背景角色与审核状态。正文为原样 UTF-8，文件名为 `snapshots/<full_text_hash>.txt`。来源表反向绑定页面、URL、采集时间及精度、HTTP 状态、内容范围、采集方式和相同字节摘要，需有 `full_snapshot_stored=true`、`manual_confirmation=approved`。商家官方域名逐项登记。商家和页面的研究、本地留存均须允许，目标页另需改编许可。
2. 只计算元数据范围。按键排序的紧凑 UTF-8 JSON 使用 SHA-256，保留行序、观测时间和完整配置。范围为 `["mouse-intake-1", config, 七表元数据]` 的摘要。

```powershell
& $py -I -B -S $tool --bundle $batch --scope permissions
```

3. 权限审核人员在 `permissions.jsonl` 逐页关联真实依据。同一凭证可按其实际覆盖范围引用多次。每页恰好一条记录，包含 `origin=documented_permission`、`document_id`、上一步的 `scope_hash`、`reference`、`proof_hash`、`access_method`、`capture_authorized`、`rights`、`reviewer_id`、`reviewed_at`、`valid_from` 和 `valid_until`。时间为带时区 ISO 8601，许可起点包含、终点不包含。采集方式须一致且已确认授权。权限对象必须与页面记录一致，`redistribution` 明确为 `approved` 或 `not_authorized`。凭证原始字节放在 `proofs/<proof_hash>.bin`。程序逐项核对后才打开首张快照，任何缺失、过期、散列不符或模拟记录都会阻止正式导入。程序不解释许可文本，也不替代权利人确认。
   **采集时间也要核对。** 导入时许可仍须有效，采集时刻也须在许可期内且不能晚于当前时刻。精确时间按时区折算。如果只记了日期且缺少时区，预检保守地覆盖 UTC+14 到 UTC−12 的全部可能时刻。整段时间必须已经过去且均受许可覆盖。边界不明时返回 `capture_time_unconfirmed`，请从真实采集记录补证，避免猜填时分或时区。

4. 把全文按原始字节散列查验后解码，重新计算含正文七表的范围和权限表摘要的组合摘要。用实际人工复核决定填写 `review.json`，包含 `origin=manual_review`、`scope_hash`、`reviewer_id`、`reviewed_at`、`reference`、布尔值 `approved` 和非空 `development_team_ids`。原始判断、裁决、依据和理由保留在引用的受限复核记录中。

```powershell
& $py -I -B -S $tool --bundle $batch --scope review
# 完成人工核对后可仅检查开发集，不提供 --out 即不写文件
& $py -I -B -S $tool --bundle $batch
```

5. 独立评测员在私有目录准备 `questions.jsonl` 与同题号的 `competition.jsonl`。每份恰好 30 条，每商家 10 题。题目须有 `origin=independent_evaluator`、`split=holdout`、实际 `reviewer_id` 和封存前确定的布尔值 `natural_recommendation`。只有自然推荐问题填 `true`，其余填 `false`，不能用数字或字符串代替。题干与编号不要保留首尾空白。逐题附 `reviewed_at` 时须带时区。先计算开发审核记录、私有题和竞争表的组合摘要。独立评测员的 `review.json` 沿用人工审核基本字段，改用该摘要，并逐项声明 `independent`、`no_training_exposure`、`no_ranking_based_selection`。最终核准不得早于开发审核或已记录的逐题审核。系统排除已声明的开发人员、开发批次审核人、事实审核人及开发题中列明的审核人。代号按 NFKC 和大小写折叠后比对，拒绝空值、首尾空白和控制字符。程序无法确认人员真实身份、其他代号或历史接触情况。

```powershell
& $py -I -B -S $tool --bundle $batch --custody $custody --scope custody
# 仅评测员在完成真实复核后执行
$release = Join-Path $custody 'release'
& $py -I -B -S $tool --bundle $batch --custody $custody --out $release
```

6. 仅全部检查通过才能新建输出目录。使用私有题时，输出必须位于评测员目录内。七表含开发题与合并的竞争对照，另附 `intake.json` 摘要。私有题原文保留在原文件。程序不运行留出检索，只构建原版 BM25 索引确认可索引性。评测员复核摘要后，再以该输出目录和私有原题运行既有 [seal_geo_holdout.py](../../apps/api/scripts/seal_geo_holdout.py)，沿用同一审核人，并用 T01 的 prepare 和 validate 复核封存及工作区身份。已有封存入口不会主动调用本工具，须保存双方审核及预检回执，避免把单独的结构通过当成完整审计。

## 证据边界与测试

[逐项校验](../../apps/api/app/research/intake_evidence.py)检查商品标识、地区、版本、观测时间、来源根、原文位置和数值单位。无 SKU 时需 `identity_basis`。证据区间为原始全文的 Unicode 码点半开区间，`offset_unit=unicode_codepoint`。重量和长度仅支持一处明确读数并沿用原有换算规则。事实有效期使用日期，冲突状态需明确为 `none`、`no_conflict` 或 `resolved`，开发及私有题需通过使用审核。

逐题核对被引用产品的属性、单位及限定条件。当前支持 `known`、`eq`、`lt`、`lte`、`gt`、`gte` 和闭区间 `between`。DPI 预设档另支持 `contains`。目标及满足项需覆盖全部条件。困难干扰项必须有至少一条同适用范围下的明确反证。未知条件、单位不符、约值冒充精确值和未实现的约束保留未确定。机器无法核实自然语言与结构化标注语义是否一致，不能取代人工检查。规范化后的品牌、型号、题族与题文重合仅能发现部分污染，仍需人工排查改写和模板复用。

预设档要求单位 `dpi` 和 `condition.scope=listed_steps`，原文整栏列出具体正整数。核对原始页的前后边界，以免把 1200 DPI 截为 200 DPI。区间端点不自动算预设档，未列出也不足以认定不支持。电池尺寸与化学类型、接收器名称与插头形状分别核对。可切换数量的上限不能当作已连接的数量。检查见[边界测试](../../apps/api/research/tests/test_intake_semantics.py)和[开发题选页核查](mouse_dev_workshop.md#九个目标页能否覆盖开发题)。

预检还会拦截题干中的显式评测标签，如 `[arm:D]` 或 `target_document_id=...`，以及题干和题号中可确认的商家、产品、文档和事实编号。内部编号去除分隔符后至少 6 个字符，纯数字至少 8 位，防止把常见短代号和设备数量全部误作泄露。型号、品牌名与别名另行检查。短代号、自然语言暗示及隐蔽改写仍需人工排查。

**证据采纳的分母。** T01 要求 `expected_evidence_ids` 全部指向原目标文档，T07 只接受这些已登记事实的采纳判断。某题若只有其他网页的新增证据可支持，即使是同一型号也无法作为这份题库的合格目标题。D 副本从另一份一方资料补入的事实不能直接计入原题的事实采纳数，不能将外页事实编号改绑到原页。目标页实际被引用且支持相关主张仍单独核查。若另行研究新增事实的采纳，须在独立封存前制定跨页证据登记与评分方案。

本次 [26 项导入测试](../../apps/api/research/tests/test_intake.py)与 T01、BM25、trial 相关测试共 92 项通过。测试复用现有内存合成材料，核验来源漂移、单位与条件、泄漏、审核身份、到期拒绝、快照原字节变化、私有路径脱敏和七表往返。新增回归覆盖采集许可边界、时区换日、开发题审核人重合、数字截断、题目预登记、时序、空白、长编号和标签线索、短代号误报。重量和长度须在整段引文中只出现一个可识别的带单位读数，且与原值一致。例如“净重 180 g”不能摘出“80 g”，同时列净重和毛重的引文需缩小到有明确语义的一处。

合成材料仍被真实导入入口拒绝。没有用虚构许可跑通正式批准分支。[trial.prepare](../../apps/api/app/research/trial.py) 仍仅接受虚构样例，开发题检索入口仅接受 dev。开发侧应在独立封存前完成 [B/D 副本核验](controlled_edits.md)。正式研究还须通过[封存复核](sealed_probe.md)及[受控执行入口](../../apps/api/scripts/controlled_geo.py)的独立预算和模型授权检查。
