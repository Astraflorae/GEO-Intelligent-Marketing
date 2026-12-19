# 无线鼠标候选事实复核

2026 年 12 月 19 日 · 中国大陆版 · 研发复核 · 仅用于安排核查工作

[45 条候选事实](../datasets/wireless_mouse_v1/facts.jsonl)中，11 条能在对应产品页直接对上，15 条有厂商中文资料索引旁证，2 条只对上数值，1 条出现设备数量分歧，16 条缺少同版证据。**正式批准仍为 0 条。** 9 条重量中只有绿联 MU101 明确计入电池。其余 8 条不能据此判断是否含电池。

以上按事实原有限定条件逐条计数，每条只归一类。判断对象是候选描述与公开信息是否相符。产品页支持某参数，不保证这一参数适用于同一型号的所有配置。公开可读、使用许可、事实审核和留出封存分别处理。

## 证据怎么读

- 表内数字为本轮 [facts.jsonl](../datasets/wireless_mouse_v1/facts.jsonl) 从 1 开始的行号，文末脚本验证输入版本、覆盖范围并列出 `fact_id`。型号链接指向[样本登记的原网址](../datasets/wireless_mouse_v1/documents.jsonl)。
- 绿联 3 个中文产品页可读取参数文本。雷柏 7 个登记链接本轮未返回可读参数，部分旧链接会转到英文空页。下表的雷柏旁证来自公开搜索索引中可见的雷柏官方中文产品页和发布稿，可能滞后，仅用于定位。未确定新旧 URL 对应同一份正文，未据此替换旧哈希。重复展示的同一厂商资料不能当作独立来源投票。
- [商家记录](../datasets/wireless_mouse_v1/merchants.jsonl)和[标注指南](../datasets/wireless_mouse_v1/annotations/ANNOTATION_GUIDE.md)已注明罗技自动访问限制。本轮未自动访问该站。未下载说明书文件、图片或网页快照，未复制整段原文，也未提交任何审批。

| 登记型号 | 行号与判断 | 支持范围和缺口 |
|---|---|---|
| [绿联 M520 充电款](https://www.lulian.cn/product/2136.html) | 8、36、37、39 原页支持，38 有分歧 | 产品页列 75 g、五档 DPI、Type-C 接收器和设备切换。称重口径未知，设备数量和编码见下文。 |
| [绿联 MU102 充电款](https://www.lulian.cn/product/2007.html) | 9、40–42 原页支持 | 80 g 对应净重，另列含包装重量。支持锂电、可充电和四档 DPI。没有明说称重时的电池、接收器、线缆条件。 |
| [绿联 MU101](https://www.lulian.cn/product/2006.html) | 10、43、44 原页支持 | 编码 25440 的产品参数明确约 105 g 含电池，一节 AA 供电，四档 DPI。没有相同证据说明接收器和线缆计入方式。 |
| [雷柏 MT550 2025 版](https://www.rapoo.cn/product/tztw7ajims37fike6mtb5a6e) | 1、12–14 信息不足 | 尚未在相同地区、年份、配置的另一份可读官方资料中复核 79 g 的口径、七档 DPI、5 台及切换。频段另有疑点。 |
| [雷柏 MT560](https://www.rapoo.cn/product/wxj3od6rwbkgnahu41e7c9f7) | 2、15–18 索引旁证 | [官方规格](https://www.rapoo.cn/product/817)支持 83 g 排除接收器与线缆、蓝牙及版本 5.0、2.4 GHz 和锂电。[发布稿](https://www.rapoo.cn/news/160)可交叉定位。卖点使用约数，参数栏直列数值，勿解释成零误差。 |
| [雷柏 MT760 mini](https://www.rapoo.cn/product/ospkcfczrw1sfw9p1v4t9zd5) | 3 部分支持，19–21 索引旁证 | [两版发布稿](https://www.rapoo.cn/news/140)支持约 88 g、蓝牙及版本 5.0、2.4 GHz。发布稿的重量未给出排除附件的同等限定。无线充模块另购，不能承诺随附。 |
| [雷柏 MT760 标准款](https://www.rapoo.cn/product/azfbmas1oe43jpx31dpsnkw4) | 4 部分支持，22 索引旁证 | [两版发布稿](https://www.rapoo.cn/news/140)支持约 101 g 及七档 DPI。排除附件的限定仍要回到对应规格表。勿与 mini、NL、PRO 混用。 |
| [雷柏 MT750 2025 版](https://www.rapoo.cn/product/k8frck2c5cf1ogwa5kkogxro) | 5、23–25 信息不足 | [配件兼容表](https://www.rapoo.cn/product/861)索引能定位年份。约 124 g 与附件条件、50 至 4000 DPI 边界、驱动和步进要求仍需同版资料。支持驱动微调和必须安装驱动是两个命题。 |
| [雷柏 MT760NL](https://www.rapoo.cn/product/vtoqj6gezdrju2zoqoopt7y5) | 6、26–30 索引旁证 | [官方规格](https://www.rapoo.cn/product/830)支持 105 g 排除接收器与线缆、蓝牙及版本 5.0、至多 7 台、切换及七档 DPI。[发布稿](https://www.rapoo.cn/news/162)也能定位切换和预设分档。不要把上限理解成可同时控制 7 台。 |
| [雷柏 MT760PRO](https://www.rapoo.cn/product/pzl18pmtshtzrzumegp29nxb) | 7、31–35 信息不足 | 缺少能确认中国版配置的参数表。蓝牙及版本、无线制式、切换设备数和切换支持、电池类别均保留待核，不能借用 NL 版。 |
| [罗技 M650 系列](https://www.logitech.com/zh-cn/shop/p/m650-signature-wireless-mouse.910-006391) | 11、45 信息不足 | 只保留原记录的系列页范围。蓝牙和 Logi Bolt 接收器未完成分版复核，不能把 URL 尾号推给全部手型。 |

## 优先复核的分歧

**第一优先，核对设备数量和版型。**

1. [M520 产品页](https://www.lulian.cn/product/2136.html)的产品编码为 26008，暗夜黑参数栏标注 PID 95225。[电子说明书入口](https://www.lulian.cn/download/472.html)给出 M520-26008 和 V1.0，未说明两个编号等价。产品页把连接和切换都写成 3 台，搜索索引中的[官方说明书目录](https://www.lulian.cn/download/tag/lanyashubiao)对同一型号的摘要提到同时连接 2 台。目录直接打开时未稳定显示该条，未读取说明书正文。第 38 行先记录分歧，无法据此断定切换上限是 2。需查同版说明书的配对槽位、并行连接和切换规则，另行判断同时控制能力。
2. [MU102 产品页](https://www.lulian.cn/product/2007.html)可见编码为 15722，参数正文未检出 90538。该厂商站内目录的公开索引曾将 15722 与 90538 并列指向同页，定位路径为同域 `/search/tag/-15-3`，分页内容会变动。本轮没有找到按两个编码区分的配置表。保留充电款的网页级事实，待有对应包装标签、版本说明或厂商确认再拆分。不能假定差别只是颜色。
3. [MT550 2025 版登记页](https://www.rapoo.cn/product/tztw7ajims37fike6mtb5a6e)的既有备注记录了 24G 与 2.4G 两种写法，原 45 条里没有这条频段事实。[中文接收器兼容表](https://www.rapoo.cn/product/861)可定位 2025 版。[国际站同名产品](https://www.rapoo.com/en/product/MT550)写 AA 供电、最多 4 台且同样列 79 g。相同重量不足以认定同一版本。保持频段未知，核实中国 2025 版参数表和连接步骤，不能自动补小数点。
4. [MT760PRO 中国候选页](https://www.rapoo.cn/product/pzl18pmtshtzrzumegp29nxb)原摘录为 5 台。[厂商国际页](https://www.rapoo.com/en/product/MT760PRO)概览的连接上限为 7 台，另处切换描述为 6 台，且涉及星闪。不同地区、连接数量和切换数量不能相互替代。要核实每种无线模式对应的配对数、有线是否计数及适用固件。不能把星闪频段相同理解为可通用普通接收器。
5. [M650 原登记页](https://www.logitech.com/zh-cn/shop/p/m650-signature-wireless-mouse.910-006391)涉及不同大小与左右手配置。按现有[条款记录](../datasets/wireless_mouse_v1/merchants.jsonl)继续暂停自动访问，待取得相应权限后再逐一绑定地区、货号、大小、惯用手及接收器兼容和随附状态，不跨款复用重量。

**第二优先，先按称重条件和证据范围排查[六道开发题](../datasets/wireless_mouse_v1/queries_dev.jsonl)。**

| 题号 | 复核动作 |
|---|---|
| `dev-weight-light` | 目标 MT550 需同版核验。MT560 的旁证只能作线索。MU102 的净重低于阈值也不能证明排除附件。 |
| `dev-weight-included` | MU101 有明确电池条件。MT760NL 同为 105 g，未给出同等条件，适合交给人工检查是否能作干扰项。 |
| `dev-bluetooth` | 目标为 MT760PRO，当前缺同版确认。MT560 有中文旁证，若替换需另行修订映射及竞争集。 |
| `dev-receiver-alternative` | 题文包含蓝牙或接收器，约束与期望证据只覆盖蓝牙。先确定任一路径即可还是须列全选项。若需列全，应独立核验第 45 行并补接收器判定，避免只答蓝牙也得到完整分数。 |
| `dev-approximate-weight` | 标准版 MT760 能旁证约值，仍缺排除附件的同版复核。MT760NL 标称数值在区间内也不能自动满足约值条件。 |
| `dev-weight-unknown-battery` | 稳妥答法为仅凭 80 g 无法确定电池是否计入。第 40 行已有电池类型，题目约束中的 `battery_type` 与 `weight_g` 下的 `condition.battery_included` 分属不同问题，需明确判定字段。 |

**进入正式实验前**需核验资料权利范围、审核人和来源身份，重新在获准正文上绑定哈希和证据区间，另行复核[竞争覆盖](../datasets/wireless_mouse_v1/competition.jsonl)。本轮未改原始样本，未替代独立评审，未建立或接触留出题。

## 离线核查

在仓库根目录用 PowerShell 执行。脚本验证的是现有短摘录内部一致性、事实行号与计数，无法验证未保存的整页内容，也无法自动重现动态站点。

```powershell
@'
from collections import Counter
from pathlib import Path
import hashlib, json, unicodedata

base = Path("research/datasets/wireless_mouse_v1")
def rows(name):
    return [json.loads(x) for x in (base / (name + ".jsonl")).read_text(encoding="utf-8-sig").splitlines()]

facts, documents, products = map(rows, ["facts", "documents", "products"])
identity = json.dumps([facts, documents, products], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
stamp = hashlib.sha256(identity.encode()).hexdigest()
assert stamp == "9b805f77774a8874cb8ea155ce30cd4362d2174d52e0f7ca0e8abfac363acdba"
docs = {d["document_id"]: d for d in documents}
models = {m["product_id"]: m for m in products}
assert len(docs) == len(documents) == len(models) == len(products) == 11
assert len(facts) == len({f["fact_id"] for f in facts}) == 45
for f in facts:
    d, m, s = docs[f["document_id"]], models[f["product_id"]], f["evidence_span"]
    assert all(f[k] == d[k] == m[k] for k in ("product_id", "merchant_id", "region"))
    assert f["model"] == m["model"] and f["sku"] == m["sku"]
    assert f["source_url"] == d["source_url"] and f["source_root_id"] == d["source_root_id"]
    assert d["excerpt"][s["start"]:s["end"]] == s["quote"] and s["scope"] == "short_excerpt"
    norm = " ".join(unicodedata.normalize("NFKC", d["excerpt"]).split())
    assert f["source_hash"] == d["normalized_text_hash"] == hashlib.sha256(norm.encode()).hexdigest()
    assert f["verification_status"] == "pending_manual_review" and f["usage_status"] == "pending"
print(Counter(f["merchant_id"] for f in facts))
print(Counter(f["condition"]["battery_included"] for f in facts if f["attribute"] == "weight_g"))
groups = {
    "direct": [8,9,10,36,37,39,40,41,42,43,44],
    "index": [2,6,15,16,17,18,19,20,21,22,26,27,28,29,30],
    "partial": [3,4], "disputed": [38],
    "insufficient": [1,5,7,11,12,13,14,23,24,25,31,32,33,34,35,45],
}
assert sorted(i for ids in groups.values() for i in ids) == list(range(1, 46))
for group, ids in groups.items():
    print(group, len(ids), [facts[i-1]["fact_id"] for i in ids])
'@ | apps/api/.venv/Scripts/python.exe -I -X utf8 -
```
