# 无线鼠标双人复核笔记回收

**先看分歧和缺失，再回原表核对。** 两人各自在同一版[离线复核表](../../apps/api/scripts/build_review_sheet.py)填代号、标记、导出 JSON。负责人把两份原始导出放在同一个受控目录，用[本地命令](../../apps/api/scripts/compare_mouse_notes.py)生成一份可用浏览器打开的 HTML。两份判断和所有备注都会保留。两人可以分开工作，回收前无须整理表格或改动 JSON。

这份报告仅供内部核对。它没有联网、数据库写入、正式审核、许可或生成入口。程序无法证明代号对应不同真人，也不能验证原始判断是否正确。以下验证只用临时虚构笔记，不代表已有真实人员完成复核。

## 第一次使用

1. 在仓库根目录用 PowerShell 运行下列第一条命令，或直接打开已有的 `.local/goal/review/wireless_mouse_review.html`。两人各自核对，依据不够时保留「待核」，退回时写明原因。请勿写入姓名、密钥、许可原件、全文或留出材料。
2. 负责人在本机受控目录 `.local/goal/review` 收齐两份 `mouse-notes-*.json`。下面用 `A.json` 和 `B.json` 代表实际文件名，可以直接替换命令中的文件名。第三条命令会在同目录新建 `pair.html`，已有同名文件时请改用新名字。

```powershell
& apps/api/.venv/Scripts/python.exe -I -B -S -X utf8 apps/api/scripts/build_review_sheet.py
$py = 'apps/api/.venv/Scripts/python.exe'
& $py -I -B -S -X utf8 apps/api/scripts/compare_mouse_notes.py A.json B.json --out pair.html
$LASTEXITCODE
```

3. 用本机浏览器打开 `pair.html`，在「待核清单」点型号和序号。先查两人意见相反的条目及退回未写理由的意见，再查缺行、待核和共同退回。原文摘录下列出各条事实和两份原始意见。桌面横向并排，窄屏按相同顺序上下排列。即使状态相同，两人的备注也可能不同。
4. 需要更正时，让对应复核人用同一版原表「载入笔记」后另行导出，保留旧文件，以新文件名重做比较。不要把 HTML 当作复核表导入。核对过和两人一致都不会变更 `verification_status`、`usage_status` 或许可。需要正式导入时仍按[资料预检流程](intake_engineering.md)办理。

## 结果怎么读

|退出码|含义|建议动作|
|---|---|---|
|0|两份笔记版本、编号、行序及格式均匹配，已生成报告|查看是否仍有待核、分歧或退回。0 不代表批准|
|1|已生成仅供排查的报告，至少一份文件缺行或行序改变|按编号查看尚存的判断。索取完整原始导出。原表不能直接恢复缺行或乱序文件|
|2|输入、路径、版本或输出检查失败|核实原始导出、权限、目录和新文件名。不要把已有同名报告当成本轮结果|

终端只列匿名计数或固定错误提示。对每条事实，依次检查下表条件，归入首个符合的类别。五类合计为 45。

|字段|含义|
|---|---|
|`missing`|至少一份文件没有该事实编号。报告保留另一侧现有内容|
|`pending`|两份都有该行，至少一人标「待核」|
|`disputed`|一人标「退回」，另一人标「核对过」|
|`returned`|两人均标「退回」|
|`checked`|两人均标「核对过」|

`returns_without_reason` 按未附理由的退回意见人次另计，同一事实可以计两次。`nonstandard_files` 计缺行或乱序文件数。`documents`、`spans`、`facts` 分别统计产品页、去重后的原文区间和候选事实。

## 如何避免错配

原表按产品分组，候选数据文件按事实记录顺序排列。以当前版本直接按行号拼接会错配 **43 / 45** 条。[回收实现](../../apps/api/app/research/mouse_notes.py)先验证原表固定四表的版本摘要，再按 `fact_id` 查找两人的意见。显示序号取自原始 `facts.jsonl`，可对照[来源复核记录](mouse_source_audit.md)。同一文档里区间完全相同的摘录只展示一次。起点包含、终点不包含，按 Unicode 码点从 0 计。

11 页共有 30 个不同原文区间，支持拆分为 45 条候选描述。同段可产生多个不同判断，例如第 38 和 39 行分别涉及设备数量、切换能力。应逐条检查，不能因其中一项可靠就连带确认其他项。30 个区间也不代表 30 个独立来源。

## 目录和兼容范围

- 三份文件须在同一已存在的本机目录内。可加 `--private-dir 'D:\受控资料\鼠标回收'` 指定团队自行管理的仓库外目录。仓库内只接受 `.local/goal`、`research/local` 及其子目录。请事先限制目录访问权限，避开同步盘和公开目录。忽略 Git 跟踪不能代替文件权限。Windows 检查固定磁盘、常见公共路径和重解析点，不能代替实际访问权限核查。POSIX 仓库外目录须为本人所有且组和其他用户无权限。
- 不接受输入文件硬链接、目录或文件重定向、跨目录路径和已有输出。输出为静态 HTML，无脚本和外链。报告含代号、备注、短摘录、候选版本及两份输入的 SHA-256，按原始笔记同等保护。文件摘要便于追溯版本，无法证明签名或审核人身份。
- 仅接收 `jianyin-mouse-notes/v1` 和原复核表固定快照。每份最多 128 KiB，代号最长 32、单条备注最长 280 个 UTF-16 代码单元。两人代号经 NFKC 归一和大小写折叠后须不同。空表、未知或重复编号、重复 JSON 字段、多余字段、超长备注、无效代号、错误快照均会拒绝。部分行缺失仅保留排查能力，不补造判断。

## 复验

[测试](../../apps/api/research/tests/test_mouse_notes.py)用临时虚构意见验证逐项对齐、原文分组、非标准文件、输入限制、HTML 转义、私有路径和拒绝覆盖。可选浏览器测试在离线 Edge 中从原表实际导出两份虚构笔记，检查 390 和 1440 像素视口中的 45 组意见、锚点跳转及无外部请求。

```powershell
& apps/api/.venv/Scripts/python.exe -I -B -S -X utf8 -m unittest discover -s apps/api/research/tests -p test_mouse_notes.py
$env:GEO_REVIEW_BROWSER = '1'
& apps/api/.venv/Scripts/python.exe -I -B -X utf8 -m unittest discover -s apps/api/research/tests -p test_mouse_notes.py
```
