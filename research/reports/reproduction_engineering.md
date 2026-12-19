# MVP-T10 合成样本的离线复算

2026-12-19 在 Python 3.14.3 下验证。三家虚构餐饮商家、8 页、6 道开发题。18 个预定单元中有 17 条合成回答，另 1 条注入失败。真实模型调用、真实回答、独立人工审核和网页发布均为 0。此处只验收程序。正式无线鼠标实验、真实平台效果和商业收益仍待验证。

## 一条命令生成并核对

从仓库根目录执行。只用标准库，可以把示例中的 Python 路径换成本机解释器。

```powershell
& apps/api/.venv/Scripts/python.exe -I -S apps/api/scripts/reproduce_geo.py
```

[命令行](../../apps/api/scripts/reproduce_geo.py) 在 `research/local/reproduction-<随机编号>` 生成独立目录，再从仓库内的合成输入和代码重新计算一次。终端 JSON 中的 `verified` 为真且退出码为 0 时，可打开 `report` 指向的中文报告。第二次计算仅核对文件，不会增加观察单元。运行器拒绝覆盖目录，无真实模型入口。

也可指定新目录，之后只读核验原包。验证时使用原版本代码和样例，在临时目录重建，原包内的任何数据都不会被当作新的回答或标签使用。

```powershell
$py = 'apps/api/.venv/Scripts/python.exe'
$tool = 'apps/api/scripts/reproduce_geo.py'
$where = 'research/local/reproduction-' + [Guid]::NewGuid().ToString('N')
& $py -I -S $tool --out-dir $where
& $py -I -S $tool --verify $where
& $py -I -m unittest discover -s apps/api/research/tests -p test_reproduction.py -v
```

初次独立计算及只读核验的 `data_hash` 为 `78bcb5b7551f37d8ca32866a01b453151b58c4023d541e326ff350fad4d99d98`，`reproduction_hash` 为 `e70ef926c949cfc09eac9aa149d8859d7224be269a331541fb0cf06f05af5f35`。曾将清单所列的 17 个 Python 文件和脚本 `INPUTS` 所列 9 个合成输入按相对路径复制到空白临时目录，使用同一解释器加 `-I -S` 重跑并只读核验，复算指纹相同。

补充重复数量和相邻限制语句的核对后，计算再次通过。合成原始输入未更换，运行记录包含程序版本。新 `data_hash` 为 `58f7a884fd99365884763288bdd8b5c6524a238431d41d64f4e6093adc98f2c7`，`reproduction_hash` 为 `4fd52a6a77f44867b6a59db314043cfcaf77ef5573939e43d40bfb7eec53a8f0`。在空白临时目录生成复算包再次得到此指纹。

运行 `& apps/api/.venv/Scripts/python.exe -I -S -X utf8 apps/api/scripts/package_study.py`，可在 `.local/goal/study/` 得到可携带的研究复算 ZIP。解压后按包内 README 操作。生成器只选择明列的源码、虚构开发题、已公开格式的实验轨迹和报告，重新生成一次合成实验。它不读取已有的本地实验目录，也不包含模型权重或真实商家网页。出包前在空目录重算检索、两版诊断、本地问答和合成实验，打包后逐文件读回比对。

包记录了精确 Python 版本、代码和输入的字节哈希。换行格式、解释器或代码版本变化后，应生成新包并单独记录。旧包核验失败时先检查版本与报错文件，保留原包。

## 手算核对与反例

各格是有支持的目标页引用数除以该组有效回答数。标记必须出现在回答里，指向实际送入的目标页，且该页支持相关主张。D−B 和 D−A 只比较共同有效的题，按百分点计算。

|虚构商家|A 原页|B 手写改写|D 按证据处理|共同有效题|D−B|D−A|
|---|---:|---:|---:|---:|---:|---:|
|青铃小馆|0/3|0/3|0/2|2|0|0|
|云芽面屋|1/1|0/1|1/1|1|+100|0|
|豆灯粥铺|0/2|0/2|0/2|2|0|0|
|总计|1/6|0/6|1/5|5|+20|0|

**这组差异不能证明改写有效。** 唯一的 D−B 差异来自云芽面屋 q2。D 识别为内部检索问题并保留原文，A、D 都引用了目标页。B 摘录了青铃小馆的页面。共同五题中 D、A 均为 1/5。真正补写了“周末儿童餐椅数量为6把”的青铃小馆在两条有效 D 回答中都未获目标页引用。豆灯粥铺保留原文，也没有获引。

第 2 个预定单元 q4/D 以 `injected_simulation_failure` 结案。它不进回答分母，检索已执行，仍进检索分母。q4/A 和 q4/B 明确拒答，均进回答分母，并在主指标计 0。前五命中为 A 4/6、B 3/6、D 4/6。按首个失败环节归类，1 个模拟请求失败，6 个未命中目标页，2 个目标页未实际送入，7 个虽送入但未引用，2 个有支持的目标页引用。未命中含刻意设置的干扰题。

每条非拒答样例以摘录的整句为一个测试主张。每组均为 5/5 符合虚构原文，不代表完整答对。例如 q3 只摘录了其他商家的粥品，未回答无糖条件。[计划](../fixtures/trial/plan.json)没有自然推荐题或预登记事实采纳机会，这两项均应为 NA。计费口径覆盖 18 个回答单元和 6 个副本决策，模型费用和 Token 均为 0，模型时延未知。不作显著性推断。

## 如何定位原始证据

|步骤|包内文件|核对方法|
|---|---|---|
|原页与问题|`inputs/documents.jsonl`、`inputs/queries_dev.jsonl`、`trial/plan.json`|按题号查目标商家、页面、A/B/D 版本和背景哈希。餐饮样例仅借用无线鼠标配置的检索参数。|
|修改与回退|`inputs/cases.json`、`inputs/decisions.json`、`proposals.jsonl`、`variants.jsonl`、`repairs.jsonl`|输入副本文件只取 B，D 由[补丁流程](patches_engineering.md)重新生成。以页面 ID、提案 ID、版本哈希核对来源和改动。|
|索引与匿名来源|`probe.json`、`trial/audit.jsonl`、`trial/contexts.jsonl`|以 `probe_id` 查看候选和排名、匿名角标对应的页面及片段。6 题 A/A 一致。|
|实际送入与回答|`trial/schedule.jsonl`、`trial/journal.jsonl`、`trial/answers.jsonl`|核对顺序、请求、实际片段和返回状态。拟送入和实际送入可能因 96 字符预算不同。|
|标签与定位|`trial/review_tasks.jsonl`、`inputs/reviews.jsonl`、`evidence.jsonl`、`results.jsonl`|由 `task_hash` 绑定回答和来源。页面偏移以 NFKC 和空白归一化后的字符为准，左闭右开。失败保留在 results，无审核任务。|
|复算|`cases.jsonl`、`metrics.json`、`report.md`、`manifest.json`|先按探针 ID 查各环节，再按题号、组别、商家查有效性与分母。清单包含代码和输出指纹。|

例如 q2/D 的探针 ID 为 `996a84edab1e63e8146da531fb63b16a`。在 `cases.jsonl` 查到 S1，沿 `claims[].links[]` 核对页面 `yi-menu`、版本、引用原句和页面起止位置，再比对原页和 D 副本。q5/A 和 q5/D 的目标页都排第 5，因字符预算没有实际送入，不可算作引用。

[回答标签](../fixtures/reproduction/reviews.jsonl)每条包含两份完全相同的测试副本，仅用于核对 [T07](attribution_engineering.md) 的接口。其一致性统计不能用于主张人工一致性。[修改标签](../fixtures/reproduction/edit_reviews.jsonl)单独固定六个副本的新增主张和判断理由。B 组将全页视为一个改写块。D 组新增事实能补上预定缺口只说明资料得到了补充。所有标签都与实际任务或版本绑定，回答或副本漂移会阻止复用标签。

[复算器](../../apps/api/app/research/reproduction.py)调用[本地账本](trial_engineering.md)和[统计模块](evaluation_engineering.md)。时钟和本地耗时使日志及其摘要的字节指纹随运行变化。核验时额外检查账本事件链、请求身份、完整回答及摘要。文件锁仅用于协调写入。哈希可发现版本偏差，不能证明资料许可或提供外部公证。[新增 10 项测试](../../apps/api/research/tests/test_reproduction.py)均通过，全套离线研究测试 92 项通过。测试覆盖分母、负对照、篡改、标签过期、禁用联网和重复运行。
