# 无线鼠标 MVP 首轮执行报告

2026-12-15更新，供项目组验收。MVP-T01为TESTING，MVP-T02为BLOCKED。本次用户已明确授权本地清单生成、真实候选数据离线校验和最终哈希计算；执行层自动审批仍拒绝命令，因此不能报告这些步骤已完成。

## 1. 代码基线及本轮安全审查

|项目|结果|
|---|---|
|原目录|`E:/大创plus/GEO-Intelligent-Marketing-main`，保留|
|开发目录|`E:/大创plus/GEO-Intelligent-Marketing-Dev`，独立V8 clone|
|基线分支|`origin/feature/v8.0`|
|Git基线SHA|`6e1143e306a1f7b5710e228c05137adbbb0e1afe`|
|开发分支|`feature/mvp-wireless-mouse`|
|工作状态|研究代码及数据未提交，未推送|
|旧文件保留|此前限定源码与文档范围检查198文件，0个旧目录独有、194个字节不同；未覆盖旧目录|
|原数据库|未访问、复制或迁移|

分支提交关系、迁移链静态检查与可比性分叉补丁身份见 [baseline_audit.md](baseline_audit.md)。Git SHA标识已知提交，不能单独标识当前未提交研究代码，后者必须用真实工作树快照补充。

本次完整阅读 `prepare_geo_dataset.py`、`validate_geo_dataset.py`、`manifest.py`、`dataset.py`及两个隔离测试文件，核查了直接导入链与快照输入路径列表。

|审查项|实际行为与结论|
|---|---|
|网络请求|生产入口无HTTP客户端、socket调用或下载逻辑；urllib.parse仅做URL字符串解析|
|外部代码执行|importlib仅加载固定的本地研究模块；不加载业务app；子进程仅使用参数列表运行Git rev-parse HEAD及ls-files，不使用shell=True|
|业务数据库|无SQLAlchemy、数据库连接、业务配置、Alembic或FastAPI导入|
|敏感信息|不读取.env；本次补上.env.*排除，并检查Git列出的输入路径；私有holdout、全文及结果目录由.gitignore排除|
|路径逃逸|快照遇到符号链接或解析后越出仓库的路径时拒绝，避免跟随到仓库外文件|
|写操作|生成入口仅写指定数据目录manifest.json，验证入口仅写显式report目标；无删除、覆盖业务文件、迁移及Git提交操作|
|隔离环境|prepare入口改为按固定路径载入验证模块，支持python -I运行；该模式隔离Python导入路径和环境变量，不等于操作系统网络沙箱|
|测试临时操作|快照测试仅在TemporaryDirectory内init/add测试夹具；本次移除原测试中不必要的临时Git commit；删除状态夹具仅涉及临时目录|

审查未发现待执行生产入口包含未经授权的网络、数据库或破坏性操作。所有输入数据按JSON读取，没有exec/eval或数据驱动模块加载。

## 2. MVP-T01真实执行状态

已实现规范JSON、文件、数据集、配置与工作树SHA-256，preparing清单生成、候选离线校验、独立题库封存入口。配置为A/B/D、BM25方法身份、一次重复、计划90答、实际0答、预算0，生成/外部监测/网络开关关闭，模型null。

本次再次尝试以下生产入口，使用绝对路径和Python隔离模式。

```powershell
python -I "E:/大创plus/GEO-Intelligent-Marketing-Dev/apps/api/scripts/prepare_geo_dataset.py" --dataset "E:/大创plus/GEO-Intelligent-Marketing-Dev/research/datasets/wireless_mouse_v1" --config "E:/大创plus/GEO-Intelligent-Marketing-Dev/research/configs/wireless_mouse_v1.json" --repo "E:/大创plus/GEO-Intelligent-Marketing-Dev"
python -I "E:/大创plus/GEO-Intelligent-Marketing-Dev/apps/api/scripts/validate_geo_dataset.py" --dataset "E:/大创plus/GEO-Intelligent-Marketing-Dev/research/datasets/wireless_mouse_v1" --config "E:/大创plus/GEO-Intelligent-Marketing-Dev/research/configs/wireless_mouse_v1.json" --repo "E:/大创plus/GEO-Intelligent-Marketing-Dev" --report "E:/大创plus/GEO-Intelligent-Marketing-Dev/research/reports/dataset_validation.json"
```

执行层返回：`Permission for this action was denied by the Claude Code auto mode classifier. Reason: [Code from External]`。命令没有运行，未换工具、拆分命令或借其他脚本绕过。当前缺少真实manifest.json、最终数据集/配置/未提交工作树哈希及端到端验证结果。MVP-T01保持TESTING，阻塞来自执行权限而非缺少用户任务授权。

正常放行后的验收条件：preparing清单生成成功；候选/批准计数正确；dataset/config/worktree哈希通过；重复生成逻辑哈希一致；验证结构无错误，研究阻塞可保持存在；实际回答0、question_bank=null、holdout_sealed=false。不能因研究正式语料为0而拒绝准备清单，也不能把准备清单称作正式冻结数据集。

## 3. 四家候选与11个已观测官方产品页

候选商家为雷柏Rapoo、绿联UGREEN、罗技Logitech、双飞燕A4TECH。尚未最终选定三家核心商家，全部selected=false。

|商家|产品型号及范围|实际官方URL|此前观测|
|---|---|---|---|
|雷柏|MT550，2025版|https://www.rapoo.cn/product/tztw7ajims37fike6mtb5a6e|GET200，日期精度|
|雷柏|MT560|https://www.rapoo.cn/product/wxj3od6rwbkgnahu41e7c9f7|GET200，日期精度|
|雷柏|MT760 mini|https://www.rapoo.cn/product/ospkcfczrw1sfw9p1v4t9zd5|GET200，日期精度|
|雷柏|MT760|https://www.rapoo.cn/product/azfbmas1oe43jpx31dpsnkw4|GET200，日期精度|
|雷柏|MT750，2025版|https://www.rapoo.cn/product/k8frck2c5cf1ogwa5kkogxro|GET200，日期精度|
|雷柏|MT760NL|https://www.rapoo.cn/product/vtoqj6gezdrju2zoqoopt7y5|GET200，日期精度|
|雷柏|MT760PRO|https://www.rapoo.cn/product/pzl18pmtshtzrzumegp29nxb|GET200，日期精度|
|绿联|M520，编码绑定待核实|https://www.lulian.cn/product/2136.html|GET200，2026-12-15T04:43:17.164829Z|
|绿联|MU102，配置待核实|https://www.lulian.cn/product/2007.html|GET200，2026-12-15T04:43:19.316545Z|
|绿联|MU101|https://www.lulian.cn/product/2006.html|GET200，2026-12-15T04:43:21.060094Z|
|罗技|M650系列页，含大小/左右手变体|https://www.logitech.com/zh-cn/shop/p/m650-signature-wireless-mouse.910-006391|GET200，日期精度|

所有日期精度观测为2026-12-15，不补造秒级时间。本次依据此前采集报告及现存摘录整理，未重新访问罗技或绕过站点限制。

## 4. 原子事实提取范围

此前11条是每页选取一条明确事实的最小录入，共9条重量和2条蓝牙支持，未覆盖此前报告已经记录的全部参数。本轮从已有观测短引文继续拆分明确参数，新增34条候选事实，总计45条（雷柏31、绿联12、罗技2），覆盖DPI分档和边界、蓝牙/版本、2.4GHz、设备数与切换、电池类型、可充电和接收器等。所有事实仍待人工审核；这是对既有短引文整理，并非完整全文参数提取。

完整提取仍未完成：当前没有完整官方正文快照，没有逐页穷举参数和说明书正文。尺寸三轴未标注轴序时不推断长宽高；续航缺完整测试条件时不生成确定时长；电池容量未被当前事实schema覆盖；未提及功能保持未知。DPI上限、离散分档及默认值分开，未观察默认值不填。连接设备数与切换不推断为同时控制能力。

M520页面编码26008、参数PID95225及关联说明书M520-26008存在身份核对项；MU102列15722与90538，未确认各配置。M650同页含多个变体，不跨变体合并尺寸重量。雷柏重量排除接收器与线缆，不自动推断电池是否计入。

## 5. 为什么正式目标页和背景页为零

11份记录均为candidate、metadata_only、short_excerpt，全文哈希为null。正式角色需满足使用范围、可读快照、身份与事实复核、去重和竞争覆盖，当前未获批准。候选URL可用于筛选和排查，但尚不能作为冻结检索正文。数据集中有45条短摘录原子事实，均待人工审核。

|统计层|候选实际值|正式实际值|首轮目标|
|---|---:|---:|---:|
|商家|4家考察|0家核心商家|3家|
|产品/官方产品页|11/11|0份获准正文|6–10目标页+30–50背景页|
|目标页|尚未正式分配|0|6–10|
|背景页|尚未正式分配|0|30–50|
|开发题|6道开发者拟稿|0道已审|配置目标18道|
|留出题|未创建正式题文|0道封存|30道，每家10道|
|生成回答|0|0|后续授权后计划90答|

实际数据位于 `research/datasets/wireless_mouse_v1`，配置版本为0.1.0-candidate。候选与正式数据分开统计，未用候选数冒充正式规模。

## 6. 技术失败、资料缺口和许可缺口

|对象|技术状态|资料状态|使用状态|
|---|---|---|---|
|雷柏7页|均已GET200，有静态参数|仅短引文入库；MT760PRO完整参数表未确认；尺寸轴序、重量条件等仍需核对|研究/全文留存/改编/再分发均待核实|
|绿联3页|均已GET200，有文字参数|仅短引文入库；M520/MU102配置身份待核对；续航条件不完整|未确认产品资料用途许可|
|罗技M650|限制发现前已GET200|仅连接方式短句和系列页元数据；具体变体未核实|条款明确限制未经书面许可的自动访问；后续自动访问停止|
|双飞燕中国站|http://www.a4tech.cn返回502；https://www.a4tech.cn请求URLError|未取得可核实中国市场具体产品参数|全球站条款用途受限；中国站许可未知|
|雷柏目录分页|静态page=2/3/4/5响应仍首屏内容|不能将重复响应算新增页|不改变许可状态|

11个已登记产品页没有GET失败；技术失败发生于双飞燕中国站入口及雷柏分页发现逻辑。资料不完整与许可未核实可同时存在，不能统一写成“采集失败”。

## 7. 权利依据及四类用途区分

以下为此前实测条款记录，当前仍需责任人按实际用途复核；未取得明确许可。pending表示未核实，不能据此断言绝对禁止一切研究，也不能据公开访问推定所有用途均获准。

|商家|公开访问/自动访问|全文本地保存|研究使用及副本改编|公开再分发|实际依据|
|---|---|---|---|---|---|
|雷柏|产品页可公开GET；robots为Allow:/|未找到明确范围|未找到明确许可，版权声明不等于特定研究禁令|未找到许可|https://www.rapoo.cn/robots.txt；官网版权声明|
|绿联|产品页公开GET成功|未确认|未确认；隐私政策和耳机协议不能代替产品网页许可|未确认|https://www.lulian.cn/news/list-357.html；https://www.lulian.cn/news/726-cn.html|
|罗技|公开可见；条款明确限制未经书面许可的机器人等自动访问|存在复制/下载限制，具体研究留存范围待书面确认|未取得适用许可，后续受限自动访问停止|未取得许可|https://www.logitech.com/zh-cn/tos/terms|
|双飞燕|中国站获取失败；全球条款限制自动系统速率不超过人工合理速率|全球内容仅供信息/个人用途，其他下载复制需事先书面同意|所列其他利用需事先书面同意，研究范围待确认|全球条款要求其他分发事先书面同意|https://www.a4tech.com/TermOfUse.aspx|

罗技此前核对短原文包含：“在未经我们明确书面准许情况下，出于任何目的地使用任何机器人、蜘蛛程序、抓屏程序或其他自动方式访问本网站或服务”。这是明确的自动访问限制；雷柏和绿联当前证据属于未找到研究许可，二者不可混为一类。最初三品牌候选雷柏/罗技/双飞燕目前尚未构成获准核心组，绿联也只是备选。

## 8. 能自主推进与确需项目组参与的工作

|工作|可自主推进的部分|需要人工参与的部分|
|---|---|---|
|已有短引文提取|拆分明确参数、规范单位与条件、同源绑定、哈希及证据区间检查|最终事实审核及重要歧义裁决|
|品牌与页面筛选|核对公开来源、资料完整度、候选及排除理由；在允许访问前提下继续筛选|确定实际许可或提供已有授权资料，决定无法获准时替换品牌|
|完整正文准备|在用途范围确认后按授权导入、清洗、去重与质量校验|确认允许保存、研究、副本改编与分发的范围及期限|
|问题集|补开发题候选、字段/重叠检查、竞争矩阵草稿|独立评测员完成留出题、人工竞争审核、仲裁与封存|
|MVP-T01执行|脚本安全审查与可复现命令已准备|执行层需放行命令；不能通过换工具绕过自动审批|

许可未确认不阻止候选元数据、明确短事实和离线代码整理；当前已继续这些工作。不得联系商家或代表项目组作许可声明。

## 9. 完成MVP-T02的具体剩余工作

1. 确认可用于研究的三家同细分市场品牌及资料用途范围，保留条款/许可依据、责任人、期限和撤回条件；如受限品牌不能取得合适资料，替换候选并重新核对竞争关系。
2. 获取获准的6–10目标页、30–50去重背景页完整可读材料；保留URL、版本、时间、原文与正文哈希；单独处理中国站失败、分页重复与SKU变体。
3. 逐页穷举schema范围内明确参数，复核实体、数值/单位、近似、条件、时点和证据区间，区分待审事实与批准事实；不能通过增加同一参数的派生字段冒充完整性。
4. 基于足够三品牌材料补足开发题候选并人工审核。当前配置目标18题，已有6题；不能为凑数量改写同一题族重复记数。
5. 独立评测员拟定30道留出题，每家10题；逐题确认另两家各有至少一页可竞争同类证据，并保留违反明确条件的困难干扰项；材料不足先补材料。
6. 完成跨URL/正文去重、问题题族隔离、事实与竞争矩阵人工复核；正式题文和gold留在私有目录。
7. 获执行放行后跑prepare/validate及隔离测试，保留真实结构错误、研究阻塞和哈希；独立封存完成后再更新题库标识。MVP-T02满足全部前置后才能验收。

当前未进入MVP-T03，没有实现或运行BM25检索、模型回答和效果实验。

## 10. 测试与影响

此前版本数据测试21项、manifest测试7项通过，合计28项通过、失败0、跳过0。本次新增候选/正式计数、安全开关拒绝及.env变体排除测试，移除测试中的不必要临时Git commit。最终测试命令本次也被同一自动审批理由拦截，因此不能把此前28项通过当作本次改动后已经复测。

```powershell
python -I -m unittest discover -s "E:/大创plus/GEO-Intelligent-Marketing-Dev/research/tests" -p "test_dataset.py" -v
python -I -m unittest discover -s "E:/大创plus/GEO-Intelligent-Marketing-Dev/apps/api/research/tests" -p "test_manifest.py" -v
```

新增依赖0；未调用付费API、访问业务数据库、启动完整应用、修改业务前端、迁移、提交或推送Git。新代码和数据仍等待最终离线执行验证。
