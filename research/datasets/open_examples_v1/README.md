# 公开资料复测案例

2026-12-22 新增[位置、文字与角标编号对照](../../reports/case_order.md)。[输入和运行约定](order_protocol.md)、[正文核查口径](order_reading.md)及 order 目录内的输入衍生数据、回答和 AI 开发判断沿用下方署名、版本、修改说明和许可。回答可能有误。没有真实人工审核。

这里保存 5 组开发用中文摘要、问题、改写判断与局限。2026-12-19 核对版本链接。各条目的署名及固定版本见 [cases.json](cases.json)。本目录的中文案例文本按 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 提供，保留原作者署名。原有英文文字经过节选、翻译、归纳、拆分和改写。没有使用图片、商家官网原文或第三方附件。

| 案例 | 资料作者与版本 | 提取范围 |
| --- | --- | --- |
| 大清花饺子、天天渔港 | [Wikivoyage 贡献者，Dalian/Zhongshan，5457003](https://en.wikivoyage.org/w/index.php?title=Dalian/Zhongshan&oldid=5457003) | Eat 栏目的两家餐饮条目 |
| 微软 | [Wikipedia 贡献者，Arc Mouse，1336537962](https://en.wikipedia.org/w/index.php?title=Arc_Mouse&oldid=1336537962) | Arc Touch Bluetooth Mouse 小节 |
| 苹果 | [Wikipedia 贡献者，Magic Mouse，1371314094](https://en.wikipedia.org/w/index.php?title=Magic_Mouse&oldid=1371314094) | 第一代产品连接与供电 |
| 罗技 | [Wikipedia 贡献者，List of Logitech products，1384625181](https://en.wikipedia.org/w/index.php?title=List_of_Logitech_products&oldid=1384625181) | M185 产品表行 |

文字使用与改编说明见 [Wikivoyage 许可说明](https://en.wikivoyage.org/wiki/Wikivoyage:Copyleft)和 [Wikimedia 内容复用说明](https://foundation.wikimedia.org/wiki/Legal:Wikimedia_Developer_App_Guidelines/en#Reuse_of_content)。再分发案例文本时请保留署名、版本、许可与修改说明。此说明只适用于本目录案例文本。

## 验证边界

“原版”是从第三方条目整理的中文短文。“候选版”只改变同一案例的表述。两家餐饮门店和三个鼠标品牌分组查询，按固定 BM25 配置每次只替换目标短文。排名依据查询词匹配，未命中返回空值。排名与事实是否得到支持分开判断。本文中的地址、营业时间和历史型号须核查适用性，不能直接作为消费建议。

第三方资料没有提供商家官网改写权限，也没有证明商家参与、真实平台推荐、人工审批或商业收益。五组案例不计入无线鼠标正式三组对照。若团队后续取得对应资料，可另建经审核的商家档案，保留来源、许可范围、有效期、版本和独立标注。

[问答方案](protocol.md)在生成之前固定。[完整本机问答](case_answers.json)含 24 次调用记录和 20 种不同输入，沿用本目录的改编与署名说明。原始输出包含错误和未获证据支持的结论，请结合[逐例核对与复算](../../reports/public_case_qa.md)使用。
