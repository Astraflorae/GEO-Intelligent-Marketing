# T05 网页改写候选的离线准备与复核

2026-12-19。在虚构餐饮页上验证 A 原文、B 普通改写、D 选择性修改的材料隔离、预算约束和响应导入。工具只读写本地文件，不使用密钥、不请求模型、不发布网页。正式无线鼠标实验未运行。

## 从导出到待审

在仓库根目录执行。各步骤要求全新的私有输出目录，允许位置为 `research/local` 或 `.local/goal` 下的子目录。

```powershell
$py = 'apps/api/.venv/Scripts/python.exe'
$tool = 'apps/api/scripts/prepare_geo_candidates.py'
$root = 'research/local/edit-' + [Guid]::NewGuid().ToString('N')
& $py -I -m unittest discover -s apps/api/research/tests -p test_candidates.py -v
& $py -I $tool --out-dir "$root/export"
& $py -I $tool --replay --out-dir "$root/replay"
$batch = (Get-Content -Raw "$root/export/summary.json" | ConvertFrom-Json).batch_id
& $py -I $tool --responses "$root/replay/responses.jsonl" --batch-id $batch --out-dir "$root/import"
```

实测 12 项单元测试通过。样例复用 [T04 的 3 份虚构页面观察](../fixtures/patches/cases.json)，为另外两个页面补列普通改写也可操作的句子。共预留 6 个提案名额。两组各有 3 个名额，每页每组最多 1 次，均采用同一测试标识、输入 1024 Token、输出 128 Token、最多改动 48 个规范化字符和 0 元上限。

| 样例 | B 普通改写 | D 选择性修改 |
| --- | --- | --- |
| 青铃小馆 | 改写高脚椅服务句，待审 | 依据一方须知补充餐椅数量，待审 |
| 云芽面屋 | 保留模拟拒绝记录 | 识别检索遗漏，跳过网页编辑 |
| 豆灯粥铺 | 改写无糖选择句，待审 | 页面已充分说明，跳过网页编辑 |

共生成 4 份本地请求文件记录。预写响应回放得到 3 条待审、1 条拒绝、2 条跳过。未应用任何改动。两组请求数不同，预算名额无法转移。模拟回放仅检查接口与错误处理，未比较模型能力。

## 数据流和权限

1. [准备函数](../../apps/api/app/research/candidates.py) 检查来源、实体、日期、证据片段、条件、单位、页面父哈希、唯一编辑锚点和保护文本。A 在 `originals.jsonl` 中保留原文和两类哈希。评测员持有 `ledger.jsonl`，其中有来源位置、分组、D 的处置和反向补丁。不能向改写端提供该账本。
2. B 的 `requests_B.jsonl` 只包含普通改写指令、原文、指定片段、保护项、事实投影、预算和请求编号。先构造 B，再调用 [T04/T06](patches_engineering.md) 决定 D 的处理。同一页面 B、D 的材料与编辑上限相同。只有可安全补充的缺口才生成 `requests_D.jsonl` 中的请求，要求原句及证据句逐字保留。没有证据或证据不合格时两组都不发请求。测试中改变诊断层和隐藏标签，B 的请求及其编号保持不变。
3. [命令行工具](../../apps/api/scripts/prepare_geo_candidates.py) 接收一个完整批次的离线响应，每份请求必须恰有一条记录。响应按请求编号和模型绑定。每次导入重新计算批次标识，禁止用变更后的输入套用旧结果。全过程保留原始响应，审批前核对次数、用量和费用。未知或超额费用阻止复核。离线工具无法保证外部执行者在调用前遵守预算，授权操作人必须在每次执行前核算上限，并保留真实用量凭证。
4. `candidates.jsonl` 为审核材料。检查单块修改距离、保护原文、数字新增、来源编号及逆补丁恢复。D 必须与规则提案的目标片段完全一致。B 可改写表达，事实支持及是否引入额外主张仍需人工判断。待审状态不等于审核通过。
5. 可在导入命令增加 `--reviews 文件路径`，单独核对并记录决定。每个待审候选对应一个 `candidate_id`，记录 `synthetic`、`status`、`reason` 及实际审核人的 `reviewer_id`。通过须显式确认 `supported=true` 和 `protected_intact=true`。测试决定仅允许 `synthetic_accept` 或 `synthetic_reject`，正式记录仅允许 `approved` 或 `rejected`。此步骤不应用补丁。后续如获准处理 D 副本，需通过 T06 对当前页面、诊断与提案标识重新验证。

## 离线输入契约

默认只使用合成示例。正式材料须通过 `--inputs` 指定私有 JSON，在导出和导入时使用相同文件。以下约定供项目组准备材料，不代表已经取得许可。

- `mode` 为 `controlled`，`documents` 含 6–10 份许可覆盖的完整目标页，`cases` 逐页对应已审核的 T04 证据和观察。每个案例均须事先登记 `anchor.block_id`、`anchor.text` 和 `protected_claims`。不提供留出题、答案或金标。
- `budget` 记录 `model_id`、`max_input_tokens`、`max_output_tokens`、`max_changed_chars`、`max_cost_micros_cny`。费用上限以百万分之一元为单位。每组每页预留 1 次，合计 12–20 次，属于回答实验以外的独立预算。
- `approval` 必须含 `scope_hash`、`reviewer_id`、`approval_reference`、`valid_from`、`valid_until`、`total_micros_cny`，并确认 `research_rights`、`adaptation_rights`、`offline_model_approved`、`budget_approved`。材料范围标识由 `candidates.scope_hash(documents, cases, candidates.Budget(**budget))` 计算。布尔字段和哈希只用于一致性检查，授权凭证、审核身份与模型使用范围必须另行核实。
- 每条响应包含 `request_id`、`model_id`、`synthetic`、`calls`、`status`、`usage`。用量字段为 `input_tokens`、`output_tokens`、`cost_cny`（元）及 `latency_ms`。`succeeded` 另需 `replacement` 和 `fact_ids`。纯原文改写可提交空列表，采用新增事实须提供对应标识。拒绝、失败、取消或不完整时分别使用 `refused`、`failed`、`cancelled`、`incomplete` 并填写 `reason`。

尚未验证真实模型调用、正式人工审核和独立盲评。不得在任何输入中保存 API 密钥、鉴权请求头或可识别个人的无关信息。
