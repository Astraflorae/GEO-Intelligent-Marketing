# 见引 GEO 大创验收记录

2026-12-26　应用 `16d9e56` 已支持[从监测回答回查网页](delivery/user_acceptance.md#从监测回答核对网页)。临时补句、复测和还原后，返回原句核查仍能看到未提交的判断。录制 72.08 秒虚构鼠标案例。Edge 断网模拟 1440、1366 和 390 三种宽度，通过六处跳转、四份复查页和复算包下载检查。复算包解压后核对 116 份文件与清单，13 份输出逐字节一致。

[订座时段实验](../research/reports/call_transfer.md)中，旧题餐饮 12/12、鼠标 12/12。另编 8 题，每题四种网页，原样明确条件 0/24 达标，存疑 8/8 暂缓。临时库复测与封存结果逐题一致。另做[按页剔除分析](../research/reports/page_sensitivity.md)，合成演练中 D 比 B 多一次有支持的目标页引用，来自保留原文的负对照页。未增加正式回答或外部回执。

后端通过 2,596 项，跳过 5 项，1 条依赖警告。四组前端测试、静态检查和构建通过，仍有超过 500 kB 的资源。研究测试首次运行有两项公开案例归档失败，因共用归档程序新增了[受控审核的角色检查](../research/reports/claim_blind.md)。`00b0201` 将公开练习明确标为无角色名单，保留正式审核限制和旧版练习回执格式。修复后含浏览器的研究测试 635 项全部通过。

2026-12-22　应用 `3ebe7c8` 改进商家切换与监测确认。用同一套[断网交互测试](../apps/web/scripts/check-merchant-switch.py)回放旧构建，发现混入其他商家任务时选错任务、改选报告后仍显示旧分差、商家目录没有跟随顶栏切换。修正后三页通过。另用[模拟监测](../apps/web/scripts/check-monitor-execution.py)检查晚到预估、换配置清空勾选、试运行、离线对照和重试。未向平台发请求。前端 4 组原有测试通过，静态检查从 26 条警告降到 0，两份按需加载的资源仍超过 500 kB。最新[同机重建](clean_install.md)核对 323 份源文件，45 份前端产物与工作树逐字节一致。

2026-12-22　[从报告选取同商家资料并复测](../research/reports/linked_review.md)已接入「智能分析」。新编 8 个合成开发问题各配 3 段网页，首次 24 个场景全部暂缓。修正后同题餐饮命中 8/12，鼠标 12/12，餐饮 4 个问题均有一处失误。两轮分别还原一致 24/24，撤回审核后各拒绝旧选择 24/24。应用 `d0b6ca1` 后端 2,557 项通过、5 项跳过，1 条依赖警告。研究测试含浏览器 613 项通过，前端四组测试通过，静态检查有 26 条警告，构建仍提示大块资源。[同机离线重建](clean_install.md)完成。独立复算包核对 102 份文件和清单，11 份输出逐字节一致。64 秒字幕演示和 3 份复查页在两种宽度下通过断网检查。正式回答仍为 0/90，未新增商家授权、软著或竞赛回执。

2026-12-22　[单题核对与同题复测](../research/reports/preview_transfer.md)已接入「智能分析」。首轮 24 道合成新题全部暂缓，修正后同题餐饮命中 11/12、鼠标 12/12。再换新题，两组各 2/6。E06 误提修改，追加保护后转为暂缓，E04 同时由正确转错。旧检索场景 A+B、C+D 严格命中分别为 96/96、81/96。没有据此推断真实推荐率。应用 `9829a0e` 后端通过 2,420 项、跳过 5 项，有 1 项依赖警告。研究测试含浏览器通过 601 项。四组前端测试通过，静态检查仍有 26 条警告，构建提示部分资源超过 500 kB。离线复算包解压后核对 87 份文件和清单，9 份产物逐字节一致。另录制 62 秒字幕演示，断网验证两个宽度各五次跳转、两份复查页及内嵌复算包。

2026-12-22　[订座诊断复查](../research/reports/booking_review.md)中，`ed86b4d` 对已见 C、D 组的严格命中从 36/96 增至 47/96，变化集中于两道订座题。另编 12 个场景，知识已提供，4 个网页缺口仅 1 个得到有据提议，8 个应保留原文的场景没有误提修改。应用 `05ca695` 修复把订位号码当成接听时段的误判，同时把一例原本判对的跨周预订也转为暂缓。后端通过 2,299 项、跳过 5 项、依赖警告 1 项，研究程序通过 586 项。独立复算包核对 49 份文件和清单，5 份输出逐字节相同。未新增正式样本或外部回执。

2026-12-22　[双行业检索对照](../research/reports/scope_search.md)保留 32 道合成基础题和 192 个场景。冻结后新编组首条命中从 39/96 到 61/96，固定混合为 52/96。前三条直接证据召回仍低于固定混合，完整严格诊断维持 36/96。看题后修复的记录另存。应用 `5eb9735` 后端通过 2,277 项、跳过 5 项、依赖警告 1 项，研究程序含浏览器通过 583 项。[同机重建](clean_install.md)通过，独立复算包解压后四份输出逐字节相同。审核与许可仍未补齐，正式回答 0/90。

2026-12-22　应用 `24576e2` 支持[从两份获准全文录入副本](delivery/copy_replay.md#从原文开始录入)。四个虚构案例中，未改动时本地 BM25 首条均未含完整原句，通过补充后四例均命中，撤销后逐字恢复。检索未返回资料时保留原文。核验、复核和许可都要由团队据实确认。表单只识别有限句式，合成练习不能用于估计推荐率。后端 2,113 项通过、5 项跳过，研究 575 项、数据集 25 项通过。桌面与手机浏览器、[两次同机重建](clean_install.md)及六份旧记录复算通过。无线鼠标 11 个候选页、45 条事实仍待核，正式回答 0/90。

2026-12-22　[商家问答证据回放](../research/reports/qa_path.md)核对 12 家虚构商户、96 个问题的两版回答并另做同题回归，共 288 条。两种问法均引齐必要资料的可答意图在已见组从 22/24 增至 24/24，冻结后新编组仍为 1/12。有一问两条资料都引对却仍答错切换按键。事后修复回归为 12/12，未另评正文。后端 2,078 项通过、5 项跳过、1 项依赖警告，研究程序含浏览器 575 项、数据集 25 项通过。[应用独立环境重建](clean_install.md)通过，同机完成。无外部模型调用和正式样本新增。

2026-12-22　提交 `016a58a` 支持审核位于回答开头或单列来源中的孤立角标，不能用它们增加主张支持数。[逐项支持核查](../research/reports/claim_blind.md#目标页是否支持每次引用)经过主计分复验后，按全部和各商家单独报告。答辩辅助页可切换同一道虚构餐饮题的六种写法，390 与 1440 像素宽度下离线通过。两份练习表各 18 项，均为空表。最早的无摘要表单与当前模板不一致，已保留原件。上一版有摘要的表单和本次新表单均通过。研究程序 566 项、独立数据集测试 25 项通过。

2026-12-22　提交 `bd45ae3` 核对 DPI 预设档的原文和来源边界。[选页核查](../research/reports/mouse_dev_workshop.md#九个目标页能否覆盖开发题)另拟两道替代题后，55 种组合中 2 种满足九页各用至少一次并覆盖 18 道拟题的条件。与独立枚举 2,160 种分题结果一致。即使优先平衡也只能分为 8 / 8 / 2 题。候选表未变，绝大部分拟题只有一家可查。11 页与 45 条事实仍待核，已审开发题 0/18，独立封存 0/30，正式回答 0/90。

2026-12-22　[中期答辩演练](delivery/competition_brief.md#中期答辩演练)已更新为 17 页，含逐页备注和来源。10 张原生表格在 WPS 12.0 的临时副本中修改首尾数据格、保存并重开，20 处均通过。导出 PDF 后逐页核对文字和画面。演练包与含应用源码的成果包分开保存。离线解压后检查 10 个文件摘要、两种屏宽各 5 次视频跳转和两份交互记录。尚未在独立设备或 Microsoft PowerPoint 验证。

2026-12-22　[无线鼠标开发题核查](../research/reports/mouse_dev_workshop.md)保留原表 6 题，另拟 12 题。18 题中有 6 题的候选字段涉及两个相符品牌，没有一题已具备三家竞争证据。团队本机的补充页独立于演示包。原始七张表和准入配置未变，已审开发题 0/18、独立封存 0/30、正式回答 0/90。研究程序 534 项、数据集 25 项均通过。390 与 1440 像素下各核对 198 行，零外部请求。

2026-12-22　[联系类补检](../research/reports/diagnosis_transfer.md#应用中的第二次检索)完成同题复查。应用提交 `4b2a908` 在 144 个已见场景中发起 25 次补检，原开发题 D3 的订座知识已找回，24 次补充网页建议均用于预设的网页缺口。没有新增独立题、正式回答、人工评审或平台效果证明。后端 1,771 项通过，5 项外站跳过，1 项依赖警告。

2026-12-22　[新题诊断对照](../research/reports/diagnosis_transfer.md)在规则冻结后增加 16 个合成商家，餐饮和无线鼠标各 8 家。96 个场景中，诊断命中 44 → 57，严格命中 31 → 47。B 组退步 2 次。查看错误后复测的 96/96 单列为开发回归。原开发题仍有 1 次未取回索引内证据。正式回答 0/90，待核 11 页、45 条事实。未收回独立人工判读、异机验证记录或新增外部回执。

应用代码 `a92f827` 的本机缓存与空缓存重建均通过，源文件 307 份。隔离后端 1,765 项通过、5 项外站检查跳过，保留 1 项依赖警告。研究程序含浏览器检查 515 项通过，数据集 25 项通过。页面「26-新题诊断对照」可按版本、商家、故障和消融方式核查资料。

2026-12-22　[同题故障对照](../research/reports/diagnosis_twins.md)以 8 家虚构商户的 6 种资料状态验证完整规则、三种消融和 6 组本机生成。288 次生成均保留。原规则诊断 18/48，修正分店地址与电池规格后同题 25/48，应补网页识别 2/8。未在独立新题验证改善。

2026-12-22　[两人独立复核](../research/reports/link_review.md)已生成两份各 131 题的空白离线表。手机和桌面均通过保存、恢复、跨表拒收和测试导出。回收程序按两人原票计算一致率与 κ，再还原到 245 处引用。当前尚无真人回收记录，测试填答仅用于临时回归。日常[商家事实核查](delivery/user_acceptance.md)另支持按位置区分重复原句、部分支持及分开撤回。

2026-12-22　[逐句查引用](../research/reports/case_links.md)复核两轮 228 条回答中的 245 个规范角标，保留每处的相邻句和对应来源。154 条含目标角标，123 条的所有目标引用充分，109 条还满足正文核心要求，其中 4 条仍错引其他来源。两份 AI 判读一致不代表真人复核。手机和桌面宽度均逐条核对回答与角标，研究程序 483 项测试通过。未新增正式样本。

2026-12-22　[前端构建一致性](clean_install.md)已复核。限定样式扫描范围后，工作树、缓存重装、空缓存重装的 45 个前端文件逐字节一致。交付核验脚本支持 `--dist` 对照单独构建的目录。新增的[首页检查](../apps/api/scripts/check_delivery_start.py)可从已解压的成果包验证播放、三条操作路线和文件链接。

2026-12-22　[五例同题对照](../research/reports/public_case_view.md)已接入应用和离线页。390 与 1440 像素宽度各复查 24 条历史回答与 114 种同题输入，离线页未发出外部请求。两次本机重建均完成，其中一次清空依赖缓存后重装，各保存 21 张截图，源码无漂移。尚缺另一台电脑上的独立验收。

本轮隔离数据库测试 1,443 项通过、5 项外网测试跳过、1 项依赖警告。前端四组测试和构建通过，静态检查保留 26 条警告，3D 和图表资源仍超过 500 kB。正式实验准入复查仍为 0/90，未调用外部平台。

[公开案例的文字、位置和编号对照](../research/reports/case_order.md)在两家餐饮与三款鼠标上完成本机 228 次生成。五例共用十种问法。可逐次核对回答、角标和证据，正文判断来自两次 AI 开发核查，不计人工审核或正式样本。

[回答、双审与计分](../research/reports/claim_blind.md)已通过三份虚构回答的争议裁决和整批失败测试，以及 90 个合成位置的压力测试。后者仅重复六个开发问题，未新增独立题。正式正向运行、真实双人审核、第三人裁决及独立复算仍待验证。

[三组对照敏感性分析](../research/reports/evaluation_engineering.md)已用手写算例和六题餐饮模拟记录核对。逐商家并列配对题、三组齐全题、漏答与待定标签边界。尚无正式样本或置信区间。

[资料准入清单与元数据预检](delivery/rights_check.md)已验证桌面、手机、分品牌打印及草稿恢复。候选 11 页、45 条待审事实。正式导入在读取凭据前检查重复编号、产品归属、来源域名、许可范围和期限。正式回答仍为 0/90。

项目周期按开题检查表为 2026-09-30 至 2028-03-30。申报书与开题报告分别将中期检查安排在 2027 年第一、二季度。先按第一季度准备，学校通知到达后更新。下表记录技术验证和团队交付的不同状态，不能据此推断已经通过学校验收。

[餐饮复问及本机复测](../research/reports/qa_recheck.md)已在隔离环境完成。缺少餐椅资料时保留不确定，补录后可展开两条原文并回看旧消息。该证据限于内部知识库及合成开发题。正式独立实验和平台效果仍待验证。

**[复算已保存的副本记录](delivery/copy_replay.md)** 打开「效果评估」→「副本审核」→「复算已保存的记录」。附六份虚构练习，可核对补充、撤销、驳回和保留原文。刷新后重新导入为只读。真实材料仍需通过当天授权和时效核验。

**[提示与编号对照](../research/reports/qa_prompt.md)** 28 问共 112 次本机生成。对 18 个资料齐全的问题，精简提示搭配数字编号把直接拒答从 9 条降至 1 条，但两份助手盲评均显示正文正确数仍为 7 条。应用保留默认提示，增加问题复述检查和条件核对。

**[跨商家复核](../research/reports/qa_fresh.md)** 固定应用 ea91b0b 运行 64 问。已见组和新增组双问引齐分别为 12/12 和 0/12。新增组有 6 问候选不全、15 问候选齐但漏引、3 问引齐。两位助手均指出三条误答。31bbe99 已针对这些问题做回归测试，尚未在下一组新题验证。

**[餐饮联合核算回归](../research/reports/qa_orders.md)** 沿用下面的压力测试题。修复后，两种问法都引齐依据的意图从 2/12 增至 7/12，餐饮 6/6，无线鼠标 1/6。单问引齐 19/24，其中 2 条仍被系统标为未验证。已见题结果不能估计新题准确率或平台推荐率。

**换个问法还能答对吗？** [新商家压力测试](../research/reports/qa_transfer.md)包含 4 家虚构商家、16 个意图和 32 种问法。12 个可答意图里，两版均只有 2 个在两种问法下引齐必要依据。后续修复另查了 5 种输入，仍需用新问题验证。

**原文核对与检索消融**　 [六题原文核对](../research/reports/qa_policy.md)记录在同一批已知开发题上恢复的 6 道漏答，附齐依据从 12/18 变为 18/18。[候选条数与诊断建议](../research/reports/diagnosis_limits.md)另用 28 题比较路由、图谱和事实校验。两项均未使用独立留出题。

## 起点与证据

- 2026-12-19 从 GitHub 核对 `main` 为 `ed5d02c8160f1c55a1a24843d13a7346ade6415c`（PR #10）。原本地 `feature/v8.0` 为 `6e1143e306a1f7b5710e228c05137adbbb0e1afe`，无独有提交，落后两次提交。保留原工作区改动，在 `codex/geo-delivery` 开发。
- 学校依据为申报书“研究内容和拟解决关键问题”“预期研究成果”、开题报告第三及第五节、开题检查表“成果形式”和“下一阶段”。不在仓库保存含个人信息的原件。指导意见强调商家知识图谱、自适应检索、GEO Agent 与 AI 推荐率实验。
- 2026-12-19 团队确认多行业并行，最终案例覆盖餐饮与无线鼠标。两行业建独立问题集、竞争关系与分母。无线鼠标资料可用范围尚未确认。
- [研发规划](GEO_RESEARCH_AND_DEVELOPMENT_PLAN.md)第 19 节为首轮实验设计。历史[基线审计](../research/reports/baseline_audit.md)和[执行报告](../research/reports/execution_report.md)只代表当时版本。基于本地临时库复测，严禁用现有业务库运行清表和降级测试。

## 验收清单

| 学校承诺 | 现有依据与缺口 | 下一步和验收证据 |
| --- | --- | --- |
| 可部署的 Web 系统 | `16d9e56` 在 Windows 同机完成[离线重建](clean_install.md)和[空缓存安装](../research/reports/uncached_install.md)，323 份源文件相同。两套新环境与工作树的 45 个构建产物逐字节一致 | 独立机器及生产部署仍待验证。图表和三维视图资源包待优化 |
| 多源知识图谱 | [冲突作用范围测试](../apps/api/tests/test_conflict_scopes.py)覆盖日期、周末、号码用途等。可按商家和关系查到证据。产品页与 FAQ 的[同型号保修冲突](../apps/api/tests/test_warranty_flow.py)可成组复核，拒绝一方后仍保留另一方待核 | 旧记录丢失的条件需获准重新抽取。多门店隐含适用范围、旧资料仍需人工审核 |
| 自适应检索 | [餐饮开发集](../research/reports/retrieval_benchmark.md)首条 24/24，[逐项核对](../research/reports/retrieval_support.md)仅 16 题具备必要证据。[双行业前轮](../research/reports/diagnosis_transfer.md)为自适应 48/96、固定混合 59/96。另编题的[冻结对照](../research/reports/scope_search.md)为 61/96 和 52/96 | 前三条找回 68/96 和 86/96 条直接证据。需另用获准真实资料、独立题及人工判读检验能否同时找对和找全。未解决饮食限制的全部配料核验 |
| 多模型监测与 GEO Score | [监测计分](../research/reports/monitor_scoring.md)区分实体、推荐、好评、实际引用、官网归属与检索候选，阻断口径不一致的趋势。可见性按联网模式下成功的回答计算，引用分母剔除无法核实的记录，存在这类缺失时不报综合分。[逐句核查](../apps/api/tests/test_claim_reviews.py)仅统计明确执行搜索的成功回答，分开计算事实准确和引用支持 | 等待获准的实测。按同一模型和题集重复监测，人工核实事实及适用日期。核查代号为自报，团队本地使用需保证访问权限 |
| 引用能否支持原句 | [虚构门店练习](delivery/user_acceptance.md)在同一回答两处相同原句分别判定支持、部分支持，检查刷新及独立撤回。[接口回归](../apps/api/tests/test_claim_reviews.py)还覆盖位置偏移、歧义编号、资料过期和旧记录 | 角标旁片段只是候选，需人核对楼层、日期、产品型号及原始页面。只计算选中片段 |
| 同题前后比较 | [两期对照](../research/reports/paired_monitoring.md)分平台核对同题、版本、参数、重复和缺失，用 64 条虚构记录验证导出和复算。v2 新增部分支持和来源分组，v1 保留原统计 | 对真实商家先固定参照、时间窗和分析方案。观察结果须与受控实验分开 |
| 诊断、优化、复测 | [副本测试](../apps/api/tests/test_copy_review.py)通过差异预览、驳回、复测、撤销、权限变化拦截。支持[受限数量、时段和连接条件](../research/reports/scoped_copy_engineering.md)，内部故障保留原文。另有[手填摘录](../research/reports/preview_transfer.md)和[知识库选取](../research/reports/linked_review.md)，支持临时对照、手动补充、复测与还原 | 副本仅支持单处补入原句。复核人代号属自报。知识库选择复查商家归属、来源、时效和版本，手填部分依赖用户核对。两种摘录均不检索全站，不保存或发布修改。真实授权、新题误提及过度暂缓仍需独立审核 |
| 无线鼠标首轮对照 | [数据审计](../research/reports/data_readiness.md)有 11 个候选页、45 条待审事实。0 个合格全文页，0 道封存题，正式回答 0/90 | 依照[资料清单](delivery/evidence_request.md)和[本轮配置](../research/reports/intake_engineering.md)准备 3 家同业商家、9 个目标页、36 个背景页、18 道已审开发题和 30 道独立留出题。固定原文 A、普通改写 B、选择性优化 D |
| 消融及对照 | [28 题规则消融](../research/reports/diagnosis_benchmark.md)已完成开发测试，关闭路由后准确率不变。[16 道新题](../research/reports/diagnosis_transfer.md)的冻结版严格命中 47/96，关闭路由或图谱也为 47/96。[本地问答](../research/reports/local_llm.md)共 96 次真实离线生成，统计回答状态、引用、用量、时延和助手核对的错误 | 固定独立评测协议，加入未知题、真实许可材料与盲审，重复生成。区分回答状态、事实可靠性、修改效果与平台推荐 |
| 3–5 个代表性案例 | [公开短摘要](../research/datasets/open_examples_v1/README.md)含 2 个餐饮与 3 个无线鼠标实例。支持本地原版、候选、撤销复测及[24 次本地问答](../research/reports/public_case_qa.md)的逐条核对 | 仍缺经商家确认的材料及多轮 AI 推荐率。受控本地结果和真实平台分别汇总 |
| 数据与成果复算 | [T10 离线复算](../research/reports/reproduction_engineering.md)含 18 个合成单元，17 条预设回答与 1 次注入失败 | 替换为独立审核的获准材料后，重新封存、执行与核验。开发样本不进入留出集 |
| 演示、文档与答辩 | [用户手册](delivery/user_acceptance.md)和[演示视频生成脚本](../apps/api/scripts/record_demo.py)已提供，录屏 69.68 秒，另有 [71.56 秒副本及事实核查](../research/reports/review_demo.md)和[68.88 秒同题对照](../research/reports/public_case_video.md) | 真实实验完成后更新研究报告、项目总结、成果汇编、答辩稿和视频 |
| 软著与竞赛 | 已备[技术说明稿](delivery/software_description.md)、[竞赛简介和讲稿](delivery/competition_brief.md)、[校选与申请底稿](delivery/filing/README.md)及空白复核表 | 计划申请 1 项软著、参加至少 1 项相关竞赛。团队确认、当届要求、实际提交、回执、结果均待办 |

## 研究程序与核查范围

- [问答生成前核查](../research/reports/scoped_qa.md)使用相同的 24 道开发题。进入生成阶段的题从 23 道变为 16 道，另有 2 道直接引用原文、2 道提示冲突、4 道条件不足。其中 m01、m10 有足够证据仍未作答。未执行模型，未计入正式结果。
- [双行业陈述核查](../research/reports/constraint_check.md)固定了 24 道合成题与六法输入。首轮 144 次本机回答全部选择支持，均为 8/24。自适应集齐了 17/18 题的必要资料，逐字核引仍放过 13/16 次错误断言。关图与固定混合只比完整自适应少一题严格命中。另列 72 次事后探查。未测真实平台，不能将范围限定的判断脚本当作应用完整问答。
- [无线鼠标题库](../apps/api/tests/test_mouse_monitor.py)与[产品事实核实](../apps/api/tests/test_degeo_mouse_gates.py)已覆盖手写与跨任务草稿保护、充电器串项、不同型号、DPI 及电池数量，未覆盖全部产品条件。合成例 m09 的保修期冲突已能识别，复杂多段例外仍待人工核实。当前问答与监测不能代替人工核对。

- [选材工作页](../research/reports/mouse_coverage.md)按 4 种三品牌组合复算，13 类字段最多横跨两个品牌。已核查[候选主机](../research/reports/mouse_terms_review.md)与[替代来源](../research/reports/open_mouse_sources.md)，无新增授权。两道草案单列[连接和称重规则复核](../research/reports/mouse_draft_rules.md)。[双人核对](../research/reports/mouse_notes.md)按事实编号并排回收，尚未收到真实笔记。
- [逐条来源核查](../research/reports/mouse_source_audit.md)覆盖 45 条候选事实，保留 M520 等型号差异，未批准全文及改写权。[封存前预检](../research/reports/intake_engineering.md)可只读复算差额，当前资料不符合准入条件。
- [餐饮重复试验](../research/reports/pilot_qa.md)新增 54 次本机模型生成。仅一道开发题在 A 和 D 间确实收到不同的输入，未证明增益。此前 96 条回答的[盲审工具](../research/reports/blind_review.md)已验证，实际人工审核 0 条。
- 规则诊断第三轮同题匹配 28/28，含 11 题拒判。关闭路由仍为 28/28。组合证据为推断同店时需人工核实。

1. [T01/T02 数据准入](../research/reports/data_readiness.md)检查资料许可、哈希、留出和预算。严格检查预计拒绝当前候选集。
2. [T03 BM25](../research/reports/bm25_engineering.md)保留重复原文对照。[T04/T06 证据及逆补丁](../research/reports/patches_engineering.md)分别处理网页缺失、内部故障和证据已足够。[T05 候选导入](../research/reports/candidates_engineering.md)隔离普通改写的诊断输入。
3. [T07 主张归属](../research/reports/attribution_engineering.md)核对引用与支持。[T08 评价](../research/reports/evaluation_engineering.md)及[T09 运行计划](../research/reports/trial_engineering.md)单列有效分母、错误与中断。T10 验证逐条复算。上述程序测试均不构成商业效果或正式实验。

## 2026-12-19 阶段复核记录

早期版本 `7b15f45` 的隔离库回归 607 项通过、5 项外网测试未启用、1 项依赖弃用警告。研究程序 345 项、数据集 25 项通过。四组前端测试及构建通过，静态检查保留 27 条警告，3D 和图表资源仍超过 500 kB。空缓存和使用缓存两轮重建均无源码漂移。正式准入复核依然为零，程序按预期停止，未调用外部平台。

### 此前的里程碑

- [阶段研究与成果汇编](delivery/stage_report.md)区分开发集、公开案例、合成演练、正式留出和平台效果。未将内部调试结果视为结题结论。
- 本机初次后端测试有 3 项依赖旧机器的公牛导出路径，现已可注入真实导出，缺省以明确标记的合成样例测试程序行为。原始导出文件仍未取得。外网爬取曾遇到域名解析及浏览器渲染失败。默认只验可复现的本地站点，外部测试须另行启用。
- 后端在隔离库通过 553 项测试，5 项外网测试未启用，有 1 项 TestClient 依赖弃用提示。另有独立研究测试 319 项通过，含两种屏幕宽度的逐题对照页验证及离线复核表浏览器测试，数据集测试 25 项通过。测试套件有不同入口，避免跨套件累加为独立研究样本。
- [逐句双人复核](../research/reports/claim_blind.md)能从原始试验记录生成独立离线表单，核对位置、证据和第三人裁决。已为 18 条合成练习生成两套空表。无人工回收记录。正式样本仍需独立授权与审核。
- [产品问答引用核查](../apps/api/tests/test_qa_prompt_scope.py)限定为最终提示中实际出现的资料与可见片段，重试缩短材料时同步收紧范围。保留候选、实际提供和可关联资料三个计数。关联本身不能证明语义正确。[营业时段和餐品测试](../apps/api/tests/test_dining_constraints.py)另验日期例外、儿童座椅、跨店和配料信息不足。
- [五例双人复核](../research/reports/public_case_review.md)生成两份独立空表，每人核查 24 条回答、30 处角标。答卷回收、分歧裁决和回放仅用虚构判断测试，无真实标注。另有[两轮同题对照](../research/reports/link_review.md)共 228 条回答、245 处规范角标，去重后每人 131 题，未收到人工判断。两批与 18 条合成练习分别统计。
- 新增 24 次本地调用，原版和候选版的目标角标计数分别为 7/10、8/10，差异来自一条改述回答的标记格式。另四次分别只换文字或只换顺序。详情见[案例报告](../research/reports/public_case_qa.md)。
- [受控回答程序](../research/reports/controlled_run.md)核对来源许可、候选版本、题库封存、审批、回答额度与中断。用 30 道合成开发题核对 90 项检索轨迹，另用 6 道餐饮开发题执行[两轮各 18 次本地生成](../research/reports/local_rehearsal.md)。逐项输入和回答一致。未用虚构授权来通过正式准入，尚无真实留出题的完整运行。
- 前端 4 组 Node 测试和生产构建通过。静态检查无错误，保留 27 条警告。按页面和图表延迟加载后，入口 JavaScript 从约 1,907 kB 减至 495 kB，图表及 3D 视图仍有两个按需加载包超过 500 kB。
- 已在本机临时环境验证 5 个宽度的布局，另在 1440 和 390 像素宽度用页面新增商家、手工确认、检索、逐句核查与撤回、[两期对照与导出](../research/reports/periods_video.md)。离线复算包在独立目录通过 11 项核验。答辩稿仍需在答辩机的 PowerPoint 试播。
- [五例离线快照](../research/reports/public_case_view.md)在两种宽度逐条核对 24 条回答，每种宽度点击 30 个角标，回放 3 次原版排名，未发起外部请求。[新录屏](../research/reports/public_case_video.md)时长 73.16 秒。公开材料的问答回放和受控试验的人工核查分开交付。
- 将复算所需的 122 个文件按 Git 的 CRLF 和 LF 两种格式分别签出，均能通过 8 项鉴别测试和 11 项复算。两次新打包的运行摘要各自绑定输入字节，不能直接跨包替换。比对历史检索源码时只接受整份文件一致的换行符切换，混合换行和其他差异仍拒绝。交付清单逐文件校验实际字节。
- 通过模拟接口响应在 Edge 中逐一检查 12 种问答状态及配料提示、实际提供和已关联资料数量、来源抽屉。1440 与 390 像素宽度均通过。前端模拟和隔离库测试分开执行，未调用外部模型。
- [成果包校验程序](../apps/api/scripts/verify_delivery.py)核对包内清单、内嵌实验包、安装快照、历史实验代码和单独保存的压缩包摘要。完整性不代表研究有效性或第三方认证。

## 复测入口

在仓库根目录使用现有 API 虚拟环境运行以下 PowerShell 命令。测试脚本自动创建仅监听本机的临时 PostgreSQL 实例，使用随机口令，结束后停止并清理。PostgreSQL 工具默认取自 `.local/pgsql/bin`，也可设置 `GEO_TEST_PG_BIN`。脚本禁用业务 .env、向量模型与 OCR，此项验证不能证明真实向量或外部平台质量。

```powershell
& apps/api/.venv/Scripts/python.exe apps/api/scripts/isolated_check.py
$env:GEO_REVIEW_BROWSER = '1'
& apps/api/.venv/Scripts/python.exe -I -m unittest discover -s apps/api/research/tests
Remove-Item Env:GEO_REVIEW_BROWSER
& apps/api/.venv/Scripts/python.exe -I -m unittest discover -s research/tests
& apps/api/.venv/Scripts/python.exe -I -S apps/api/scripts/reproduce_geo.py
& apps/api/.venv/Scripts/python.exe -I apps/api/scripts/benchmark_retrieval.py --replay research/fixtures/retrieval/result_v8.json
& apps/api/.venv/Scripts/python.exe -I -B -S -X utf8 apps/api/scripts/retrieval_support.py research/fixtures/retrieval/result_v8.json
& apps/api/.venv/Scripts/python.exe -I -B -S -X utf8 apps/api/scripts/measure_cases.py
& apps/api/.venv/Scripts/python.exe -I -S -X utf8 apps/api/scripts/package_study.py
& apps/api/.venv/Scripts/python.exe -I -S apps/api/scripts/build_review_sheet.py
& apps/api/.venv/Scripts/python.exe -I -B -S -X utf8 apps/api/scripts/build_mouse_map.py
& apps/api/.venv/Scripts/python.exe -I -B -S -X utf8 apps/api/scripts/build_mouse_map.py --check
npm.cmd --prefix apps/web run test:monitor
npm.cmd --prefix apps/web run test:kg
npm.cmd --prefix apps/web run test:degeo
npm.cmd --prefix apps/web run test:product
npm.cmd --prefix apps/web run lint
npm.cmd --prefix apps/web run build
& apps/api/.venv/Scripts/python.exe -I apps/api/scripts/smoke_web.py
& apps/api/.venv/Scripts/python.exe -I apps/api/scripts/demo_web.py --check
```
