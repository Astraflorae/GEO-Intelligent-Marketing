# 无线办公鼠标官方文字许可核查

2026-12-19，按北京时间记录。**本轮没有找到同时满足成品、来源和文字许可条件的商家，无法组成三个同类商家的正式样本。** 这是对下列页面的检索结果，不能推断其他页面也没有开放许可。[现有候选集](../datasets/wireless_mouse_v1/README.md)的状态保持不变。本轮未下载商品全文、建立网页副本、联系厂商或批准任何页面。

## 判定办法

1. 核对产品身份。需要有可直接使用的无线办公鼠标和明确的品牌、型号或产品编号。套装中的独立鼠标保留为线索。键盘触控板、开发板、鼠标模拟程序和待装配零件不能充当成品。
2. 确认文字由谁发布，区分品牌方、转售商、项目作者和平台。相同型号在不同网站出现不能重复计为不同商家。只向具体材料追溯许可，不把某个库、图片、原理图或教程的许可扩大到商品网页。
3. 找到原页面对应的许可条款，再按[项目数据口径](../datasets/wireless_mouse_v1/README.md)分别记录研究、全文本地留存、制作改编副本与再分发的范围。看不到明确条款时保留疑问。表中判断只用于筛选证据，不能替代权利人或团队审核。

## 五家优先检索对象

| 厂商与可复查页面 | 产品和文字范围 | 本轮处置 |
| --- | --- | --- |
| Adafruit [商品 1738](https://www.adafruit.com/product/1738)、[关联教程页](https://learn.adafruit.com/products/1738/guides)、[服务条款](https://www.adafruit.com/terms_of_service) | 键鼠套装含独立无线光学鼠标，使用 2.4 GHz 接收器。商品编号指向套装，未确认鼠标的独立品牌型号。商品页和所查条款未见准许改写该段商品文字的开放许可。 | 保留套装线索。教程列出这个商品不能证明商店整页可以重用。 |
| Seeed Studio [迷你无线键盘](https://www.seeedstudio.com/Mini-Wireless-Keyboard-and-Touchpad-Mouse-p-1506.html)、[Bluetooth Bee 文档](https://wiki.seeedstudio.com/Bluetooth_Bee/) | 前者的指向设备是内置触控板。后者是蓝牙模块文档，提到实现无线键鼠的用途。页面明确对文档采用 [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/)，另列代码及库许可。 | 找到了文字许可，所涵盖的文档没有提供成品鼠标资料。不能将文档许可套用到商店。 |
| SparkFun [CHERRY DW 9100 SLIM](https://www.sparkfun.com/cherry-dw-9100-slim-keyboard-mouse-set.html)、[CHERRY 品牌方页面](https://www.cherry.de/en-us/product/dw-9100-slim) | 套装中的成品鼠标支持蓝牙及 2.4 GHz。两页指向同款产品，部分描述相近。所查商品页均未见文字开放许可。[CHERRY 商店版权声明](https://shop.cherry.de/imprint)对其页面的个人使用、文字复制及再发布设有限制。 | 不能将转售商与品牌方重复计数。商店条款的适用域名需另核，未用它代替另一域名的许可结论。 |
| Pimoroni [无线键盘与触控板](https://shop.pimoroni.com/products/ultra-slim-2-4ghz-keyboard-with-touchpad)、[Raspberry Pi Mouse 2](https://shop.pimoroni.com/products/raspberry-pi-mouse-2) | 无线产品配触控板，独立鼠标页写明 USB 连接，未确认无线工作方式。[Raspberry Pi 官方鼠标页](https://www.raspberrypi.com/products/raspberry-pi-mouse/)还明确提到连接线。 | 排除。即使[官方文档仓库](https://github.com/raspberrypi/documentation/)声明文档许可，也不能据此重用零售商的文字。 |
| LILYGO [T-Display Bar 产品页](https://lilygo.cc/products/t-display-bar)、[官方文档](https://wiki.lilygo.cc/products/t-display-series/t-display-bar/) | 硬件是嵌入式显示模块。文档中的 ESP32-BLE-Mouse 是关联开发资源，不能证明销售独立办公鼠标。 | 排除。所查页面未确认成品无线鼠标的文字许可。 |

## 成品与项目的交叉核查

| 来源 | 可复查的否定证据或未决事项 |
| --- | --- |
| Microsoft Learn [Surface Mouse 第 2 版](https://learn.microsoft.com/en-us/surface/tech-specs/surface-mouse-2ndedition) | 厂商规格页提供蓝牙连接信息，产品身份符合。[Microsoft Learn 使用条款](https://learn.microsoft.com/en-us/legal/termsofuse)中关于文档的条款允许单独许可优先，默认条件限制修改和传播。课堂分发条款未提供改编依据。页面编辑入口指向[对应 Markdown 文件](https://github.com/microsoftdocs/devices-docs/blob/public/surface/tech-specs/surface-mouse-2ndedition.md)，本轮未能核实该文件和[仓库许可](https://github.com/microsoftdocs/devices-docs/blob/public/LICENSE)。不能借用其他 MicrosoftDocs 仓库的许可。 |
| Ploopy [整机版 Mouse](https://ploopy.co/shop/mouse/) | 有整机销售，厂商明确说明使用时需要 USB-A 至 USB-C 线。未见对应无线模式，整机开源描述也不足以确定商品文案的使用条件。 |
| [geoffgun15/openmice](https://github.com/geoffgun15/openmice) | 作者说明项目处于原型阶段，未装配实板或完成实物测试。项目代码标为 MIT，不能据此认定存在可售成品或获得第三方传感器文档许可。 |
| [limmjacc/custom-wireless-mouse](https://github.com/limmjacc/custom-wireless-mouse) | BLE 鼠标硬件和固件设计。项目中出现的 CC BY-SA 4.0 及 CERN-OHL-P v2 明确指向部分库元件或封装，未确认同一授权覆盖商品介绍，亦未核实成品销售。 |
| 立创开源硬件平台[微型蓝牙鼠标](https://oshwhub.com/trbbadboy/tiny-mouse_copy)、[脚用蓝牙鼠标](https://oshwhub.com/realtix/jiao-yong-shu-biao) | 前者有装配说明和 MIT 标签，平台另列学习研究及商业用途限制。后者标注硬件协议并另列转载和商业用途限制。二者没有提供同一类商家在售办公成品及可改编产品文案的完整证据。 |

## 对照已有国内品牌

这里只抽查代表页，不把结果扩展为全部候选页的逐页核验。

- [雷柏 M50 PLUS Silent](https://www.rapoo.cn/product/737)有无线成品信息和雷柏版权声明，未找到明确的开放文字许可。原候选表中的[一个长编号入口](https://www.rapoo.cn/product/tztw7ajims37fike6mtb5a6e)本次未能读取，未将两个网址视为同一页面或互相替换。
- [绿联 M520](https://www.lulian.cn/product/2136.html)为无线办公成品，所查国内商品页未确认文案开放改编条款。海外站点的使用条款不能直接替代该页依据。
- [罗技 M650](https://www.logitech.com/zh-cn/shop/p/m650-signature-wireless-mouse.910-006391)为成品。[罗技中文网站使用条款](https://www.logitech.com/zh-cn/tos/terms)对未另行准许的内容复制、下载和分发要求事先取得书面同意。用户向平台授予的内容许可不能作为本项目的使用依据。

## 署名与复查

对本轮确有文字许可的 Seeed Studio Wiki 示例，可按[CC BY-SA 3.0 第 3、4 条](https://creativecommons.org/licenses/by-sa/3.0/legalcode)核对原作者或指定署名方、材料标题、原始链接、版权与许可声明、修改说明及改编发布条件。若以后采用该类材料，署名应保留作者指定信息，注明版本和改动，附适用许可链接，并按同样方式共享要求处理改编。该示例仍然是模块文档，不计入鼠标样本。

复查时先打开上表的品牌方或项目页，再查正文、页尾条款及其直接关联的文件许可。可按域名搭配 `wireless mouse`、`Bluetooth mouse`、`Creative Commons`、`product description` 或「无线鼠标」「开源协议」「版权」重新检索。优先复核微软规格文档是否出现覆盖该版文字的独立许可。若有新证据，先交由团队逐页核实作者、版本和使用范围，再考虑保存与改写。无线产品的技术事实、网页可访问性和文案许可需要分别判断。
