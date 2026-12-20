# 六道漏答如何恢复原文核对

在 24 道已知开发题上，旧版有 6 题已召回必要资料却仍拒答。修复后，6 题均列出对应原文并给出可核对的具体说明。**这批题已用于开发，所以 18/18 的引用覆盖不能解释为独立准确率。**

## 六项变化

| 题号 | 原文要点 | 复测答复的判断 |
|---|---|---|
| d06 | 外送餐费满四十元免运费 | 恰好 40 元免收配送费 |
| d07 | 同上，未满四十元另收五元 | “恰好 40 元仍需另付配送费”与原文不符 |
| d11 | 双人套餐不含饮料 | 只说明双人套餐，不外推到其他人数 |
| d12 | 包间只接受电话预订 | 明确预订渠道，未断言特定时段有空位 |
| m08 | N3 最多记住两台蓝牙设备 | 三台超过配对记录上限。同时连接数另查 |
| m11 | V2 随附线只能供电，无法传输操作信号 | 不能仅靠该线作为有线鼠标使用 |

两次展示的来源编号集合逐题相同，最终正文有变化的仅上表 6 题。d05 和 m09 两个冲突均展示双方依据，保留分歧。另六道题没有指定必要引文，资料不足时未附随意选择的编号。d04 与 d08 实际进入模型，输入与原始输出逐字一致。所有真实调用均在本机运行。

## 对照与分母

[本次方案](../fixtures/qa_policy/protocol.md)沿用[前次实跑](qa_recheck.md)的 6 家虚构商家、30 条资料、每题独立会话和 CPU 模型 Qwen3-0.6B Q8_0。温度 0，种子 42，上限 256 个生成 token。不使用向量。新旧程序在不同时间运行，不能从累计时间推算外部平台耗时。

| 观测 | c484943 | fd2ab1c |
|---|---:|---:|
| 餐饮题附齐必要依据 | 5/9 | 9/9 |
| 无线鼠标题附齐必要依据 | 7/9 | 9/9 |
| 单条必要来源按题计数 | 16/22 | 22/22 |
| 超出指定集合的引用 | 0 | 0 |
| 直接引文答复 / 冲突 / 资料不足 | 10 / 2 / 12 | 16 / 2 / 6 |
| 应用调用模型次数 | 8 | 2 |
| 提示 / 生成 token | 3,892 / 810 | 867 / 190 |
| 总 token | 4,702 | 1,057 |
| 失败 / 截断 | 0 / 0 | 0 / 0 |
| 应用累计时间（秒） | 28.21 | 6.73 |

只有明确引用编号和参考要求相交才计入覆盖。每条来源在每题最多计一次，冲突题要求双方均出现。2 道冲突题和 16 道直接引文题合计 18 道。资料不足的 6 题不进入附齐率分母。规则路径无模型用量，所有实际调用都有用量记录。本轮没有独立人工评判主张支持度，不能以此说明模型本身变好、平台推荐增加或实际业务增收。

## 能力边界与反例

- [费用](../../apps/api/tests/test_delivery_fee.py)将“满”和“超过”分开，使用十进制比较。只见免运费一侧时不推断低于门槛收费多少。指定渠道不同、价格有歧义、辖区不清时保留判断。
- [套餐及包间](../../apps/api/tests/test_meal_services.py)区分人数、肯定与否定、允许与仅允许。[设备](../../apps/api/tests/test_device_capabilities.py)区分供电、传输操作信号、单线作为有线设备使用，区分配对记忆与同时连接。
- [临时库接口测试](../../apps/api/tests/test_family_visit_flow.py)另查 28 元正反边界、三人套餐、微信预订及被筛选隐藏的门店附加费。不能把隐藏例外暴露给用户，也不能忽略它并给出确定承诺。
- 单句规则仅覆盖明确表达。未覆盖的自然问法、多门店、临时例外与跨页条件仍需验证。没有把工程反例加入研究分母。下一步应在首次见到的商家、资料和措辞上由独立人员评判。

## 离线核验

[配置](../fixtures/qa_policy/observed/plan.json) · [原始记录](../fixtures/qa_policy/observed/policy.jsonl) · [逐题对照](../fixtures/qa_policy/summary.json)

仓库根目录使用 Python 3.14，前三条仅需标准库。页面输出到新路径。第四条要求本地 PostgreSQL 工具与后端依赖。

```powershell
python -I -B -S -X utf8 apps/api/scripts/score_qa_policy.py --verify
python -I -B -S -X utf8 apps/api/research/tests/test_qa_policy.py
python -I -B -S -X utf8 apps/api/scripts/qa_policy_view.py --output policies.html
python -I -B -X utf8 apps/api/scripts/isolated_check.py tests/test_family_visit_flow.py tests/test_qa_footer_replay.py tests/test_delivery_fee.py tests/test_device_capabilities.py tests/test_meal_services.py
```

完整仓库具备历史提交和本机权重时，可通过 `apps/api/scripts/run_qa_policy.py --output fresh-policy` 在新目录独立生成。生成时刻和耗时会变化，复算脚本只核对已封存的这一轮记录。
