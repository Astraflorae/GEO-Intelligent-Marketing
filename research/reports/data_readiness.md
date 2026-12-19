# 无线办公鼠标首轮数据准备审计

2026 年 12 月 19 日在 `codex/geo-delivery` 本机工作区以 Python 3.14.3 隔离模式复核。**MVP-T01 的准备清单与离线复算通过，MVP-T02 仍受资料和独立审核条件限制。** 本次读取[现有候选记录](../datasets/wireless_mouse_v1/README.md)和[首轮配置](../configs/wireless_mouse_v1.json)，没有重新访问网站、接触业务数据库、调用模型或支出经费。

## 本轮证据

| 核查项 | 结果 |
|---|---|
| 候选表 | 4 家考察品牌、11 个产品、11 个产品页、11 条来源记录、45 条事实、6 道开发题、6 条竞争覆盖记录 |
| 正式样本 | 核心品牌、可用目标页、可用背景页、获准事实、已审开发题、独立封存题均为 0 |
| 准备状态 | `preparing`、`question_bank=null`、`holdout_sealed=false`。配置固定 BM25，原文 A、普通改写 B、简化 DE-GEO D 各 1 次，30 道题计划 90 个回答单元，实际生成 0。模型为空，预算 0，付费批准、生成、联网、外部监测均关闭 |
| 工具测试 | 数据校验 25 项，清单 11 项，合计 36 项通过。隔离封存入口的测试仅用临时合成夹具，不计入上述样本 |
| 候选检查 | 连续两次生成清单，各项哈希一致。普通校验退出码 0，结构错误 0，清单错误 0，`research_ready=false` |
| 反例检查 | `--require-ready` 退出码 1，原因是 116 条研究阻塞。将另一份临时清单的基线改成全零后普通校验退出码 1，返回 `manifest_invalid` |

[12 月 15 日报告](execution_report.md)记录了当时未执行的准备步骤。本轮实际执行补齐了这些记录。旧工具初次复核显示 87 条阻塞。此次新增记录本地留存许可 11 条、产品身份 11 条、开发题审核 6 条、开发题计数差 1 条，候选输入保持不变。

## 仍需补齐的条件

116 条指规则命中次数，同一页面可同时缺少全文、可读状态和两类许可。

| 缺口 | 命中次数 | 下一项可核查证据 |
|---|---:|---|
| 未选择 3 家核心商家、语料数量不满足要求 | 2 | 确认同一市场的 3 家商家，提供去重后 6–10 个目标页和 30–50 个背景页。当前配置计划 9 页与 36 页 |
| 产品身份待核实 | 11 | 审核型号、区域和版本。重点区分 M520 编码、MU102 配置及 M650 变体 |
| 页面只有摘录、缺少可读正文 | 22 | 在许可范围内保存完整正文，核对哈希、版本与来源。摘录哈希只证明摘录内容 |
| 研究使用、本地全文留存待核实 | 22 | 按用途保存许可依据及审核记录。目标页改编、公开再分发另核，保留既有访问限制 |
| 事实未审核 | 45 | 核对原值、单位、条件、原文区间与人工审核记录 |
| 开发题未审核、数量未达预登记值 | 7 | 目前 6 道拟题，按配置准备并审核 18 道，隔离开发和留出题族 |
| 竞争关系未复核 | 6 | 每题核实另外两家核心商家各有满足需求的产品，另有困难干扰项。保留证据及裁决 |
| 独立留出题未封存 | 1 | 由独立评测员在受限环境完成 30 题，每家 10 题，验证竞争覆盖并封存。程序核对字段与内容变化，真实审核人身份及独立性由团队确认 |

## 数据与代码身份

| 项目 | 本轮值 |
|---|---|
| Git HEAD | `ed5d02c8160f1c55a1a24843d13a7346ade6415c` |
| 逻辑数据集 SHA-256 | `4f6b16231756ae133c4a4ee632ba3d2c08c11c36106451598c588174b8f83373` |
| 逐表记录 SHA-256 | `4a851f2f1fd09a3baa4b5bd65c30ed19ad1334223f3bbd6858f86482d650f78b` |
| 配置 SHA-256 | `0dab0a3ab044d947f6f0c065f2a287ae25c73c19820239fd8999c44e06817b06` |
| 当时工作区 SHA-256 | `0789729acec29f71a19fad64388a16c8b3724021ce43fc90f34f4d9ca333bbff` |

逻辑哈希对记录排序，并忽略观测时间等字段。逐表记录哈希保留原始行序及观测时间，将解析后的 JSON 按键排序再计算。两者可用于区分内容变化和记录变化。清单与完整本机报告留在被 Git 忽略的 `.local/goal/data/audit-20261219-165316-684/`。

工作区哈希覆盖当时 333 个路径，含 1 个原有的跟踪文件缺失标记。它包含未提交的开发工作，排除忽略目录、环境变量文件、清单、研究报告和研发规划。第一次连续核对期间，另一项开发修改了 BM25 测试，工具检出了两份快照的差异。待输入稳定后重跑，通过以上核对。后续代码或换行变化会产生新工作区哈希，应保留对应快照。

## 在仓库根目录复算

这组 PowerShell 命令采用本机虚拟环境。三项脚本只用标准库和本地 Git。每轮创建全新的输出目录，保留以往清单。

```powershell
$python = 'apps/api/.venv/Scripts/python.exe'
& $python -I -m unittest discover -s research/tests -p test_dataset.py
& $python -I -m unittest discover -s apps/api/research/tests -p test_manifest.py
$work = ".local/goal/data/audit-$(Get-Date -Format 'yyyyMMdd-HHmmss-fff')"
New-Item -ItemType Directory -Path $work | Out-Null
$inputs = @('--dataset', 'research/datasets/wireless_mouse_v1', '--config', 'research/configs/wireless_mouse_v1.json', '--repo', '.')
foreach ($name in 'first','second') {
    & $python -I apps/api/scripts/prepare_geo_dataset.py @inputs --manifest "$work/$name.json"
    if ($LASTEXITCODE -ne 0) { throw "准备失败" }
}
$first = Get-Content -Raw -LiteralPath "$work/first.json" | ConvertFrom-Json
$second = Get-Content -Raw -LiteralPath "$work/second.json" | ConvertFrom-Json
if ($first.dataset_hash -ne $second.dataset_hash -or $first.records_hash -ne $second.records_hash -or $first.config_hash -ne $second.config_hash -or $first.worktree.hash -ne $second.worktree.hash) {
    throw "两次准备期间输入发生变化"
}
& $python -I apps/api/scripts/validate_geo_dataset.py @inputs --manifest "$work/first.json" --report "$work/validation.json"
if ($LASTEXITCODE -ne 0) { throw "结构或清单校验失败" }
& $python -I apps/api/scripts/validate_geo_dataset.py @inputs --manifest "$work/second.json" --require-ready --report "$work/strict.json"
$LASTEXITCODE
(Get-Content -Raw -LiteralPath "$work/strict.json" | ConvertFrom-Json).blocker_counts
```

当前候选集最后一条严格校验预期返回 1。先核对 `errors` 和 `manifest_errors` 均为空，再查看 `blocker_counts`。若代码变动导致 `worktree_changed`，请核实差异并在输入稳定时新建清单。只有资料、证据与独立封存满足要求，才可进入后续研究准备。生成、付费和外部操作仍须另核授权。
