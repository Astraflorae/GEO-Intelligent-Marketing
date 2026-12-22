# T07 主张与引用双人复核

本页供主持人使用。给练习同学的文件仅包括各自的 HTML 和[中立操作说明](claim_rehearsal_guide.md)。两名同学分开填写。出现不同意见时，交第三人独立裁决。

## 适用范围

[工具](../../apps/api/scripts/claim_blind.py) 调用 [T07 的原始核验逻辑](../../apps/api/app/research/attribution.py)，从计划、检索轨迹、上下文和回答重建全部可复核任务，与 `review_tasks.jsonl` 逐项核对。只有一份任务文件时无法验证原始回答、核对来源定位或完成计分。失败记录继续保留在分母中，不分配给审核人。原有的 [96 条餐饮盲审](blind_review.md) 使用另一套问卷和指标，不能混用。

| 模式 | 输入与边界 | 批次输出目录 |
| --- | --- | --- |
| `rehearsal`，默认 | [本地演练](local_rehearsal.md)的固定餐饮合成材料。核验原始日志、请求、回答与基准摘要。即使由同学真实填写，标签仍标记为 `kind=synthetic`，正式样本数为零。 | `.local/goal/claim-blind-<批次名>` |
| `synthetic` | `--source <目录>` 指定其他合成 T07 记录。目录含 `plan.json`、`audit.jsonl`、`contexts.jsonl`、`answers.jsonl`、`review_tasks.jsonl`。如需计分，首次发放前还须有同目录的 repairs.jsonl。仅供开发。 | 同上 |
| `controlled` | 依照[受控运行要求](controlled_run.md)准备 `--bundle`、`--custody`、`--seal`、`--edits`，按需指定 `--config` 和 `--model-dir`。每条命令重新调用原有 `conduct(action="verify")`，只接受核验通过的 `answers-v1` 完整留出批次。正式记录为 `kind=human`。 | 保管目录中的 `claim-blind-<批次名>` |

正式模式不接收任意任务路径，不生成批准，不启动推理。正式资料进入人工环节前，主持人还须核实授权允许交给相应审核人。若核验不通过，保留原始输入并核对权限或版本，不能把资料改标为合成样本绕过核验。

## 主持人如何核查审核人员是否接触过分组

受控批次有可复核的回答时，主持人可在发放问卷前先核对拟用代号。将 `proposed.json` 放在保管目录内，内容形如 `{"initial":["reader-1","reader-2"],"adjudicator":null}`。若已有裁决人，将 `null` 换成第三人的代号。示意名称请替换为团队实际登记的代号。不要将姓名、身份映射或代号写入命令行。

在[受控回答](controlled_run.md)的同一台设备上，沿用已核准的路径变量。自定义配置须沿用原 `--config`。以下操作只核验候选名单，不发卷、不改档案、不代替授权。

```powershell
$review = @('-I','-B','-S','-X','utf8','apps/api/scripts/claim_blind.py','--mode','controlled',
            '--batch','review-01','--bundle',$bundle,'--custody',$custody,'--seal',$seal,
            '--edits',$edits,'--model-dir',$model)
& $py @review check-roles (Join-Path $custody 'proposed.json')
```

系统从同一次只读验证中提取开发团队、开发批次审核、事实或开发题审核、编辑流程、留出题保管和运行批准六类记录。代号采用与准入时相同的 Unicode NFKC 归一化和大小写折叠。只要同一代号在多类记录中出现，`roles` 就会列出各个类别，初审与裁决分别按人数去重。核验输出不列代号。角色类别本身也可能在小团队里间接指向个人，请仅在主持人的受控环境查看。

| `review_roles.status` | 主持人如何解读 |
| --- | --- |
| `role_overlap` | 发现同代号角色重叠，`count_as_independent_blind_review` 为 `false`。核实是否同一人、是否见过组别、原文或其他人的答卷。拟发卷时可调整人员，已收卷时保留原始记录，不能将该批直接计作独立盲审。 |
| `manual_verification_required` | 未查到相同代号，独立性仍为未知值 `null`。同一人使用不同代号、私下共享材料等情况只能由主持人核实。 |
| `no_ballots_checked` | 本次仅准备或核对空表，未检查答卷。 |
| `no_reviewable_answers` | 没有成功回答，未进行人工审核。 |

审核人可能因职责不同而接触不同材料。例如知悉预算不一定见过分组。程序只提示风险，保留全部预登记样本和指标，不能仅据角色名称认定实际泄盲。两名初审及裁决代号必须互异的原规则照常执行。

`check` 检查交来的单张初审卷，检查裁决卷时会同时重核两张初审卷。`compare` 核对两张实际初审卷。`finalize`、`replay`、`score`、`verify-score`、`support`、`verify-support` 均从该批实际原始卷重建判定，不沿用拟用名单。受控批次的 `private/final`、`private/score-v1` 和 `private/support-v1` 各附一份经凭据核验的 `review-roles.json`，两份 Markdown 报告开头同时显示警示。正式回答计数仍只表示成功回答数。练习批次不导入人员名单，原有复算格式不变。

上述角色核对仅用[合成答卷测试](../../apps/api/research/tests/test_claim_roles.py)验证，包含同人多角色、全角与大小写、裁决人重叠、未发现重叠、全失败、篡改和重算。没有真实审核人参与，不能作为受控批次正向验收证据。

## 从发放到复算

在仓库根目录用 Windows PowerShell 运行。以下以默认练习为例。每次新发放使用新批次名，后续命令保留相同的批次名、输入路径和模式选项。所有选项放在子命令前。

```powershell
$tool = 'apps/api/scripts/claim_blind.py'
$batch = 'practice-01'
$run = @('-3.14', '-I', '-S', '-B', '-X', 'utf8', $tool, '--batch', $batch)
py @run prepare
py @run verify
```

1. `prepare` 写入 `review-1.html`、`review-2.html` 和私有映射。已有批次不会被覆盖。复用原批次请直接执行 `verify`。生成的两个文件使用独立随机盲码和任务顺序。不得将整个文件夹、原始映射、评测计划、私有日志或答案统计提供给审核人。
2. 分别发放不同的审核代号，使用 1–32 位英文字母、数字、下划线或短横线。收卷时核实身份和独立填写过程。代号大小写视作相同。主持人单独保管代号对应关系。
3. 自备经授权、覆盖完整商家范围的中性编号表。默认接受计划中的商家代号，需要额外商家时，可在首轮及所有后续命令加 `--extra-merchants <JSON文件>`，内容为额外代号的字符串数组。事实核对资料按获准的统一目录发放，不能按题列出应采纳事实或目标页面。练习材料没有登记采纳事实。其他研究若不能提供中性核对资料或无法明确编号，先暂停对应判断，禁止猜填。
4. 两份完整 JSON 分别回收至私有目录。草稿无法回收。将下列路径改为实际文件。初审的两份文件可以任意顺序提交。

```powershell
$a = '.local/goal/returned/a.json'
$b = '.local/goal/returned/b.json'
py @run check $a
py @run check $b
py @run compare $a $b
```

若 `adjudication_required` 为真，单独将新产生的 `adjudicate.html` 交第三人。只展示有分歧的任务与两份去身份的意见，随机交换展示次序，去除初审自由文字。第三人独立重填全部相关判断并逐项写明理由，回收后执行以下命令。

```powershell
$c = '.local/goal/returned/decision.json'
py @run check $c
py @run finalize $c
```

若无分歧，直接运行 `py @run finalize`，不附第三份答卷。两种情况最后均执行 `py @run replay`。仅在退出码为 0 且复算成功后，消费 `private/final/` 中的记录。

| 文件 | 用途 |
| --- | --- |
| `reviews.jsonl` | 两份初审及必要的第三人决定，保留原任务哈希，可按 [T07](attribution_engineering.md) 独立重算。 |
| `results.jsonl` | 送入同批次 [T08 计分](evaluation_engineering.md)，与原 `plan.json` 和 `repairs.jsonl` 对齐。 |
| `evidence.jsonl` | 审核主张、角标、实际入模片段及页面双重位置。 |
| `summary.json`、`receipt.json` | T07 一致性、覆盖和复算凭据。原始初审答卷另存于 `private/initial.json`。 |

## 从原始答卷复算到 T08

正式批次的主持人保留同一组模式和路径参数，在完成 `finalize` 后追加以下两个子命令。下例的 `$custody` 等变量指向已核准的本机私有目录，须与发放时完全一致。若使用自定义配置、额外商家目录或模型路径，也要沿用。

```powershell
$run = @('-3.14','-I','-S','-B','-X','utf8',$tool,'--batch',$batch,'--mode','controlled',
         '--bundle',$bundle,'--custody',$custody,'--seal',$seal,'--edits',$edits)
py @run score
py @run verify-score
```

- `score` 直接调用受控运行的只读验证，重新检查封存、授权、改写记录、运行摘要和时间顺序，再从原始初审及必要的裁决记录重建 T07，与已归档结果逐项比较。T08 只使用这次在内存重建的结果与同批的改写台账。无需手选或复制结果文件，不启动模型。
- 输出位于该批次的 `private/score-v1/`。除 [T08 的四份文件](evaluation_engineering.md)外，还有最后生成的 `receipt.json`，记录运行、盲审、计分输入和四个文件的摘要。`verify-score` 重复上述来源核验并逐字节核对文件，不重写。原有输出不能覆盖。核验失败时保留原件和日志，先排查变动来源。
- 若整批均未成功，且原始运行记录逐格完整，直接用新批次名运行 `score` 和 `verify-score`。不会发空表或虚构审核结果，`review_state` 为 `no_successful_answers`，回答效果值缺失，保留全部失败原因。只要有一条成功就必须走完正常审核。删除任务记录会触发校验失败。
- 默认的 18 条本机餐饮练习没有编辑台账，仅供 T07 练习，不能据此计算改写效果。已有且无编辑绑定的旧版合成任务仍可回放 T07。需要测完整衔接时仅使用预置合成测试。

```powershell
py -3.14 -I -S -B -X utf8 -m unittest discover -s apps/api/research/tests -p test_claim_score.py -v
```

## 目标页是否支持每次引用

原主指标只要求实际入模的目标页充分支持至少一条相关主张。例如一段回答中，打烊时间正确且有引文支持，开门时间却与同一来源矛盾，主指标仍然达标。为了让审核人能追查后一类问题，[补充统计](../../apps/api/app/research/target_support.py)要求在主指标达标的基础上，引用该页的所有主张都得到充分支持，且没有孤立的目标页角标。它不保证其他页的引用正确，也不保证回答完整。两项都使用包含拒答在内的成功回答作分母。

先完成 `verify-score`，再沿用同批次参数。每次操作都重新核验运行、原始答卷、主计分文件和凭据。补充结果另存于 `private/support-v1/` 的 `support.md`、`support.json` 和 `receipt.json`，不改动原主结果。已有结果只复核，不能覆盖。

```powershell
py @run support
py @run verify-support
```

各组列出成功、失败、拒答、两项分别达标和只达到主指标的回答数。同一回答可以同时有混合判定和未知判定。对同一主张重复引用一个来源只算一对，孤立角标按每次出现计。对 D 与 B、D 与 A，根据双方都成功的同一组题分别计算两个口径的差值，列出改善、退步和不变题数。差值使用百分点，零配对显示缺失。总体和各商家分开查看。补充表是描述性核查，不替换预先设定的检验。正式批次尚未产生可报告结果。

### 用同一道题演示

[演示脚本](../../apps/api/scripts/support_walkthrough.py)只读仓库的虚构餐饮样例。切换原句、重复编号、末尾再列来源、另加错误时间、只列来源和多出未知编号，分别经过 T07 和 T08 复算。打开新目录中的 `引用核查演示.html` 即可离线演示，`counts.json` 保留数值和各版本摘要。不得用这份演示训练正在独立评分的审核人或作答卷参考。

```powershell
py -3.14 -I -S -B -X utf8 apps/api/scripts/support_walkthrough.py --out .local/goal/delivery/support-demo-new
```

## 核验规则和局限

- [收卷校验](../../apps/api/app/research/claim_blind.py)核对票据、版本、顺序、任务覆盖、两个不同的初审代号和带时区的填写时间。原句位置按 Unicode 码点计算，从零开始，左闭右开。每个引用必须对应实际角标，挂到主张但未入模的编号只能登记无法判断、原因及空证据。未挂接的角标须逐一说明。纯拒答沿用旧格式，其他回答单独标记 `kind=unlinked`。不得把角标的一部分划在主张内。采纳事实必须属于预登记范围且主张正确。
- 原始表格完整保留。对比时按原文位置排序并统一生成主张编号。标签或解释出现差异就交第三人处理，裁决者不得与两名初审重名，裁决时间不得早于任何初审。初审一致时拒绝第三人改判。审核时间不得在未来。带运行日志的批次要求填写时间不早于末次回答登记。
- 新批次在生成时保存 HTML 的 SHA-256 和任务包摘要。未变动的原始表单可跨模板更新回收。早期本地无摘要格式需保留原渲染版本。修改原始来源、盲码、表单或已归档输出会使相应校验失败。遇到错误先保存原件，必要时以新批次重新发放，勿直接编辑归档。摘要用于发现记录变化，不能鉴定提交人身份，也不能防止有权改写所有材料的人同时篡改原件与摘要。
- 界面隐藏分组和目标标记，问题、回答与原文中的商家名称仍然可见。软件不判断事实真假、独立性或审核人是否接触其他材料。主办方负责身份核查、资料访问、原始答卷保管以及疑难项处置。

## 工程验收

2026-12-22 新版两份空表各 18 项，使用不同盲码和顺序。核对移动和桌面布局、恢复草稿、逐项说明无法挂接的原因、第三人裁决和复算。已保存摘要的上一版通过复验。最早一版没有独立摘要，当前模板无法逐字节验证，原件留存，不用作新发放。练习没有回收人工答案。

2026-12-19 复核固定练习批次的 18 条任务，覆盖 6 道题、61 个显式角标，其中 3 个无法映射到入模来源。两份初审表通过文件核验。未代填任何一条练习意见，未生成练习一致性或正式实验结果。正式批次仅测试拒绝路径，尚无获准的真实留出批次可做正向验收。

2026-12-22 补验。六道餐饮合成题重复填充三家各十个位置，三组共 90 个单元。预置标签仅供程序测试，85 个成功位置和 5 个失败位置均进入复算，正式样本为零。另用三条手写样例验证第三人裁决、全失败、缺审拒绝、篡改检测和重复核验。

[11 项独立测试](../../apps/api/research/tests/test_claim_blind.py)使用三条已有虚构测试记录，验证双人发放、收卷、争议裁决、T07/T08 衔接、旧票据拒绝、模板变化及损坏档案。另通过 [3 项离线表单浏览器测试](../../apps/api/research/tests/test_claim_form.py)、T07 的 15 项测试和餐饮盲审的 6 项测试。预写标签只检验程序行为。

```powershell
py -3.14 -I -S -B -X utf8 -m unittest discover -s apps/api/research/tests -p test_claim_blind.py
```
