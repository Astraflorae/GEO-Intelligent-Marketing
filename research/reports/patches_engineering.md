# 可回滚页面副本与内部故障对照

2026-12-19，`codex/geo-delivery`，起点 `ed5d02c`。MVP-T04/T06 已完成以下合成数据工程核验。未修改网站，未调用模型，未使用真实商家材料。模拟审核与真实人工验收分开保留。

## 观察到的三种处理

| 虚构餐饮页 | 输入证据 | 处理与结果 |
| --- | --- | --- |
| 青铃小馆 jia-family | 页面提到可借用高脚椅，独立服务须知给出周末数量。 | 在唯一的服务句后补入“周末儿童餐椅数量为6把。”，只替换一个可见文本块。逆补丁准确恢复原始 UTF-8 内容。 |
| 云芽面屋 yi-menu | 原文已写明每周三的素食套餐。模拟检索阶段遗漏这一事实。 | 返回 `internal_fix / retrieval_gap`，指向检索层排查，网页改动为 0。未实际修复线上检索服务。 |
| 豆灯粥铺 bing-order | 取餐时间已在原文，模拟记录显示知识库、检索和上下文均保留该事实。 | 返回 `noop / already_supported`，网页改动为 0。 |

三页沿用 [BM25 餐饮样例](../fixtures/bm25/)。[输入](../fixtures/patches/cases.json) 含模拟的原子需求、页面观察、证据快照、来源哈希、出处区间、有效期与编辑锚点。[模拟决定](../fixtures/patches/decisions.json) 事先固定提案标识。两者必须一致，任何内容改动须重新核对。B 组采用手写检索测试文本，D 组由本次规则得到。对 6 个开发题、18 个检索单元复测，A/A 一致 6/6，实际生成 0 答。轨迹哈希为 `2895aa443cf67299a9b7e8e135584424cae31f0247a982d93e53c3c823d289f9`。这些样例验证控制流程，无法据此估算真实误改率、推荐率或页面优化收益。

## 本机复核

在仓库根目录执行。第三条可选，输出目录必须尚不存在。

```powershell
$py = 'apps/api/.venv/Scripts/python.exe'
& $py -I -m unittest discover -s apps/api/research/tests -p test_patches.py -v
& $py -I apps/api/scripts/probe_geo_patches.py
& $py -I apps/api/scripts/probe_geo_patches.py --out research/local/patch-demo-01
```

初次补丁单测 14 项通过，BM25 单测 17 项通过。覆盖跨实体/条件/单位拒绝、否定或边界不明、时效、同源、引用片段断章取义、权限撤回、父版本漂移、锚点重复、保护文本、回滚失败和幂等性。另用内存测试标签验证 T08 接口。复核后补丁单测共 19 项通过。原文可能已有同一数量、相邻句提示维修或失效时，规则会暂缓写入。有限的别名和显式条件仍会漏判或误拒，需按完整来源人工核对。

## 接口与约束

[核心函数](../../apps/api/app/research/patches.py) 处理单个页面和一个已拆分的原子需求。

1. `propose(page, case, synthetic=True)` 校验页面身份、归一化哈希和原始字节哈希，按结构化观察分流。官网已写明但知识抽取、检索或上下文任一层缺失时转内部排查。未观测时补资料，存在实体、时间、条件、单位或主张歧义时拒判。只有经核对的同主体、同站点、不同来源根的一方完整句子可补入缺失事实。补丁绑定父版本、唯一锚点、精确偏移、来源片段、保护项和回退内容。
2. `apply_review(page, case, proposal, review, synthetic=True)` 重新诊断并核对决定绑定的提案。模拟模式只接受 `synthetic_accept` 或 `synthetic_reject`。正常模式另需获准页面、改编权限、已复核案例与证据、决定状态及复核人。字段核验不能代替真实身份确认或许可核实。返回 D 组版本和待裁定的修复记录，原页面不变。
3. `rollback(candidate, inverse_patch)` 要求候选字节哈希与唯一锚点同时匹配，逐字恢复后再校验父哈希。原文或候选发生变更时失败，不进行模糊套用。

[演示入口](../../apps/api/scripts/probe_geo_patches.py) 的 `run_demo()` 返回检索结果、提案、B/D 变体和待评记录。指定输出目录时，`proposals.jsonl` 保留完整差异与回退数据，`variants.jsonl` 与 T03 的 `run_probe` 兼容，`repairs_pending.jsonl` 仅含 D 侧且刻意保留空的人工裁定字段。T08 会拒绝未裁定记录。检索输出见 [T03 工程报告](bm25_engineering.md)。

当前支持有明确条件、单位和值的单原子正整数事实补全。层级观察来自输入，尚未自动从真实系统提取。未覆盖自由文本改写、FAQ 和结构重排、完整 DOM 锚定、真实 B 组改写或独立盲评。正式验收还需获准语料、受控人工审查、真实故障注入、独立金标及复测。
