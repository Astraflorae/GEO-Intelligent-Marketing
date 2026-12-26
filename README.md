# 见引 GEO Intelligent Marketing

准备真实实验材料时，可从[逐页核对资料许可](docs/delivery/rights_check.md)开始，按品牌分工并检查私有元数据。[无线鼠标开发题核查](research/reports/mouse_dev_workshop.md)列出 18 道草稿和 6 道优先查证题，均待审核。

本地可运行的 GEO（生成式引擎优化）工作台：商家档案、官网诊断与知识库、检索/问答、**V7 真实 AI 搜索可见性监测**，以及 **V8 DE-GEO**（双层证据 Diagnose-then-Repair，sufficiency 门控）。不是 AgentGEO 论文数字复现，也不会自动改商家网站。

**研发基线**为 2026-12-19 核准的 `origin/main`（PR #10，`ed5d02c`，含 V8.0 DE-GEO）。大创研发在 `codex/geo-delivery` 继续。历史标签保持不变。

## 先看演示

**组内 Windows 练习包**　收到预构建压缩包的同学可按[使用说明](docs/delivery/windows_practice.md)完整解压并双击 `Start.cmd`。需要本机 64 位 Python 3.14 和 PostgreSQL 工具。第一次安装需联网或另备完整依赖，之后可以复用。开发人员可按[重建流程](docs/clean_install.md#制作组内练习包)从两次构建生成同一版本。

**从一条错误回答查到来源**　装好依赖后双击 [demo-preview.cmd](demo-preview.cmd)，在启动窗口打开「从虚构回答核对鼠标网页」。进入历史批次，展开 fixture-甲，点「核查这条回答的事实与引用」→「用原问题核对网页」。题目问 K46，网页写的是 K46S。选择已采集网页和已确认知识，比较两种型号的电池数量，再按[操作手册](docs/delivery/user_acceptance.md#从监测回答核对网页)设为对照、补句、复测和还原。餐饮练习可检查迎客时间能否证明电话接听时间。

**复算订座时段实验**　[八道餐饮新题](research/reports/call_transfer.md)各配四种网页。明确场景 0/24 达标，存疑场景 8/8 暂缓，总分与全部暂缓相同。在仓库根目录执行下面的命令，打开新生成的 `calls.html` 逐题核对。只需 Python 3.11 及以上版本的标准库。事后改写对照不计入首测。

```sh
python -I -B -S -X utf8 apps/api/scripts/call_transfer.py --out calls.json --html calls.html
```

**从报告回到原始资料**　在已安装依赖的 Windows 工作副本双击 [demo-preview.cmd](demo-preview.cmd)，首次进入先跳过引导。默认展开「单题核对」。收起它，找到桐叶小馆（虚构练习）的报告，或直接打开启动窗口列出的「餐饮问题与知识库核对」地址。

1. 点报告里的「带着问题核对」。只带入顾客问题，会清空当前核对草稿。也可在「单题核对」内直接选择「知识库核对」并输入问题。
2. 点「选择已采集网页」，再点「选择已确认知识」。分别选中小馆的晚市迎客说明和订位电话接听说明。点「核对这道题」，检查下午三点接电话和傍晚五点半迎客的区别。
3. 点「设为对照」，手动把知识原句补到网页摘录末尾，再核对。点「还原对照原文」并重新核对。选择「汀狐配件（虚构练习）」还可检验 K46S 的电池说明能否回答 K46 的问题。

演示使用临时库，改动仅在网页摘录中生效。知识撤回确认或资料版本变化后，再核对会要求重选。退出时在启动窗口按 Ctrl+C。[逐题报告](research/reports/linked_review.md)保留了新题首次全部暂缓的结果。运行 `python -I -B -S -X utf8 apps/api/scripts/linked_review.py --html linked.html`，打开 `linked.html` 可查每道题的三段原文、首次判断和看题后复测。

**同一道题，补一句再核对**　在装好依赖的 Windows 工作副本双击 [demo-preview.cmd](demo-preview.cmd)。进入「智能分析 → 单题核对」，首次使用先跳过引导。选择「接听时间」并核对，将结果设为对照。把右侧专线说明原句追加到左侧网页摘录，重新核对，再还原原文并复测。选择「资料冲突」可看应当保留原文的反例。练习用临时数据库，修改仅留在当前页面。

**检查失败的题**　[单题核对报告](research/reports/preview_transfer.md)区分首次测试和同题修正。在仓库根目录运行 `python -I -B -S -X utf8 apps/api/scripts/preview_followup.py --html review.html`，用浏览器打开新生成的 `review.html`，先看 E06 的误提和 E04 的退步。全部为合成开发题。

**检查网页是否需要修改**　[订座诊断的 12 个场景](research/reports/booking_review.md)对照了店里几点开餐、专线几点接听、能否跨周预约。运行 `python -I -B -S -X utf8 apps/api/scripts/booking_review.py` 可复算首次结果与同题修复记录。

**逐条核对检索结果**　[餐饮和鼠标的同题对照](research/reports/scope_search.md)可在仓库根目录用 `python -I -B -S -X utf8 apps/api/scripts/scope_search.py --out repeat` 生成本地页面。打开 `repeat/见引-检索证据对照.html`，切换检索方式检查分店、人数、型号及网页出处。页面只展示冻结对照，后续同题修复和正式实验分开记录。

**[从录入到撤销](docs/delivery/copy_replay.md#从原文开始录入)**　在已安装项目依赖的 Windows 工作副本双击 [demo-review.cmd](demo-review.cmd)，进入「副本审核」。展开「直接录入获准副本」，点「鼠标蓝牙」载入虚构练习。审核后用同一问题检索各版副本，再撤销并重跑。演示用临时数据库，退出前请保存所需记录。这里的检索限于一份副本，无法证明平台推荐率变化。

**[逐句查引用](research/reports/case_links.md)** 打开成果包里的「24-逐句查引用.html」，依次点第 66 次回答的两个 [S2]。同一条资料支持蓝牙连接，却与电池数量矛盾。五例 228 条回答中有 154 条引用了目标资料，123 条的每处目标引用都得到充分支持。以上为 AI 事后核查，独立人工审核仍待完成。

**[五例同题对照](research/reports/public_case_view.md)** 在「效果评估」的「公开资料复测」中打开天天渔港，运行前后复测，再展开「只改一项，回答会变吗？」。固定第一位，只改编号，点开两条回答的角标，检查营业时段能否证明晚上九点还接单。[查看完整实验](research/reports/case_order.md)。

**[复算已保存的副本记录](docs/delivery/copy_replay.md)** 打开「效果评估」→「副本审核」→「复算已保存的记录」。附六份虚构练习，可核对补充、撤销、驳回和保留原文。刷新后重新导入为只读。真实材料仍需通过当天授权和时效核验。

**[提示与编号对照](research/reports/qa_prompt.md)** 28 问共 112 次本机生成。对 18 个资料齐全的问题，精简提示搭配数字编号把直接拒答从 9 条降至 1 条，但两份助手盲评均显示正文正确数仍为 7 条。应用保留默认提示，增加问题复述检查和条件核对。

**[跨商家复核](research/reports/qa_fresh.md)** 固定应用 ea91b0b 运行 64 问。已见组和新增组双问引齐分别为 12/12 和 0/12。新增组有 6 问候选不全、15 问候选齐但漏引、3 问引齐。两位助手均指出三条误答。31bbe99 已针对这些问题做回归测试，尚未在下一组新题验证。

**[餐饮联合核算回归](research/reports/qa_orders.md)** 沿用下面的压力测试题。修复后，两种问法都引齐依据的意图从 2/12 增至 7/12，餐饮 6/6，无线鼠标 1/6。单问引齐 19/24，其中 2 条仍被系统标为未验证。已见题结果不能估计新题准确率或平台推荐率。

**换个问法还能答对吗？** [新商家压力测试](research/reports/qa_transfer.md)包含 4 家虚构商家、16 个意图和 32 种问法。12 个可答意图里，两版均只有 2 个在两种问法下引齐必要依据。后续修复另查了 5 种输入，仍需用新问题验证。

**原文核对与检索消融**　 [六题原文核对](research/reports/qa_policy.md)记录在同一批已知开发题上恢复的 6 道漏答，附齐依据从 12/18 变为 18/18。[候选条数与诊断建议](research/reports/diagnosis_limits.md)另用 28 题比较路由、图谱和事实校验。两项均未使用独立留出题。

[周六带孩子用餐的两轮操作与上次复测](research/reports/qa_recheck.md)说明怎样先发现餐椅信息缺口，再核对营业时间与设施。24 道已知题中，18 道要求引用，12 道附齐依据，6 道有依据仍拒答。

[本机问答补测](research/reports/qa_generation.md)记录了两个历史版本在 24 道餐饮和鼠标开发题上的 48 份最终回答。报告含逐题复核页生成方法，以及当前程序对复合题、拒答与流式引用的单独回放步骤。

打开团队包中的「13-问答分流回放.html」，选择 d02、m02、m09，可逐条查看[问答如何核对接单时间、鼠标型号与保修条件](research/reports/scoped_qa.md)。新旧两版各处理 24 道合成开发题，本轮抵达模型入口即停止。m01 和 m10 暴露了复合题证据齐全仍未作答的局限。

此前的[双行业陈述核查](research/reports/constraint_check.md)记录了一次失败的判断实验。六种方法在 24 道合成开发题上均只答对 8 道。新版团队包内打开「11-双行业逐题核查.html」，搜索 d02 和 m02，核对停止接单时间与型号错位。另有 [72 次事后探查](research/fixtures/constraint_probe/protocol.md)。这些结果没有计入正式推荐率实验。

将同题对照版成果包完整解压，双击「00-从这里开始.html」。首页可直接播放[69 秒演示](research/reports/public_case_video.md)，也可打开[五例同题对照](research/reports/public_case_view.md)、完整实验和许可清单。在源码目录中可按下文启动完整系统。

已装好项目依赖和 PostgreSQL 工具时，在仓库根目录用 PowerShell 执行以下两条命令。第二条命令只启动本机临时服务，不加载业务配置或模型密钥。使用终端打印的地址，按 Ctrl+C 退出并清理演示库。

```powershell
npm.cmd --prefix apps/web run build
& apps/api/.venv/Scripts/python.exe apps/api/scripts/demo_web.py
```

进入“知识检索”，在青杏茶社演示档案询问“周末几点打烊？”，查看命中路径和证据。进入“效果评估 → 公开资料复测”，对比餐饮和无线鼠标的原版、候选副本和撤销结果。选「第一代 Magic Mouse 供电」，点开原版回答中的 [S1]，检查它引用的是哪款鼠标。再点「拆开看文字和顺序」。[五个案例的 24 次本机问答](research/reports/public_case_qa.md)可逐条查看输入与回答。排名只衡量本地 BM25 检索，不能说明 AI 平台推荐率发生变化。

[同题故障对照](research/reports/diagnosis_twins.md)固定 8 个商家问题，逐一改变网页采集、知识抽取与索引状态。可在交付包的「25-同题故障对照」检查原始误判和修正后的结果。48 个场景均使用虚构资料。

[新题诊断对照](research/reports/diagnosis_transfer.md)在规则冻结后新增餐饮、无线鼠标各 8 题。96 个场景的命中数从 44 增至 57，其中 B 组从 24 降至 22。可在「26-新题诊断对照」检查退步的订座题。运行 `python -I -B -S -X utf8 apps/api/scripts/transfer_score.py --out transfer` 可离线重建对照页和逐条报告。

在“效果评估 → 副本审核”可以演练补写、驳回和撤销。在“事实核查”可以点选角标，区分多次出现的同一句话，逐句比对商家资料与实际引用。[虚构门店练习](docs/delivery/user_acceptance.md)演示了同一个来源为什么对一楼充分、对二楼只部分支持。[两期对照](research/reports/paired_monitoring.md)提供按回答分组的统计和离线复算。临时演示库没有真实平台记录。早期流程见[核查视频讲稿](research/reports/review_demo.md)。[三组餐饮重复试验](research/reports/pilot_qa.md)和[无线鼠标逐条核对](research/reports/mouse_source_audit.md)分开报告。

在 `demo_web.py` 后加 `--practice` 可打开终端中的「虚构核查练习」和「两期对照练习」。练习使用虚构商家和临时数据库，无需模型密钥。可检查同题前后回答、失败分母、参照题与[离线复算](research/reports/paired_monitoring.md)。[副本审核](research/reports/scoped_copy_engineering.md)另含餐饮时段和无线鼠标连接条件的补句与拒绝示例。

缺少资料时，可打开[无线鼠标选材页](research/reports/mouse_coverage.md)，切换品牌组合和开发题，下载待核事项。收到两人的事实复核笔记后，用[离线比较工具](research/reports/mouse_notes.md)逐项检查分歧。选材和复核均不会自动批准样本。

准备真实实验时先看[资料收集单](docs/delivery/evidence_request.md)和[封存前预检](research/reports/intake_engineering.md)。截至 2026-12-19，无线鼠标正式实验仍为 0/90。软著和竞赛见[团队核对稿](docs/delivery/filing/README.md)。

本机研究可从[两轮真实生成的虚构餐饮演练](research/reports/local_rehearsal.md)入手。解压成果包即可离线核对每次输入、回答和来源。另有[受控执行说明](research/reports/controlled_run.md)，仅限材料权限、独立封存、编辑版本和运行许可全部核准后使用。

[监测计分和引用规则](research/reports/monitor_scoring.md) · [双人主张复核](research/reports/claim_blind.md) · [五例回答复核](research/reports/public_case_review.md) · [餐饮检索的证据覆盖](research/reports/retrieval_support.md) · [空缓存安装](research/reports/uncached_install.md)

[验收表与测试入口](docs/acceptance.md) · [隔离安装](docs/clean_install.md) · [操作手册](docs/delivery/user_acceptance.md) · [案例与署名](research/datasets/open_examples_v1/README.md) · [研发阶段报告](docs/delivery/stage_report.md) · [无线鼠标数据缺口](research/reports/data_readiness.md)

## 诚实边界

- **V6 人工 UX 验收已通过**；自动化测试以当时记录为准。云环境 **未使用 DeepSeek 做 live 问答打分**，没有编造 citation/LLM 分数。
- **V7 监测不伪造消费级 AI 搜索结果。** 无官方 web-search 密钥时，适配器记 `unconfigured` / stub，绝不用普通聊天冒充「联网搜索」或 Perplexity / ChatGPT Search / Google AI Mode 等消费端产品。
- 云环境默认 **没有付费搜索 API Key**。本仓库交付适配器、公式、题库、实验、单测与本地 live 脚本；未批准的付费 API 只 stub。
- 后端测试会写入和清理数据。请用 `apps/api/scripts/isolated_check.py` 创建独立临时库，直接运行 pytest 可能读取业务 `.env`。

## 能力分层（V7）

| 层 | 含义 | 可否当「AI 搜索监测」 |
| --- | --- | --- |
| Plain LLM | 官方聊天补全，无 web 工具 | 否。可记录为「无联网聊天」实验，`web_search=false` |
| Web-enabled API | 供应商官方联网/检索工具（如 OpenAI `web_search`、通义 `enable_search`、Tavily、Gemini grounding） | 是，且仅在密钥已配置时真正请求 |
| Consumer AI search | 消费端搜索产品官方 API（如 Perplexity Sonar） | 是；未付费/未批准则 stub，禁止登录绕过或验证码绕过 |

## 本地启动

见 `docs/progress.md`、`docs/env.md`。API：`apps/api`；前端：`apps/web`。

## V6 维护（非阻断，不再开质量战役）

历程/简介召回、OCR 可选、链家子域跳转、名创 gold 噪声等列入 changelog 维护段，不作为 V7 范围。
