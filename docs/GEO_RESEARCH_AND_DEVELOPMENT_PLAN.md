# 《见引 GEO 智能营销系统——核心算法深化、量化实验与后续研发总体规划》

> **文档定位**：本文件是见引项目后续算法研究、量化实验、工程实施、大创过程管理及论文/软著材料整理的长期技术依据。所有“待测”“研究假设”均不得当作已取得的实验结果；所有未验收任务不得标记为 `DONE`。

## 0. 文档控制信息

| 项目 | 内容 |
|---|---|
| 项目名称 | 见引 GEO Intelligent Marketing（GEO 智能营销系统） |
| 文档版本 | v2.0.2 |
| 创建日期 | 2026-12-14 |
| 最后更新日期 | 2026-12-15 |
| 当前项目版本 | V8.0 固定代码基线；无线鼠标 MVP-T01/T02 文件模式实施 |
| 审查依据分支 | `origin/feature/v8.0`；本地开发分支 `feature/mvp-wireless-mouse` |
| 审查依据 Commit SHA | `6e1143e306a1f7b5710e228c05137adbbb0e1afe`；main 为 `47ad1c4121669855f698374cfadf72256074ca8b` |
| 文档状态 | Draft（待项目组评审） |
| 适用研发阶段 | 获准后的首轮文件模式 MVP、V8.0 验收、V8.1–V10.1 分阶段研发 |
| 核心研发目标 | 交付可审查、可回滚的真实网页副本修改；验证 DE-GEO 是否能减少错误干预；用独立对照量化修改前后差异 |
| 代码范围 | 本地审查：`apps/api/app/diagnosis`、`knowledge`、`retrieval`、`qa`、`monitor`、`apps/web/src` 与 tests/scripts；远程 V8 候选另审 `degeo/experiments`、对应 ORM/API/UI；未来修改范围按任务表单独授权 |
| 诚实边界 | 不把普通聊天 API 冒充联网搜索；无密钥、失败、取消和未完成运行不计入成功样本；未实施实验不填结果 |

## 目录

- [0. 执行范围与阶段边界](#0-执行范围与阶段边界)
- [1. 执行摘要与核心结论](#1-执行摘要与核心结论)
- [2. 当前仓库实际代码审查](#2-当前仓库实际代码审查)
- [3. 现有系统架构与数据流](#3-现有系统架构与数据流)
- [4. 技术债务与可核查问题](#4-技术债务与可核查问题)
- [5. 目标、研究问题与边界](#5-目标研究问题与边界)
- [6. 核心算法深化方案](#6-核心算法深化方案)
- [7. 指标定义与验收契约](#7-指标定义与验收契约)
- [8. 工程实施方案](#8-工程实施方案)
- [9. 网页修改引擎与事实安全](#9-网页修改引擎与事实安全)
- [10. 受控生成式搜索平台与安全边界](#10-受控生成式搜索平台与安全边界)
- [11. 文档和任务维护规则](#11-文档和任务维护规则)
- [12. JianYin-GEO-Bench 数据规范](#12-jiany-in-geo-bench-数据规范)
- [13. 独立基线、对照与消融实验](#13-独立基线对照与消融实验)
- [14. 数据库与 API 演进方案](#14-数据库与-api-演进方案)
- [15. 前端结果呈现规划](#15-前端结果呈现规划)
- [16. 资源、模型与成本预算](#16-资源模型与成本预算)
- [17. 版本路线图与依赖](#17-版本路线图与依赖)
- [18. 正式版本任务卡索引（34 项）](#18-正式版本任务卡索引-34-项)
- [19. 两周首轮 MVP（30 题、90 答）](#19-两周首轮-mvp30-题90-答)
- [20. 风险、验收与失败定位](#20-风险验收与失败定位)
- [21. 结题交付与后续独立研究](#21-结题交付与后续独立研究)
- [22. 下一步开发顺序（仅供另行授权后使用）](#22-下一步开发顺序仅供另行授权后使用)
- [附录 A：全部研发任务总览与完成状态](#附录-a全部研发任务总览与完成状态)
- [附录 B：核心评价指标及数学公式速查表](#附录-b核心评价指标及数学公式速查表)
- [附录 C：现有代码模块与未来改动文件映射表](#附录-c现有代码模块与未来改动文件映射表)
- [附录 D：科研论文与参考资料](#附录-d科研论文与参考资料)
- [附录 E：技术术语及缩写解释](#附录-e技术术语及缩写解释)
- [附录 F：实验结果记录模板](#附录-f实验结果记录模板)
- [附录 G：待确认问题及技术决策记录adr](#附录-g待确认问题及技术决策记录adr)
- [附录 H：研发路线图及里程碑](#附录-h研发路线图及里程碑)
- [附录 I：文档更新日志](#附录-i文档更新日志)
- [附录 J：后续 AI 编程助手使用指南](#附录-j后续-ai-编程助手使用指南)

---

## 0. 执行范围与阶段边界

### 0.1 当前审批边界

2026-12-15 获准执行代码基线统一、MVP-T01 与 MVP-T02，工程目录为 `E:/大创plus/GEO-Intelligent-Marketing-Dev`。原目录完整保留。本轮交付独立文件工具、真实来源候选数据、隔离测试与审计记录。MVP-T03 及后续阶段仍待后续授权。实际回答数为0，预算批准、生成与外部监测开关均关闭。

### 0.1.1 本轮实际交付

- MVP-T01 工具单元测试通过，状态 TESTING。固定 V8 SHA 与开发分支；manifest 工具支持实际数量、稳定数据/配置哈希及未提交工作树文件哈希。真实清单生成与数据校验命令被自动审批拦截，尚待执行。详见 [基线审计](../research/reports/baseline_audit.md)。
- MVP-T02 状态 BLOCKED。无线办公鼠标候选为雷柏、绿联、罗技、双飞燕，最终核心商家选择尚未成立。已保存11个实测产品页的元数据、45条待审原子事实（雷柏31、绿联12、罗技2）、11条同源根、6道开发拟题及6条待审竞争记录。批准目标页、背景页和正式留出题均为0。
- 缺口包括三品牌研究使用许可、完整获准语料、SKU身份与事实人工复核、另外两品牌逐题竞争材料、困难干扰项及独立30题封存。罗技条款核查后停止自动获取。
- 隔离单元测试已通过28项，失败0。真实数据的结构与哈希验证待执行，自动审批提示理由为 Code from External，详见 [执行报告](../research/reports/execution_report.md)。实际生成回答数为0。
- 实现文件为 `apps/api/app/research/{manifest,dataset}.py`、`apps/api/scripts/{prepare_geo_dataset,validate_geo_dataset,seal_geo_holdout}.py`、研究配置、JSONL和独立测试。新增依赖为0。独立评测员使用数据集标注指南准备留出题。


### 0.2 研发阶段分类

| 阶段 | 范围 | 退出条件 | 当前状态 |
|---|---|---|---|
| 首轮 MVP（文件模式） | 3 家同一细分市场直接竞争商家；6–10 个目标页；30–50 个同类竞品/干扰页；30 道留出题及独立开发题（数量封存前登记）；BM25、单一生成模型；A/B/D 每条件一次，共 90 答；编辑提案预登记 12–20 次、硬上限 20 次并另行核算 | 产出可复算的诊断负对照、真实副本补丁、三臂检索/回答记录、失败报告；不作显著性或线上收益声明 | MVP-T01工具测试通过，真实清单待审批执行；MVP-T02因资料前置BLOCKED；后续MVP尚未授权；正式版本任务不构成其前置条件 |
| 第二轮扩展实验 | 100 道留出题、四臂、每题每臂 3 次，共 1,200 答；另计候选编辑、A/A 与固定候选实验 | 依据首轮失败率、人审能力、预算和版本稳定性重新登记后再启动 | 条件性后续，不是首轮目标 |
| 正式版本研发 | V8.0 基线冻结、V8.1 指标与独立方法、V8.2 数据/检索、V8.3 诊断、V9.0 补丁、V9.1 平台、V9.2 反馈、V9.3 真实联网、V10.0 对照/泛化、V10.1 复算交付 | 各版本任务逐项验收；MVP 可先于这些任务的完整完成 | 全部未完成项按任务索引状态管理 |
| 按条件研究 | 学习模型、跨行业泛化、外部官方 API、Schema 影响、商业转化 | 有授权、足量独立标注、明确瓶颈和预注册规格 | 暂不阻塞首轮 |
| 暂缓 | 高保真整站复制、拖拽编辑器、大规模 UI 重做、3D、多智能体/分布式、在线自动发布、无数据训练 | 只有真实需求/性能瓶颈和审批后才重评 | DEFERRED |

### 0.3 三条主线与两类验收

1. **可逆网页副本修改**：明确目标块、依据、修改范围、父版本哈希、逆补丁和人工审查状态。系统只交付副本或导出片段，不直接发布真实网站。
2. **DE-GEO 选择性决策**：区分页面缺口、内部抽取/检索故障、证据不足和不应修改；保留 no-op、补采、内部修复、补证与网页修改等不同动作。
3. **独立量化对照**：诊断有效性和页面收益分开评估。前者看错误干预、错修、漏修、有效修复；后者以留出题的有支持目标页引用为主要页面效果指标。

首轮不做显著性推断。正式研究可按第 10.3、13 章的预注册条件采用簇级方法，但不把首轮工程可行性结果包装为总体性能证明。

---

## 1. 执行摘要与核心结论

### 1.1 项目目标

项目的最终工程问题是：对一项真实、授权的商家网页内容，系统能否指出应改位置、给出可追溯证据、生成范围最小的可回滚修改，并通过独立且可重复的对照记录修改后发生了什么？任何评分、建议数量或任务完成状态都不能替代这一闭环。

近期三条主线是：

1. **网页修改**：基于已授权的页面副本生成事实安全的局部补丁，保留原版、Diff、审批状态和逆补丁。
2. **选择性诊断**：在同一 SKU、限定条件和有效期内联合核验官网正文与结构化知识；仅在足够证据支持时选择网页修改，否则转内部修复、补采、补证、人工复核或不改。
3. **独立验证**：分开评价诊断决策质量与网页版本效果。页面效果的首要指标为留出问题中“目标页被明确引用且该页支持相关主张”的比例；主比较 D−B（DE-GEO 相对普通改写），D−A 用于描述原版到候选版的变化。

### 1.2 当前代码结论

本地工作目录是 v7.2 文档/代码基线，未检测到 `.git`，不能确定当前 HEAD 或工作区状态。远程 `feature/v8.0` 包含 DE-GEO 原型，但不是本地已验收代码；其方法基线存在共享 planner/fused score、少量标签样本、引用语义混淆和未落地网页版本的限制。具体分支、SHA、路径和证据见第 2、3 章。

项目已有可复用资产：官方联网适配器与原始运行记录、问题库和平台状态、知识采集/可信度/新鲜度/冲突、BGE 中文向量和混合检索、QA 证据组装、预算门禁及已有商家工作台。当前价值瓶颈不是再增加页面，而是缺少实际网页副本修改、独立运行基线、真实人工金标和修改后的受控复测。

### 1.3 研究边界与判定原则

- 受控本地检索/生成结果只支持对应语料、检索器、模型和提示条件下的结论；不能外推为千问、豆包或消费端实际排名。
- 外部 API 来源列表、官方域名引用、具体目标页引用、事实正确采纳和主张获得目标页支持是不同事件，分别统计。
- 首轮 MVP 为三商家、30 留出题、A/B/D 各一次、90 个回答，不做显著性推断；原 100 题、四臂、三次重复、1,200 答设计保留为第二轮扩展方案。
- 没有提升、结果不确定或出现退化均可接受；工程验收要求能定位原因并复算，效果胜出不是预设结论。
- 本文不是实施授权。本轮仅修订规划文档；未来实施、实验、数据库迁移、付费调用和真实发布均需各自满足审批边界。

---

## 2. 当前仓库实际代码审查

### 2.1 基线身份与分支判断

本地目录没有 `.git`，因此不能验证当前 HEAD、未提交变化或本地与远端逐字一致。项目文档所述本地基线为 v7.2 / `4f4ca12`，只作为文档声明记录；本地 [main.py:55–60](apps/api/app/main.py#L55-L60) 未挂载 DE-GEO 路由，已核迁移仅到 `019`。远程只读审查显示 `main@47ad1c4121669855f698374cfadf72256074ca8b`，`feature/v8.0@6e1143e306a1f7b5710e228c05137adbbb0e1afe`，当时 V8 分支相对 main 领先 14、落后 0。`cursor/section9-comparability-3050@e65d12e19513ecf68ffa63592224f0f1a21a9b51` 与 V8 分叉，相对 V8 多 1、少 6 个提交。分支头及比较是审查时的远程快照，不代表分支后续状态、已合并或测试通过。

建议后续代码基线选择：把 feature/v8.0 固定 SHA 作为 DE-GEO 候选审查对象；先逐文件比较 comparability 分支相关实现和回归，再选择性移植，不整支覆盖。由于本地没有 V8 工作树，禁止在本地 v7.2 直接新建同名 DE-GEO 目录并宣称完成 V8 任务。静态审查未启动服务、运行测试、连接数据库、迁移、下载模型或调用付费 API；本地 `main.py` 启动与部分测试可能触发状态/迁移副作用，后续需隔离确认。

### 2.2 本地与远程模块审查矩阵

链接标注 L 表示本地 v7.2 文件，R 表示固定 SHA 的远程 feature/v8.0 文件。下表的风险判断不是运行时故障结论。

|模块与当前实现|可复用能力|缺口、风险与后续测试|优先级|
|---|---|---|---|
|L 诊断：[evaluate.py:107–220](apps/api/app/diagnosis/evaluate.py#L107-L220)、[rules.py:3–33](apps/api/app/diagnosis/rules.py#L3-L33)，静态/动态检查和逐项证据|技术项检查、证据存储、现有 UI|动态渲染失败项的不可判定处理可能影响综合分；分别报告可测覆盖和内容问题；测试渲染失败不等于事实缺失|P1|
|L 知识：[passages.py:63–180](apps/api/app/knowledge/passages.py#L63-L180)、[credibility.py:51–131](apps/api/app/knowledge/credibility.py#L51-L131)，清洗、分段、来源及可信度|正文切块、可信度理由、冲突/新鲜度模块|抓取时间不等于事实有效期；跨页同文去重的出处归属和重采删除行为需用不可变快照隔离；补跨 URL、过期价格、OCR 数值误差、跨 SKU 冲突用例|P0|
|L 检索：[retriever.py:23–69](apps/api/app/retrieval/retriever.py#L23-L69)、[ranker.py:24–51](apps/api/app/retrieval/ranker.py#L24-L51)、[hybrid.py:87–228](apps/api/app/retrieval/hybrid.py#L87-L228)|关键词/向量/混合通道、证据对象、BGE CPU ONNX|产品 Keyword 与独立字符串基线不是同一实现；confirmed_only、同域扩展、最多 800 向量候选会改变空间；加 >800 条、无向量、同域多品牌和商家范围用例。现有 `test_hybrid.py` 使用 mock，不能替代真实离线 embedding 验收|P0|
|L QA：[service.py:73–136](apps/api/app/qa/service.py#L73-L136)、[grounding.py:34–51,221–269](apps/api/app/qa/grounding.py#L34-L51)|Context 组装、结构化输出解析、证据引用 ID|实际入模内容可能少于最终核验 hits；文本重合回填和拒答 grounded 不能作显式引用。必须记录实际上下文，只认上下文内有效角标；测同文无角标、未入模 ID、角标错位、拒答与断流|P0|
|L 监测：[extract.py:94–194](apps/api/app/monitor/extract.py#L94-L194)、[metrics.py:57–260](apps/api/app/monitor/metrics.py#L57-L260)、[service.py:130–186](apps/api/app/monitor/service.py#L130-L186)|官方适配器、原始回答、来源、用量、状态、分题型监测|规则抽取存在否定/实体归属风险；不同来源字段不等于引用；重算会重建部分 evidence；同题重复采样的内存聚合覆盖行为需单独校验。已有 `test_monitor_v72.py` 是 adapter/mock 协议测试|P0|
|R DE-GEO：[facts.py:53–168](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/api/app/degeo/facts.py#L53-L168)、[evidence.py:57–329](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/api/app/degeo/evidence.py#L57-L329)、[judge.py](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/api/app/degeo/judge.py)、[retrieve.py](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/api/app/degeo/retrieve.py)|实体/事实门控、同源判断、冲突、有限补查、拒判|单层代表证据无法替代多条件同实体联合满足；需增加跨实体拼接、范围不足、有效期错位测试；已有门控测试不能证明线上有效性|P0|
|R 实验与任务：[runner.py:18–40](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/api/app/degeo/experiments/runner.py#L18-L40)、[baselines.py:35–50](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/api/app/degeo/experiments/baselines.py#L35-L50)、[planner.py:77–184](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/api/app/degeo/planner.py#L77-L184)|任务快照、有限动作、实验入口与回放|方法名不能证明独立性；多个基线复用 planner/fused score；任务完成不代表网页已修改或效果提升；需独立 runner、审计调用链和副本效果记录|P0|
|R 数据与 UI：[models.py:140–675](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/api/app/models.py#L140-L675)、[Research.tsx](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/web/src/degeo/Research.tsx)、[EvaluationPage.tsx](https://github.com/Astraflorae/GEO-Intelligent-Marketing/blob/6e1143e/apps/web/src/pages/EvaluationPage.tsx)|monitor bank version、batch/run、DE-GEO trace 与历史回放|实验写入业务商家空间必须隔离；历史参数和当前参数应分开；L [OptimizePage.tsx:7–49](apps/web/src/pages/OptimizePage.tsx#L7-L49) 明确为模拟界面，不能当真实编辑能力|P1|

### 2.3 已有测试覆盖和明确空缺

已存在诊断、混合检索、监测指标、监测 V7.2、知识可信度与采集等测试；本轮未执行任何测试。测试能覆盖部分纯函数、mock Provider 和预设样例，不能证明独立基线、真实 BGE 行为、平台在线效果、网页修改安全或实际索引隔离。后续优先补：基线禁用 planner 仍可运行；同一候选池排序反转；证据源与引用区分；重复采样乱序/缺侧；页面哈希 A→D→A；旧候选索引块为零；FAQ 事实范围；反例中内部故障不产生网页补丁。

---

## 3. 现有系统架构与数据流

### 3.1 总体架构

```mermaid
flowchart LR
    U[项目成员/商家] --> W[Web 前端]
    W --> API[FastAPI API]
    API --> M[监测服务]
    API --> K[知识库服务]
    API --> R[混合检索]
    API --> Q[问答服务]
    M --> AD[官方 API 适配器]
    AD --> QW[千问联网]
    AD --> DB[豆包官方 web_search]
    M --> EX[版本化回答抽取]
    EX --> MET[指标与配对分析]
    K --> PG[(PostgreSQL + JSONB)]
    R --> PG
    Q --> PG
    M --> PG
    MET --> W
```

### 3.2 监测流程

```mermaid
sequenceDiagram
    participant User as 操作员
    participant API as Monitoring API
    participant Batch as Batch Scheduler
    participant Adapter as Official Adapter
    participant Model as Official Search API
    participant Extract as Extraction
    participant DB as PostgreSQL
    participant Metrics as Metrics

    User->>API: 创建任务/题库/平台
    API->>Batch: 创建 batch 与 runs
    Batch->>Adapter: 传入 prompt 与显式联网配置
    Adapter->>Model: 官方 HTTP API 请求
    Model-->>Adapter: 原文、sources、usage、状态
    Adapter-->>Batch: AdapterResult
    Batch->>Extract: answer + aliases + competitors + citations
    Extract-->>Batch: evidence JSON + scoring_version
    Batch->>DB: 保存原始运行与抽取结果
    User->>API: 请求分析
    API->>Metrics: 仅读取 succeeded runs
    Metrics-->>User: 分母、分项、总分、平台与配对结果
```

### 3.3 监测领域 ER 图

```mermaid
erDiagram
    MERCHANT ||--o{ BRAND_ALIAS : has
    MERCHANT ||--o{ COMPETITOR : tracks
    MERCHANT ||--o{ MONITOR_QUESTION : owns
    MERCHANT ||--o{ MONITOR_BATCH : runs
    MONITOR_EXPERIMENT ||--o{ MONITOR_BATCH : groups
    MONITOR_BATCH ||--o{ MONITOR_RUN : contains
    MONITOR_QUESTION ||--o{ MONITOR_RUN : answers
    MONITOR_BATCH }o--o| MONITORING_TASK : uses

    MERCHANT { uuid id PK string name string site string industry }
    BRAND_ALIAS { uuid id PK uuid merchant_id FK string alias }
    COMPETITOR { uuid id PK uuid merchant_id FK string name int sort_order }
    MONITOR_QUESTION { uuid id PK uuid merchant_id FK uuid task_id FK string question_type string text int version }
    MONITOR_EXPERIMENT { uuid id PK uuid merchant_id FK string name string question_version string model jsonb params }
    MONITOR_BATCH { uuid id PK uuid merchant_id FK uuid experiment_id FK string status int total int done }
    MONITOR_RUN { uuid id PK uuid batch_id FK uuid question_id FK string platform string model boolean web_search string status text answer jsonb evidence }
    MONITORING_TASK { uuid id PK uuid merchant_id FK string task_name string status }
```

### 3.4 研发任务依赖

```mermaid
graph TD
  MVP[MVP-T01..T10 文件探针] --> V81[V8.1 独立方法/测量]
  V80[V8.0 候选验收] --> V81
  V81 --> V82[V8.2 数据/检索]
  V82 --> V83[V8.3 双层决策]
  V83 --> V90[V9.0 可逆补丁]
  MVP --> V91[V9.1 受控引擎]
  V90 --> V91
  V91 --> V92[V9.2 开发集反馈]
  PRE[授权/预算/基线] --> V93[V9.3 联网试点]
  V91 --> V93
  V92 --> V100[V10.0 正式对照]
  V93 -.有证据才纳入.-> V101[V10.1 复算]
  V100 --> V101
```

---

## 4. 技术债务与可核查问题

### 4.1 已确认问题

| 编号 | 问题 | 证据 | 影响 | 处理策略 |
|---|---|---|---|---|
| P-01 | 规则词典识别正负向语义，尚无系统人工金标准 | `monitor/extract.py:10-11,136-152` | 负面语境、否定范围、隐含推荐可能误判 | 建立双人标注集，报告 precision/recall/F1 与 κ |
| P-02 | `cited` 的基础定义是“存在 URL 且品牌被提及”，与真正的因果/语义引用不同 | `extract.py:169-173` | 引用率可能高估 | 分离 URL 出现、品牌-URL 对齐、官方域名、人工引用有效性 |
| P-03 | `official_cite` 依赖 URL 与官方站点匹配，不能证明回答事实来自该 URL | `extract.py:176-192` | 只能称“官方域名引用”，不能称事实归因 | 引入引用片段—主张对齐标注 |
| P-04 | 综合权重固定且暂无经验或专家依据 | `metrics.py:11-28` | 分数解释和跨行业可比性不足 | 预注册权重、专家排序、学习/校准对照 |
| P-05 | 配对比较按问题 ID 或文本配对，但未表达随机化、时间窗和重复采样层级 | `metrics.py:200-216` | 平台差异可能与时间/顺序混淆 | 固定 question_version、随机顺序、重复 run、分层模型 |
| P-06 | 目前 `rank` 同时保留 mention rank 与 recommend rank，但产品/论文必须避免混称 | `extract.py:19-24,185-189` | “排名”表述可能产生错误结论 | API 与报告统一命名 `mention_rank`/`recommend_rank` |
| P-07 | 检索向量存 JSONB、进程内计算余弦相似度 | `apps/api/app/retrieval/__init__.py`、`retrieval/hybrid.py` | 数据规模扩大后延迟与可复现性风险 | 先做性能基线，再决定 pgvector；禁止未经实验直接替换 |
| P-08 | 数据库模型已有 experiment，但实验参数和数据快照契约仍不完整 | `models.py:158-190` | 无法保证未来复跑与审计 | 版本化题库、提示模板、抽取器、数据快照与环境 |
| P-09 | 当前目录无 `.git`，不能现场验证分支、SHA、标签 | 本次仓库检查 | 文档审查依据存在来源限制 | 迁移到真实 Git 工作树后补录 SHA；在本文件保留声明与校验日期 |

### 4.2 不应误判为问题的设计

- 失败、取消、未配置不算“未推荐”是正确的缺失数据处理，而不是漏算。
- 离线普通 LLM 与联网搜索分开统计是必要的实验隔离。
- `semantic_edges` 为零表示当前没有实现对应语义边，不应在可视化中暗示已有发现。
- 无密钥、失败、取消和未配置不计为“未推荐”；离线聊天与联网搜索分开统计；关键词路径保留为独立对照。

### 4.3 远程 V8 原型的 A–F 复核（固定 SHA）

以下均为对 `feature/v8.0@6e1143e306a1f7b5710e228c05137adbbb0e1afe` 的静态代码审查结论，非当前本地代码事实，也未运行其测试。

1. **样本与金标不足**：`degeo/experiments/data/labeled.json` 有 8 条（5 条 synthetic、3 条 `real_labeled`）。三条 real_labeled 记录缺少可复核原始 URL、采集时间、授权和双人标注记录，不足以作为独立金标准；不能据此判断其来源虚假。`live_quality_eval.py` 从待测语料生成启发式标签，只能排错，不能用于自评证明。
2. **方法不独立**：`experiments/runner.py` 的多种方法都经同一 `run_merchant`/planner 流程，部分方法只改预测标签。`baselines.py` 中 keyword、BGE（若可用）、single_layer 读融合分；BGE 缺向量时回退词法。故当前名称不构成独立检索/诊断/动作基线，不能比较其独立动作或费用。
3. **引用和重复采样语义**：抽取逻辑混合回答正文 URL、平台引用和 search sources；品牌出现加任一 URL 可能满足 cited。官方域名判断可能接受 URL 字符串包含品牌别名，不等于备案域精确匹配。按同题同平台聚合时后行覆盖先行发生在内存指标逻辑中，不代表数据库行被删除；配对两侧仍可能各自纳入未配对观察。需要按显式来源/角标、规范 URL、重复序号和配对键重新核验。
4. **优化后效果未落地**：planner 可保存 before，但 `visibility_after`、`geo_uplift` 为 None；任务完成和历史比较不代表网页已改，也不证明改后效果。需要真实网页副本哈希、版本差异、重建索引和新回答样本。
5. **错修代理量不足**：现有 `bad_repair_rate` 主要检查动作行是否缺 evidence ID 或存在 `auto_publish` 等字段，不验证证据是否支持修改、动作是否正确、是否解决需求或是否引入无依据事实。应由盲审补丁和冻结问题集评价，错误干预、错修、漏修、有效修复分别报告。
6. **权重/阈值未经验证**：DE-GEO 和监测中固定权重、阈值、折减属于工程参数，不是统计证据。冻结历史版本，先做开发集敏感性分析与专家排序一致性；不得在测试集调权。

---

## 5. 目标、研究问题与边界

### 5.1 工程目标

交付商家可以核查、采用和撤回的网页修改，并能从原文、证据、补丁、索引、回答与人工判定复算结果。先回答网页是否真的需要改；如果问题来自内部抽取、检索或采集，就修内部环节或拒判，不把内部故障包装成官网缺口。

### 5.2 四个研究问题

| 研究问题 | 可否证假设 | 对象与否定条件 |
|---|---|---|
| RQ1 测量 | 带显式引用 ID、实体归属及主张支持标注的事件定义，比现有规则减少引用误判 | 盲标回答；若精度未升或不可判比例明显增加，则保留人工复核 |
| RQ2 诊断 | 官网正文和结构化知识双层溯源，在相同决策覆盖率下减少不应网页干预，同时不增加漏修 | 人工应改/不应改案例及内部故障负对照；若优势仅来自全拒绝则不支持假设 |
| RQ3 修复 | 同证据和成本上限下，原子需求驱动的最小局部修改比普通改写减少错误新增事实并完成更多可验证修复 | 冻结保护事实与补丁盲审；仅减少修改但没有解决需求不算成功 |
| RQ4 复测 | 在预先固定的受控检索/生成环境中，D 相对 B 提高留出问题的有支持目标页引用率 | A/B/D 同页替换语料实验；不将受控结果外推为官方联网或商业转化因果 |

### 5.3 研究边界

本轮不做大规模文献检索、全文研读或论文创新性论证。仅在数学定义、实验设计依据、核心算法实现或理论边界不清时进行针对性核查。论文研究保留为独立后续阶段，不阻塞首轮工程闭环。

本项目不实施消费端登录/验证码绕过、反检测、伪造引用、垃圾内容、批量操纵排名或未经批准的付费实验。GEO 指真实、准确、可追溯信息的内容组织与生成式搜索可见性测量，不保证任何平台排名或商业转化。

---

## 6. 核心算法深化方案

### 6.1 品牌提及与推荐抽取器

#### 6.1.1 输入输出

输入：`answer_text`、商家别名集合 `A`、竞品集合 `C`、引用载荷 `U`、商家官网域名 `D`、抽取器版本 `v`。

输出：每个实体的 `{role, mention_span, mention_rank, recommend_span, recommend_rank, polarity, citation_relation}`，以及运行级聚合字段。

目标不是把所有语言现象都交给 LLM，而是建立可解释的级联：

1. 别名规范化、最长匹配、重叠消解与 ASCII 边界检查。
2. 句子/段落范围切分。
3. 否定范围识别；正向词只在未被否定时生效。
4. 推荐触发词、比较句、列表结构和位次抽取。
5. 引用 URL 归一化、官方域名判定、引用片段关联。
6. 输出原始 span 与规则命中原因，供人工复核。

#### 6.1.2 形式化定义

设回答为 token 序列 $x=(x_1,\dots,x_n)$，品牌别名匹配集合为 $M_A$，竞品集合为 $M_C$。对实体 $e$ 的提及事件定义为：

$$
I_m(e)=\mathbb{1}[\exists (s,t,e)\in M_A\cup M_C]
$$

句内极性不是简单的关键词存在，而应考虑否定范围 $N(s,t)$：

$$
I_+(e)=\mathbb{1}[\exists p\in P,\ p\in scope(e)\land p\notin N(e)]
$$

推荐位次仅在明确正向推荐事件集合 $R^+$ 上排序：

$$
r_+(e)=1+\sum_{e'\ne e}\mathbb{1}[\text{position}(e')<\text{position}(e)\land I_+(e')=1]
$$

官方域名命中定义为：

$$
I_{official}(e)=\mathbb{1}[\exists u\in U: domain(u)\in D_{official}(e)]
$$

这一定义只能说明官方域名出现，不能单独证明主张被该页面支持。

#### 6.1.3 伪代码

```python

def extract_v2(answer, aliases, competitors, citations, official_domains):
    spans = longest_non_overlapping_matches(answer, aliases + competitors)
    clauses = split_into_clauses(answer)
    events = []
    for span in spans:
        clause = nearest_clause(span, clauses)
        neg_scope = detect_negation_scope(clause)
        positive_triggers = find_positive_triggers(clause)
        negative_triggers = find_negative_triggers(clause)
        polarity = "negative" if overlaps(negative_triggers, span) else (
            "positive" if positive_triggers and not overlaps(neg_scope, span) else "neutral"
        )
        events.append(make_event(span, clause, polarity, citations, official_domains))
    positive = sorted([e for e in events if e.polarity == "positive"], key=lambda e: e.position)
    assign_recommend_ranks(positive)
    return {"events": events, "version": "v8.1-extractor"}
```

验收必须同时保留 v7.1 规则输出，才能做回归和消融；不允许直接替换旧分数。

### 6.2 引用有效性与证据对齐

引用分三级：

- **L1 URL presence**：回答或 API source 中存在 URL。
- **L2 entity-domain alignment**：URL 属于品牌官方域名或可解释来源域名。
- **L3 claim-evidence alignment**：URL 对应页面片段支持回答中的具体主张，由人工或可靠的离线判定确认。

报告不得把 L1/L2 称为“事实被引用”。L3 的标注数据至少包含 `claim_text`、`source_url`、`support_level`（支持/部分支持/不支持/无法判断）和证据 span。

### 6.3 可见性评分校准

当前评分为：

$$
S_{current}=100(0.25M+0.30R+0.20F+0.15O+0.10G)
$$

其中 $M$ 为提及率、$R$ 为推荐率、$F$ 为首位推荐率、$O$ 为官方域名引用率、$G=1-C_R$ 为竞品推荐空隙；无目标提及时 $G$ 不提供免费分数。

校准阶段同时保存三种分数：

1. `current_score`：兼容历史报告的固定公式。
2. `expert_score`：基于标注维度排序的专家/项目组权重。
3. `calibrated_score`：仅在数据量和预注册规则满足后，使用单调模型或分层模型校准；不能直接用结果集反复调权。

建议首先做敏感性分析：对每一权重施加 $\pm10\%$ 变化，检查商家排序的 Kendall $\tau_b$、分数相关性和等级稳定性，而不是马上训练黑盒。

### 6.4 混合检索与证据质量

候选证据 $d$ 的研究型排序可以表示为：

$$
Score(d,q)=\alpha S_{lex}+\beta S_{dense}+\gamma S_{cred}+\delta S_{fresh}+\epsilon S_{coverage}-\zeta S_{conflict}
$$

参数必须记录于实验 `params`，并通过关键词基线、稠密检索、可信度、冲突惩罚和自适应 top-k 的逐项消融验证。若没有可靠 embedding 模型或向量版本，`S_dense` 不得与其他实验混称。

证据质量指标：

- `evidence_precision`：人工认可的支持证据数 / 返回证据数。
- `claim_support_rate`：有充分支持的回答主张数 / 可核验主张数。
- `citation_completeness`：应引用主张中带有效证据的比例。
- `conflict_exposure_rate`：回答暴露未解决冲突的比例。
- `retrieval_recall_at_k`：人工相关证据在前 k 条中的比例。

### 6.5 原子需求、实体绑定与证据矩阵

将问题拆成主体绑定的原子约束，而不是只分配一个意图标签。每个原子包含 `entity_var, attribute, operator, normalized_value, unit, qualifier, valid_at, required, source_span`。显式要求 AND/OR 关系；型号尚未指定时把 SKU 作为待输出变量，禁止把不同型号的证据拼成一个满足项。数值、单位、上下界、否定与时点优先由规则解析；歧义输出 `unknown` 并转人工确认。

每个候选实体 e、需求 j 保存官网正文 S、结构化知识 K、实际检索 R、实际入模 H 四组证据。证据边包含文档版本、URL、块/字符区间、来源根、审核状态、声明时间、有效期、数值单位和 `supports | contradicts | irrelevant | unknown`。同页正文与其抽取记录合并到同一来源根，不能当作两份独立证据。

$$
b_{ej}=\mathbf{1}[\text{entity match}\land\text{valid at }t\land\text{sufficient support}\land\text{no unresolved conflict}],\quad C(e,q)=\frac{\sum_{j=1}^{m}w_j b_{ej}}{\sum_{j=1}^{m}w_j},\quad S(e,q)=\prod_{j\in J_{AND}}b_{ej}.
$$

`C` 是需求覆盖的描述量，不是发布概率；任何必须条件未满足时 `S=0`。OR 组内取任一有效满足，整组只计一次。系统逐实体计算并展示缺失槽，不能逐槽跨 SKU 取最大值。对于“价格不超过 50 元”必须验证同一 SKU、数值、币种、边界和有效期；缺失有效日期不等于当前仍有效。

```json
{
  "query": "适合宿舍、带独立开关且价格不超过50元的插排有哪些？",
  "atoms": [
    {"id":"a1","entity":"sku?","attribute":"category","op":"eq","value":"插排","required":true},
    {"id":"a2","entity":"sku?","attribute":"usage","op":"supports","value":"宿舍","required":true},
    {"id":"a3","entity":"sku?","attribute":"switch","op":"eq","value":"独立","required":true},
    {"id":"a4","entity":"sku?","attribute":"price","op":"le","value":50,"unit":"CNY","valid_at":"query_time","required":true}
  ],
  "evidence": [{"atom_id":"a3","entity_id":"sku-X","layer":"site","source_root":"doc-1","span":[20,34],"relation":"supports","validity":"current"}],
  "decision": {"coverage":0.5,"unmet":["a2","a4"],"state":"insufficient","action":"request_evidence","web_patch_allowed":false}
}
```

### 6.6 诊断标签、证据状态与动作分离

诊断采用可共存多标签，并另存首要可观测阻塞；证据状态和动作不能混为一个类别。

| 类别 | 所属层 | 判定条件与处置 |
|---|---|---|
| `insufficient_crawl_scope` / `crawl_gap` | 观测范围/诊断 | 授权或采集范围不足；只能补采/请求授权，不推断整站没有事实 |
| `extract_gap` | 诊断 | 页面原文在范围内支持事实，但结构知识缺失或抽取错；内部修复，不改网页 |
| `retrieve_gap` | 诊断 | 已有有效证据未进入候选或上下文；修索引、排序或截断，不能称官网收益 |
| `site_scope_gap` / legacy `missing_site` | 诊断 | 仅当限定页面范围内核验无事实、且有已审一方证据允许补入，才能起草网页补丁 |
| `partial_coverage` | 证据状态/诊断 | 复合需求部分满足，记录缺失原子 |
| `conflicting_evidence`、`stale_evidence`、`entity_mismatch` | 证据状态 | 可并存；冲突、过期或主体不符时禁止无条件生成 |
| `covered` | 证据状态 | 指本地指定范围内已有充分证据；不代表外部 AI 应当引用 |
| `unknown` / `abstain` | 原因状态/动作 | unknown 是原因未识别；abstain 是策略拒绝明确动作；不得编码为“没有事实” |
| `unsupported_claim` | 输出违规 | 候选新增或改变的主张缺少支持或被反驳；阻断审核通过/导出 |

本地 KB 无记录不能证明官网或外部引擎不知道；已采页面无事实不能证明整个网站无事实；AI 未推荐不能证明某个网页因素导致。竞品证据只用于差距线索，不进入目标商家的可用事实白名单。

### 6.7 动作选择和反馈边界

动作按确定性安全约束优先级路由：范围不足→补采/授权；官网支持而 KB 漏失→内部修复；存在冲突/过期/实体歧义→补证或人工复核；网页缺口且存在可公开有效的一方依据→局部补事实/FAQ/结构整理；表达充分→不改。只有页面内容确有问题且补丁事实可追溯时才允许网页修改。

反馈阶段（V9.2）限定开发集、每页至多 2 轮、每轮至多 3 个候选；保留 no-op。先用事实支持、保护事实、编辑范围、费用作为硬门，再对有效目标引用、需求覆盖、内容改动、成本和时延做 Pareto 筛选。测试集不参与候选选择。停止条件：无安全候选、无新增证据、候选被支配、超预算、保护题退化或达到轮数上限。无实测数据不引入强化学习。

---

## 7. 指标定义与验收契约

### 7.1 实验原则

- 所有实验写入 `experiment`、`batch`、`run` 的版本信息，原始回答不覆盖。
- 预先冻结问题版本、别名版本、适配器版本、模型版本、抽取器版本和时间窗口。
- 先做小样本 dry run 检查状态和字段，再做正式实验；付费实验须另行批准。
- 正式研究报告点估计、有效样本、成功率、预登记的区间/检验、效应量、缺失原因和成本；首轮 MVP 只报告描述差、配对/缺侧数、逐商家方向与失败案例，不做显著性推断。
- 对多个指标/多平台比较，预先指定主要终点，其余标为探索性分析。
- 任何线上结果都不能直接证明官网内容改动的因果效果，除非有随机化或稳健准实验设计。

### 7.2 数据集规范

数据集拆分：

| 集合 | 用途 | 是否允许调规则 |
|---|---|---|
| `dev` | 调试抽取与解析 | 允许，必须记录变更 |
| `calibration` | 阈值和权重校准 | 允许有限调参，不得报告最终结果 |
| `test` | 最终一次性评估 | 禁止查看标签调参 |
| `stress` | 长答案、否定、竞品、中文/英文边界 | 仅稳健性 |

每条样本最少包含：

```json
{
  "sample_id": "q001-run003",
  "question_id": "uuid",
  "question_version": "v8.1-qbank-001",
  "platform": "qwen-web-search",
  "model_version": "provider-reported-model",
  "web_search": true,
  "answer_hash": "sha256:...",
  "answer_text": "原始回答，不在公开论文数据包中泄露密钥",
  "brand_alias_version": "alias-2026-12-14",
  "extractor_version": "v7.1-explicit-recommend",
  "human_labels": {
    "mention": null,
    "positive_recommend": null,
    "first_recommend": null,
    "negative": null,
    "valid_citation": null
  }
}
```

### 7.3 实验 E1：抽取器准确性

| 字段 | 设计 |
|---|---|
| 编号 | `V8.1-E01` |
| 假设 | H1/H2 |
| 自变量 | 抽取版本：v7.1、v8.1 规则增强、可选辅助模型（若批准） |
| 因变量 | mention/positive/negative/first/citation 的 precision、recall、F1、macro-F1 |
| 数据 | `dev`/`calibration`/`test` 分层标注集 |
| 统计 | bootstrap 95% CI；类别不平衡时报告 PR-AUC；两系统同样本用配对 bootstrap |
| 基线 | 当前 `extract_answer` |
| 通过标准 | 预注册：关键标签 test macro-F1 达到项目组设定阈值且无关键类别回归；阈值须在实验开始前填入 ADR |
| 状态 | TODO |

### 7.4 实验 E2：平台成对差异

固定同一 `question_id`，对千问与豆包随机化调用顺序，在同一时间窗口运行至少两次重复。主要终点预先选择 `mention_rate` 或 `official_cite_rate`，而不是事后挑最高差异。

建议模型：

$$
logit(p_{ij})=\beta_0+\beta_1 Platform_i+u_{merchant}+u_{question}+u_{time}
$$

若样本不足，使用按问题分层的 McNemar 检验或 paired bootstrap，并明确限制。报告 `paired_n`、两侧失败率和搜索执行率。

### 7.5 实验 E3：检索消融

至少包含：关键词基线、关键词 + 正文、混合检索、混合 + 可信度、混合 + 冲突、新旧 adaptive top-k。固定回答生成器和问题集，避免同时改检索与提示模板。主要指标为 `claim_support_rate`、`citation_completeness`、`retrieval_recall@k`、延迟和成本。

### 7.6 实验 E4：评分权重敏感性

在不改变原始事件标签的情况下，比较当前权重、等权重、专家权重和敏感性区间。报告商家排序的 Kendall $\tau_b$、Spearman $\rho$、等级变更比例和专家判断的一致性。若不同权重产生完全不同排序，系统应显示“权重敏感”，而不是选择一个看起来更好的版本。

### 7.7 实验 E5：采集并发与成本

使用 `bench_crawl_v72.py` 等现有脚本，固定页面集合、网络环境和并发上限，比较 serial、1、2、4、8。主要终点：成功率、P50/P95 延迟、错误类型、单位成功页面成本。不得把本地 mock 结果写成真实搜索质量结果。

### 7.8 统计报告模板

每次正式实验至少报告：

```text
experiment_id:
objective:
pre_registered_primary_metric:
question_version:
merchant_sampling:
platform/model:
run_window_utc:
requested_n / succeeded_n / failed_n / unconfigured_n / cancelled_n:
baseline_definition:
treatment_definition:
point_estimate:
95% CI:
effect_size:
statistical_test:
multiple_comparison_policy:
cost_and_latency:
limitations:
raw_export_path_or_hash:
reviewer:
```

### 7.9 核心指标定义、分母与解释边界

无线鼠标首轮补充目标专用契约。Target Hit@5 为预登记目标规范页在去重后的前5页中出现时取1，否则取0。Target MRR@10 为目标页在去重后的前10页中首次出现位次 r 的倒数，未出现取0。按预登记题集求均值，同时报告总题数、有效单元、技术失败及缺失原因。相同逻辑页的多段先聚合再计位次，其他相关竞品页命中仅计相关性指标。规范URL必须保留决定SKU的参数。零分母返回null。本轮仅定义输入输出契约，检索和指标执行安排于后续MVP任务。

统一输出 `metric_id, scoring_version, scope_hash, numerator, denominator, estimate, missing_by_reason, data_hash`。有分母且事件未发生才记 0；零分母、字段不支持和不可判记 `null` 并给原因。显式无引用/拒答/无命中是有效零，不得因效果差而剔除。所有比例并列显示有效数、计划数、失败类别和可判率。

| 指标 | 数学定义 | 数据、无效样本与边界 | 自动/人工校准 | 可支持结论 |
|---|---|---|---|---|
| Crawl Coverage | 成功且可读页面数 / 独立预列授权可采页面数 | 未知网站全集时只称清单覆盖；失败页保留 | URL 状态自动化，空壳/重定向人工抽核 | 仅采集覆盖，不证明外部可见 |
| Extraction P/R/F1 | 一对一匹配实体、属性、值、条件、时间的 TP；P=TP/(TP+FP), R=TP/(TP+FN), F1=2PR/(P+R) | 人工原文 span 和标准元组；重复预测计 FP | 双标、仲裁、分层混淆矩阵 | 诊断质量，不是网页收益 |
| Recall@K / Precision@K / Hit@K | Recall=相关候选命中数/相关证据总数；Precision=命中数/K；Hit=至少命中一条相关证据的题数/有相关证据的题数 | K 空位计未命中；相关池未穷举注明 pooled | 汇集各法候选并补标；页级与段级分开 | 受控检索性能 |
| MRR@10 / nDCG@K | MRR=题均 1/首个相关排名；nDCG=DCG/IDCG，DCG=Σ(2^rel−1)/log₂(i+1) | 无相关证据题按预定可回答规则处理；稳定排序并列键 | 双标分级和候选池审查 | 受控排序质量 |
| Answer Accuracy / Faithfulness | 正确回答/可答题；充分受上下文支持的可核验原子主张/全部可核验主张 | 拒答按题型单列；拒答不能自动判 grounded | 盲审事实与实际入模 context | 不推出平台曝光 |
| Brand Mention / Recommendation / First Recommendation | 含实体提及回答/有效回答；明确正向建议回答/有效自然推荐题；目标为首个正向推荐实体的回答/有效自然推荐题 | 不把提及、赞美、问句回显当推荐；品牌直问单独分层 | 规则候选+双标 span；否定、转折、同名复核 | 只描述对应回答样本 |
| Official Source / Official Citation | 来源列表命中备案域回答数/来源可观测回答；显式引用映射备案域回答数/引用可观测回答 | URL 字符串含别名不算；source presence 不等于 citation | canonical URL、角标/映射人工抽核 | 官方站被列来源/引用，非主张支持 |
| Target Page Citation Rate | 显式引用精确映射本次指定版本目标页的回答数/有效回答数 | 仅同域不算；外部版本不可验证时标版本未知 | 角标/来源映射对账 | 目标页引用率，不能替代支持率 |
| Supported Target Citation Rate | 有效回答中至少存在一项目标页显式引用，且目标页充分支持对应相关主张的回答数 / 有效回答数 | 未知支持按“未证实成功”计主分析，并报告未知率及上下界 | 盲标引用—主张—页版本三元关系 | 受控页面主终点；外部仅版本可复核时报告 |
| Fact Adoption Rate | 正确采纳的预登记原子事实机会数 / 全部适用题×事实机会数 | 固定事实机会分母，不以回答是否提及筛分；正确值必须含实体/单位/限定 | 数值规则+人工事实判定 | 受控正确采纳；不能证明唯一来源 |
| Wrong Repair / Missed Repair | (不应改却实质干预、错实体/动作、无依据新增、损伤保护事实的并集数)/全部实质干预数；应改案例中未实施可接受有效修复数/应改案例数 | 每案例并集只计一次；无改善无伤害单列为无效修复 | 双盲补丁标注和仲裁 | 诊断/动作质量，不是曝光收益 |
| Unsupported Claim Rate | 补丁中无有效支持或被反驳的新/改主张数 / 所有新/改可核验主张数 | 无法核验阻断通过；回答侧另算，不能混用 | 逐主张对同实体证据 span | 事实安全 |
| Content Modification Ratio | 规范化可见文本编辑距离 / 两版本较长可见文本长度 | 双空为 null；另报改块数；schema 与可见文本分别计 | 确定性 diff，人工查结构/限定保留 | 修改量/成本约束，不是质量 |
| Resource Record（首轮合并项） | 记录每案例输入/输出 token、可核费用、端到端毫秒 P50/P95 | 费用未知标 unknown；含失败/被拒候选成本；不把缓存重用伪装为新调用 | provider usage/账单对照、时钟测量 | 成本与延迟描述 |
| Uplift | 绝对差=100(p₁−p₀) 个百分点；相对差=100(p₁−p₀)/p₀（p₀=0 时 null） | 匹配同题、页面、语料和模型版本；首轮只列配对差与逐商家差，不做显著性推断 | 独立复算 | 受控差异；非线上因果 |

**首轮 MVP 十项指标口径**：Hit@5、MRR@10、Target Page Citation Rate、Supported Target Citation Rate、Fact Adoption Rate、Wrong Repair Rate、Missed Repair Rate、Unsupported Claim Rate、Content Modification Ratio、资源记录（Token/可核费用及 P50/P95）。同时必须给分母、失败、配对有效数、商家差和匿名案例；不另造加权总分。

---

## 8. 工程实施方案

### 8.1 实验可复现性契约

每个实验必须可由一个 JSON manifest 重建：

```json
{
  "experiment_id": "V8.1-E01-20261214",
  "code_revision": "待补真实GitSHA",
  "question_version": "v8.1-qbank-001",
  "alias_version": "alias-2026-12-14",
  "extractor_version": "v8.1-extractor",
  "metric_version": "v8.1-metrics",
  "platforms": ["qwen-web-search", "doubao-web-search"],
  "model_versions": {},
  "params": {},
  "sampling_seed": 0,
  "created_at_utc": "待填",
  "status": "planned"
}
```

### 8.2 推荐模块边界

- `monitor/extract.py`：纯函数抽取；不读数据库、不调用网络。
- `monitor/metrics.py`：纯统计聚合；输入运行快照，输出带版本的指标。
- `monitor/annotation.py`（规划）：标注 schema、导入导出和一致性计算。
- `monitor/experiments.py`（规划）：manifest 校验、冻结、复制与状态转换。
- `monitor/statistics.py`（规划）：bootstrap、McNemar、混合效应模型接口；不直接决定业务阈值。
- `retrieval/evidence_builder.py`：证据组装；保留来源 ID 与段落 ID。
- `knowledge/credibility.py`：可信度规则；每个分数必须带 reasons。
- `scripts/`：离线实验入口；脚本参数显式化，不依赖当前目录隐式文件。

### 8.3 数据库演进原则

当前模型已具备 `monitor_experiments`、`monitor_batches`、`monitor_runs` 和 JSONB 原始证据字段。未来若新增表，必须：

1. 只使用加法迁移，禁止 wipe 和破坏性重命名。
2. 为 `question_version`、`extractor_version`、`metric_version`、数据快照 hash 和人工标注版本提供明确字段或 manifest。
3. 保留历史运行的旧解释，不用新规则回写覆盖旧分数。
4. 为公开导出做脱敏：去除密钥、请求头、个人信息和未授权原文。

### 8.4 API 与前端要求

- 分析 API 必须同时返回 `valid_n`、`total`、`failed_n`、`incomplete_n`、`success_rate`。
- 展示中将“提及”“正向推荐”“首位推荐”“引用”“官方域名引用”分卡，不用“排名”统称。
- 所有综合分显示 `scoring_version` 和公式说明。
- 配对分析显示 `paired_n`，没有成对样本时显示“不可比较”，不显示 0% 差异。
- 调试页面可查看单次原文、证据 JSON、判定版本和状态，敏感值脱敏。

---

## 9. 网页修改引擎与事实安全

### 9.1 最小可行数据结构

首选“结构化内容块作为事实修改对象、受限 DOM Patch 作为交付物”。Markdown 便于阅读但会丢失 DOM/表格定位；整页 HTML patch 差异过大；裸 CSS selector 易被模板变化破坏。文件模式保存原始 HTML（若有）、渲染可见文本、块路径、相邻锚点、块 hash 与页面父 hash。无法访问源 HTML 时输出明确标记的内容片段和接入说明，不声称可覆盖线上模板。

每个候选包含：`proposal_id, parent_hash, target_page, block_id, old_hash, op, before, after, reason, atomic_claim_ids, evidence_spans, protected_claims, risk, edit_ratio, inverse_patch, review_status`。仅允许 `replace_text / insert_after / reorder` 等白名单局部操作；锚点非唯一或父 hash 漂移时阻断，不模糊套用。提交同一 patch 两次不得重复插入。

### 9.2 首轮策略

首轮实际尝试限于三类：

1. **Fact completion**：以有效的一方证据补齐页面明确缺失的原子事实，保留单位、范围、适用条件和日期。
2. **FAQ generation**：从开发问题簇抽象常见问法，答案仅由批准事实组成，不复制留出题，不虚构用户经历。
3. **Content restructuring**：将已有但难定位的内容移到正确型号/需求下，重排标题、段落、列表或参数表，不改变事实语义。

实体消歧和证据增强是以上策略的共同硬约束，不作为额外生成臂；缺少主体、单位、日期或出处时先补证/送审。Schema.org JSON-LD 只有在解析校验、可见内容一致性检查和检索消费路径验证后，才单独立项做研究，不纳入首轮成功承诺。

### 9.3 核验与回滚

候选重新解析可见文本，逐条核对新增/改变主张的实体、限定、时点和来源 span；检查保护事实、链接/邻块未意外丢失、旧版 hash 不变、逆补丁恢复原 hash。只输出审核包、差异和回退片段，由获授权人员决定后续使用；不直接修改真实网站。

禁止编造价格、性能、资质、评价、检测数据、荣誉或引用；禁止竞品事实跨商家使用、隐藏文本、关键词堆砌、误导性 schema 和未经授权发布。无法证实时转补证/人工任务，不能以“引用率”放宽真实性门槛。

---

## 10. 受控生成式搜索平台与安全边界

### 10.1 文件模式的最小受控环境

```mermaid
flowchart LR
  M[只读 manifest/题库] --> C[版本化语料副本]
  C --> Q[问题处理]
  Q --> R[BM25/后续可选检索]
  R --> K[候选与页级去重]
  K --> X[固定上下文预算]
  X --> L[无状态单模型回答]
  L --> A[显式引用解析]
  A --> E[盲评与十项指标]
```

对每个目标页 d 和每个 arm 建独立逻辑视图：固定背景语料 + d 的一个版本。背景含其它两家竞争商家、同类竞品及困难干扰页，删除 d 的规范链接、镜像和重复项。不能把 A 与 D 的目标页同时放入一个索引；每次修改后重建相关索引/文档统计并写明清单 hash。不得目标置顶、品牌过滤、提示词透露目标、读取 KB gold 或跨臂共享会话。按块检索后按页聚合，确定性去重和稳定并列键；清洗无文本也保留失败记录。

每题记录六级过程：可读/入索引、候选池/Top-K、重排保留（首轮恒等）、实际入模文本、显式引用、事实采纳/推荐。固定候选子实验仅用于机制诊断，按原版自然命中题预先筛定，再保持候选顺序/背景和预算，仅替换目标内容；它不替代端到端样本。引用只能来自实际入模且被显式标记的文档 ID；文本相似或 URL 列表不自动补引。

### 10.2 实验可复现与运行控制

manifest 固定 code revision、dataset/corpus/document/question/optimization/model/embedding/retrieval/prompt/scoring 版本、分块、候选深度、上下文上限、温度/seed 支持状态、臂、重复、授权、预算和网络开关。保留原始候选分数、重排、实际上下文、回答、引用映射、usage、耗时、失败原因、重试父记录。索引缓存键包含有序文档版本、清洗/切块、embedding 与检索参数；回答缓存另含题文、模型、提示、臂、重复和时间窗。新重复不得复用旧回答，历史回放不算新观测。

首轮文件模式不做分布式任务队列；只有正式产品化后再做原子租约、幂等、断点恢复、暂停/取消、超时未知账单人工核账。每次请求前先验证项目总预算和单批预算，失败按预定规则处理，不因失败差评而重复替换。

### 10.3 真实联网 GEO 试点（未来另行授权）

先取得商家明确的可改页、禁止项、回退人、发布时点和数据保留许可；匹配未修改的同类页面，随机化可行时在匹配组内随机先改页。冻结自然问法和品牌事实题、UTC 时间、地区、平台/返回模型、是否执行联网搜索、来源、原生角标、费用及异常。分别记录页面已发布、公开可访问、被第三方索引、平台返回该 URL、平台出现新版独有事实；这些状态不能合并成“已收录”。

低成本可行性设计可为 1 对页面、每页 4 道自然题+1道品牌题、2平台、上线前两波及上线后三波，每波一次，共 100 次请求；只用于执行率/方差/流程描述，先重新核算预算。正式研究规模由独立商家/页面簇、最小有意义差、基线和簇相关模拟决定。单次独立配对二元结果可用 McNemar；重复回答先聚合或用簇方法；配对簇 bootstrap/置换需保留簇内观测；DiD 需无提前效应、对照未污染、无差别同期干预。线上平台漂移、收录未知和失败都保留。官方 API 观察不能与受控本地实验或真实消费者转化混为同一收益声明。

### 10.4 数据、API 使用与科研诚信

只保存经许可且完成任务所需的内容；个人信息、密钥、请求头和内部链接脱敏。只用官方接口和已批准预算；未配置不派发。所有失败、不可判与未收录样本留在审计中；重新计分另存新版本，不能覆盖旧结果或将模拟数据伪装成观测。

---

## 11. 文档和任务维护规则

- 任何实现/数据/公式变化都要更新版本日期、任务状态、证据和 Changelog。
- 任务 ID 稳定且不复用；未达验收条件不标 DONE。
- 新正式实验先冻结假设、主终点、基线、排除/失败规则和停止条件。
- 源码路径、行号或分支发生变化时重新核查，不把历史快照当现状。
- 只对任务授权范围进行改动；本文的计划不构成代码、迁移、付费或发布授权。

---

---

## 12. JianYin-GEO-Bench 数据规范

### 12.1 分阶段规模

| 阶段 | 规模建议 | 用途与边界 |
|---|---|---|
| 首轮 MVP | 3 家同一细分市场直接竞争商家；6–10 目标页；30–50 去重后同类竞品/干扰页；独立开发题（数量在封存前登记）+30 道留出题 | 工程可行性、错误发现；同一商家每题需有另外两家各至少一页可竞争材料；不做显著性推断 |
| 第二轮初版 | 2 个行业、约 10 商家、≥100 有效页、约 200 题、200 缺口样本、30 改页案例、200 条回答 | 初版基准和试验扩展；首轮看过材料只进开发集 |
| 后期扩展 | 5 行业、30–50 商家、500–1000 页、约 1000 题、1000–2000 缺口样本、100–300 改页案例 | 依据误差和功效扩展；为整行业留出，数量不足先缩比较项 |

同业商家按同一细分市场、产品可替代、需求重叠、官网资料充分且研究使用许可筛选。每题的另两家需存在有竞争性的同类页面，同时加入近似但条件不符的困难干扰项。封存前记录“需求原子—候选页”覆盖矩阵；不按检索命中筛题、不强插目标或竞品。缺材料先补语料或排除该题并记录理由。

### 12.2 Schema 与标注

JSONL 分离 `document`、`case`、`gold`、`answer_label`、`patch_label`、`prediction`。每条记录包括来源类型（verified_real/unverified_legacy/synthetic/fault_injected）、许可 ID、时间、规范 URL、版本 hash、分割、题族、实体、原子事实、证据 span、支持关系、允许/禁止动作和标注来源。模型草拟不等于人工 gold；测试 gold 与 fault 标签对运行器和算法不可见。

双人独立标注，先标原文事实和证据，再盲标动作/补丁/回答，保留原始两份标签、分歧与仲裁理由。名义标签报告 Cohen κ 或多标注者 α；有序支持等级用加权 κ；span 另报 span F1 和原始一致率。系数不可定义时报 NA，不填 0。拆分按商家、页面近重复、题族、模板和语义近邻成组，避免同义题/镜像网页跨集；报告协议 Q（同页未见题）、M（未见品牌探索）、I（未见行业，样本足时）。未经许可原文不分发，仅保留可复算许可范围内的摘要/hash。

---

## 13. 独立基线、对照与消融实验

### 13.1 方法隔离契约

每个方法从只读 `CaseInput(question, corpus_version, permitted_evidence, budget, as_of)` 独立运行，输出 hits、decision、action、patch、trace、usage、failure_reason。共享范围仅限冻结输入、分词器/模型文件（版本固定）、事实安全底线和最终盲评器。严禁方法读取其他方法结果、gold、完整 DE-GEO 中间判定。无能力返回 `NA`，不能沿用 DE-GEO 输出或耗时。

独立性验收：关掉 planner 后 Keyword/BM25 仍能运行；无向量时 BGE 标 unavailable 且 BM25 排序不变；构造字面重合与语义相关反转样例；改变隐藏 gold 不得改变输入哈希/轨迹/预测；方法顺序置换不改变输出。

### 13.2 检索基线

| 方法 | 定义 | 公平性控制 |
|---|---|---|
| Keyword | 现有产品路径；另保留相同段落集合的纯词项覆盖实现 | 不把产品排序器称纯字符串基线 |
| BM25 | 文件模式首轮唯一检索器；固定中文字符 n-gram/英文数值型号分词 | 同一页级聚合、相同候选池、参数只在开发集选 |
| BGE Dense | 当前 BAAI/bge-small-zh-v1.5 FastEmbed CPU ONNX，归一化精确余弦 | 不做词法融合、不静默回退；失效标 unavailable |
| Current Hybrid | 历史多通道、可信度/意图等融合逻辑 | 单独报告通道、商家范围与截断上限 |
| Hybrid + Reranker | 在固定初排 top-20 上对 query/doc 联合打分 | 仅当前 20 命中质量有瓶颈时试 Cross-Encoder；测 CPU P95、内存和 Recall/排序收益，达不到门槛不引入 |
| Hybrid + Intent + Sufficiency | 槽位引导有限补查并判充分性 | 与相同调用次数的无缺口补查对照，分离算法收益与多调用收益 |

BGE 用于短文本语义召回，不保证细粒度数值、型号、时间边界；具体误差需实测。当前模型先保留，只有 BM25 漏召回而 dense 稳定补充时才评估替换。无需先上 pgvector/FAISS；首轮语料规模用内存 BM25 和文件快照。

### 13.3 研究实验矩阵

- **Study-A 检索**：A1–A6 比较固定快照上的 Recall@5、Hit@5、MRR@10、nDCG、成本/延迟；结论只限该语料和检索器。
- **Study-B 诊断**：官网单层词法、官网单层稠密、双层独立阈值、同材料普通 LLM、冻结 V8 原法、改进法。真实应改/不应改与内部故障注入均纳入；主报告同覆盖度下错误干预、有效修复、漏修、WRR、动作正确与拒判。
- **Study-C 页面效果**：Original、普通 LLM 改写、通用 GEO、独立 diagnose-then-repair、DE-GEO。首轮缩为 A/B/D。唯一主要干预是目标页内容版本；主终点为留出题 Supported Target Citation Rate，D−B 为主，D−A 为描述变化。
- **Study-D 消融**：去官网层、去 KB 层、去意图、去原子事实、去充分性、去竞品线索、去反馈；事实约束关闭只允许隔离副本的违规率研究，不得导出/发布。
- **Study-E 泛化**：未见问题、品牌、行业、生成模型、检索器、同义问法、长尾和同名干扰；因素逐一替换，样本不足则标待测。

每项均须登记假设、输入、预算、单一主终点、控制变量、失效条件、可支持和不可支持结论。首轮没有显著性推断，不以同题重复伪增独立样本数；正式研究按第 10.3 章的授权/可比性条件和预注册规则选统计方法。

---

## 14. 数据库与 API 演进方案

### 14.1 现状与原则

远程 V8 的 MonitorBankVersion、MonitorQuestion、MonitorExperiment/Batch/Run/HistoryLink 可复用题库与观测历史；知识模型保存商家库、抓取页、条目、段落和 QA 来源；DE-GEO Job 聚合 Run/Task，Task 状态可变，不能当网页历史。当前 CrawledPage 摘要/hash、PagePassage 去重内容不能重建原始 HTML。业务模型不宜兼任不可变研究快照。

首轮使用本地只读快照、JSONL、manifest 和结果目录，不加表、不迁移。多人协作或长期审计获另行批准后，才在同一 PostgreSQL 实例用独立 `research` schema/角色，研究角色只读业务数据；授权导入复制脱敏快照，业务 ID 只作来源引用，不跨 schema cascade。

### 14.2 长期逻辑 ER 与表

```mermaid
erDiagram
  DATASET_VERSION ||--o{ STUDY : freezes
  DOCUMENT_VERSION ||--o{ PROPOSAL : base_candidate
  PROPOSAL ||--o{ CHANGE_EVENT : tracks
  STUDY ||--o{ ARM : defines
  ARM ||--o{ STUDY_CASE : schedules
  STUDY_CASE ||--o{ ATTEMPT : records
  ATTEMPT ||--o{ SCORE : evaluates
  STUDY ||--o{ COMPARISON : summarizes
  DATASET_VERSION ||--o{ ANNOTATION : contains
```

| 逻辑表 | 关键字段/约束 |
|---|---|
| dataset_version | dataset/version 唯一；manifest、split、许可、as_of、hash |
| document_version | logical_page/version、canonical URL、parent、raw/text/DOM hash、captured_at、origin |
| annotation | 数据版本、subject、标注员、轮次、schema、payload；仲裁追加不覆盖 |
| proposal/change_event | base/candidate、patch、风险、证据、审查、导出/发布/回滚事件序号唯一 |
| study/arm/case/attempt | 固化环境、臂、页题单元、pair_key、租约、尝试编号、usage、失败与费用 |
| score/comparison | attempt/metric/scoring_version 唯一；比较规格和输入 hash 固定 |

默认外键 RESTRICT、费用定点数；先不拆过多主张/引用表，JSONB 索引需有实测查询需求。迁移前核实 alembic head，新增迁移只加法；隔离副本演练、核对行数/hash/读写兼容。不得清库解决问题。失败则关闭新接口、回到文件模式，保留新增研究数据，不执行未经批准的降级。

### 14.3 后续 API 契约（非本轮实现）

前缀建议 `/api/research`。关键端点：`POST /datasets/freeze` 冻结 manifest；`POST /annotations` 追加标注；`POST /proposals` 生成候选；`GET /proposals/{id}` 回放；`POST /proposals/{id}/review` 审核；`GET /proposals/{id}/export` 仅导出已审补丁；`POST /studies/estimate` 估算单元/费用；`POST /studies` 冻结实验；`POST /studies/{id}/commands` 暂停/恢复/取消；`GET /cases/{id}/replay` 只读回放；`POST /studies/{id}/comparisons` 复算报告。幂等写需主体/范围/Idempotency-Key；异体重复返回 409。403/404/409/422/429 分别表达权限、实体、状态/hash、证据/版本、预算错误。任何真实 API/写站行为需单独权限和批准；首轮不接 API。

---

## 15. 前端结果呈现规划

保持现有品牌与工作台，不重做视觉系统。后续分商家模式（行动、证据、责任人、审批和回滚）与科研模式（盲码、配置、分母、失败、配对、区间、逐案回放）。优化工作室显示原页/候选/Diff/锚点/依据/保护事实/审核状态/导出包；效果中心将受控实验、官方联网观察和业务转化分区。样本不足、无配对、未配置、零分母不可显示为“0%收益”。不使用示意数据冒充结果。当前 OptimizePage 模拟状态应保留为明确演示，真实功能另立任务。

---

## 16. 资源、模型与成本预算

保持 Python/FastAPI/PostgreSQL/React/TypeScript 和现有 CPU BGE。首轮不引入 pgvector、FAISS、Elasticsearch、Redis、Celery、MLflow、LangChain/LangGraph 或独立向量库；先用文件、JSONL、单进程脚本与内存 BM25。Cross-Encoder 仅在候选召回充分但排序差经标注证实后进入可选实验；不为“先进”而训练模型。

成本参数化：若输入/输出百万 token 单价为 p/q，工具调用价为 s，输入输出 token 为 I/O，工具调用数 w，则估计 `I*p/1e6 + O*q/1e6 + w*s`；缓存、重试、平台账单另计，执行前核验供应商当日官方 SKU/地区价格。未知费用不发请求。

| 负载 | 回答数 | 假设输入/输出 | 参数化调用费用 | 备注 |
|---|---:|---:|---|---|
| 首轮正式 MVP | 90 | 若每答 2,000/300 token，则 0.18/0.027M | `0.18p + 0.027q` | 预登记 12–20 次（硬上限 20 次）页面编辑另算；BM25 零 API 成本 |
| MVP 技术预试 | 最多 20–30 | 同一 token 假设 | 按实际 usage | 优先用本地/已批准模型；费用与正式预算分账 |
| 第二轮旧规模 | 1,200 | 2.4/0.36M | `2.4p + 0.36q` | 另加最多 60 次候选编辑，非首轮 |
| 1000题×4臂×3次 | 12,000 | 24/3.6M | `24p + 3.6q` | 不含重试/编辑 |

实际 Token、延迟、存储、GPU/磁盘和收费价均待测，不做虚构报价。首轮仅记录每案例实际 token、费用可得性和 P50/P95；达到预算上限立即停派。

---

## 17. 版本路线图与依赖

```mermaid
flowchart LR
  MVP[MVP-T01..T10 文件探针] --> V81[V8.1 指标与独立方法]
  V80[V8.0 固定候选验收] --> V81
  MVP --> V83[V8.3 选择性决策]
  V81 --> V82[V8.2 数据与检索评估]
  V82 --> V83
  V83 --> V90[V9.0 可逆补丁]
  MVP --> V91[V9.1 受控平台产品化]
  V90 --> V91
  V91 --> V92[V9.2 开发集反馈]
  PRE[授权/前测] --> V93[V9.3 联网试点]
  V91 --> V93
  V92 --> V100[V10.0 对照/消融/泛化]
  V93 -.适用证据.-> V101[V10.1 复算与结题]
  V100 --> V101
```

MVP 文件模式仅需自己的 10 个工作包，不等待 V8.2/V8.3/V9.0/V9.1 完成；只复用现存纯函数或锁定 V8 源码，若不可获得则明确称简化探针。正式版不反向成为首轮前置。建议按阶段而非固定日期排期：首轮两周方案见第 19 章；后续版本总工作量、人员与等待授权另行估算。

---

## 18. 正式版本任务卡索引（34 项）

下列任务均为未来工作，初始状态 TODO；`READY` 不代表外部授权。验收记录包含变更范围、代码/数据哈希、测试结果、异常与复核人。旧编号保持唯一；不得把同一任务的部分完成记为 DONE。

| ID | 优先级/依赖 | 目标、文件与输入输出 | 验收/风险 | 估算 |
|---|---|---|---|---:|
| V8.0-T01 | P0/无 | 固定三棵候选 SHA；核对 models、迁移、monitor/comparability、degeo、EvaluationPage；输出差异清单 | 三头 SHA、迁移头与相关文件差异可追溯；不明来源 BLOCKED | 1d |
| V8.0-T02 | P0/T01 | 锁 V8 planner/labels/tests 和 8 条历史输入输出 | 5 synthetic/3 legacy 分列；隔离回放可复算才称历史复现 | 2d |
| V8.1-T01 | P0/V8.0-T01 | 新 `research/manifest.py`；版本、预算、题库输入→不可变 manifest/hash | 缺版本、异题同哈希、未知价付费执行阻断；同配置稳定 hash | 2d |
| V8.1-T02 | P0/T01 | `research/labels.py` 与标注手册；回答/主张/引用协议→双标数据 | 30 开发例双标、争议有裁决；许可缺失用夹具 | 3d |
| V8.1-T03 | P0/T02 | `tests/test_attribution.py`、误差报告；盲标→逐类 P/R/F1 | support 与区间都报；测试标签封存 | 2d |
| V8.1-T04 | P0/T03 | `monitor/attribution.py`，改 extract/dashscope/service/metrics 版本桥 | 至少 12 类正反例；旧分数语义可回放，低精度逐条人工 | 4d |
| V8.1-T05 | P0/T01 | `monitor/pairing.py`，修 metrics/comparability 导出；题库/重复→配对记录 | 2题×2平台×3次生成6对；缺侧单列、乱序不变 | 3d |
| V8.1-T06 | P0/T03,T05 | `research/statistics.py`；冻结轨迹→区间/缺失报告 | 手算零分母、全成功/失败、反向差；少簇不显示确认性推断 | 3d |
| V8.1-T07 | P2/T06，DEFERRED | 权重敏感性脚本；旧分数/专家排序→Kendall τ-b 和等级变化 | 无专家标签不拟合；只用开发/校准数据 | 2d |
| V8.1-T08 | P1/T04,T06 | monitor API、前端 monitoring types/EvaluationPage | 空样本、零事件、来源与引用、历史与配对区分 | 3d |
| V8.1-T09 | P0/T01,V8.0-T02 | `research/registry.py`,`retrievers.py`；独立方法协议 | Keyword 不触发 planner；BGE 不回退；扰动/禁用测试通过 | 4d |
| V8.1-T10 | P0/T01 | `research/corpus.py`,`scripts/geo_probe.py`；快照→单页替换索引 | A/A 稳定，A/B 无旧块残留，绝不强插目标 | 2d |
| V8.2-T01 | P0/V8.1-T02 | `research/dataset.py`,`labels.py`；授权快照→数据卡/出处标签 | 许可、hash、split 覆盖100%；已知近重复跨集为0 | 4d |
| V8.2-T02 | P0/T01,V8.1-T09,T06 | 扩 retrievers/geo_study、检索测试；相关集→A1–A6轨迹 | 每臂可运行或明确 NA；手算 Hit/Recall 和第801条检查 | 5d |
| V8.2-T03 | P1/T01,T02 | credibility/freshness 研究适配；定时快照→分层质量报告 | 固定 as_of；同源不虚增；未知有效期保留 | 3d |
| V8.2-T04 | P2/V8.0-T01，DEFERRED | `bench_crawl_v72.py` 固定夹具→并发成本表 | 串行、1/2/4/8 重复测成功率和 P95；无瓶颈不排期 | 2d |
| V8.3-T01 | P0/V8.2-T01 | `degeo/atoms.py`；复合问题→原子 AND/OR/单位/否定约束 | ≥20手例；同实体绑定，歧义转 review | 3d |
| V8.3-T02 | P0/T01,V8.2-T02 | `degeo/support.py` 接 facts/evidence/retrieve | 初查+最多2轮；同源/过期/冲突/范围不足不得无条件改 | 4d |
| V8.3-T03 | P0/T02,V8.1-T06 | `degeo/policy.py` 接 actions/tasks；证据矩阵→动作/拒判 | 内部故障导致网页修改为0；错修、漏修分别统计 | 3d |
| V8.3-T04 | P1/T02 | `degeo/opportunities.py`；授权竞品→差距线索 | 每条有出处；竞品事实进入目标白名单为0 | 2d |
| V9.0-T01 | P1，V10.0-T02后交付 | 沿用编号交付复算/材料导出 | 每个数字有 study/hash/许可；第三方可复算 | 6d |
| V9.0-T02 | P0/V8.1-T08 | 沿用告警/审计/脱敏职责并接候选审批、预算边界 | 无权限、过期父哈希、越额、缺证拒绝；不得直接发布 | 5d |
| V9.0-T03 | P0/V8.3-T03 | `optimization/blocks.py`,`patch.py`；快照→唯一锚点可逆 patch | 至少10夹具页 round-trip hash一致；重复/漂移拒绝 | 4d |
| V9.0-T04 | P0/T03 | `strategies.py`,`verify.py`；证据和缺口→局部候选/核验包 | 三首发策略正反例；所有新增事实有证据；受保护事实保留 | 5d |
| V9.1-T01 | P0/V8.1-T10,V9.0-T04 | `research/engine.py`,`citations.py`；A/B/D页面版本→六阶段日志 | 每页每臂一版本；背景hash一致；入模外ID不计引用 | 4d |
| V9.1-T02 | P0/T01,V9.0-T02 | 研究 models/repository/ledger/routes 与迁移（单独批准） | 重启、幂等、暂停、取消、未知计费测试；一次成功最多采纳一次 | 4d |
| V9.1-T03 | P0/T02,V8.1-T06 | statistics/exports、实验中心/效果页 | 文件/DB对拍≤1e-6；回放不新建观测 | 4d |
| V9.2-T01 | P1/V9.1-T03 | `optimization/feedback.py`；开发反馈→Pareto候选 | 两轮×三候选上限；违规/超预算/无提升回到安全原版 | 4d |
| V9.2-T02 | P1/T01 | geo_study/工作室；单轮、多抽样、反馈对照 | 预算匹配、测试集访问0、淘汰理由可回放 | 3d |
| V9.3-T01 | P1/V8.1-T04,T05及商家/预算批准，BLOCKED | `research/field.py`、confirmation；授权→前测/匹配对照 | 授权、时间窗、版本、预算齐全；前测完成才干预 | 3d |
| V9.3-T02 | P1/T01及发布授权，BLOCKED | field/statistics/EvaluationPage；外部观察→分阶段报告 | 新观察不复用旧回答；收录不明和平台漂移单列 | 4d |
| V10.0-T01 | P2/V8.3-T03及样本门槛，DEFERRED | `research/learning.py`；仲裁标签→缺口/动作模型卡 | 按商家留出、校准、回退达标才灰度；样本不足不训练 | 4d |
| V10.0-T02 | P0/V9.1-T03；迭代臂还依赖V9.2-T02 | 独立测试→Study A–E对照/消融/泛化报告 | 零泄漏、主终点冻结、逐簇和失败全报 | 8d |
| V10.1-T01 | P0/V10.0-T02,V9.0-T01 | exports/Research/结题材料；封存数据→离线复算包 | 非开发者离线复算，所有数字追溯100%；未过撤下主张 | 4d |

版本任务的功能、输入输出、文件边界、完整测试、回滚及演示要求见本表与第 8、14、20 章；实施前需在对应版本任务卡补齐负责人、实际人力和审批记录。上表估算不含采集授权、人审、外部等待和实验 API 费用。

---

## 19. 两周首轮 MVP（30 题、90 答）

### 19.1 研究问题与设计

先验证两件不同的事：

- **诊断有效性**：同一内容上制造“KB 丢条/检索隐藏”等内部故障，并加入人工应改和不应改案例，检验 DE-GEO 是否避免把内部问题改到官网，同时不漏掉可修复问题。输出过度干预、wrong repair、missed repair、有效修复和拒判分布。
- **页面效果可行性**：锁定同语料、BM25、同一生成模型、相同提示/预算，只替换目标页版本，比较 A 原版、B 普通改写、D 简化 DE-GEO。主终点是留出题的 Supported Target Citation Rate；D−B 为主要页面比较，D−A 为前后描述。首轮只报告描述差、逐商家方向和案例，不作显著性推断。

### 19.2 样本与筛选

选择同一行业/细分市场的 3 家直接竞争商家。每家需有可替代产品、需求重叠、足量可追溯官网资料和研究使用许可。目标页共 6–10 页；背景语料为 30–50 个去重后的同类竞品和干扰页面，避免不同商家之间没有内容竞争而使检索过易。封存 30 道留出题，每商家 10 道；评测员先确认每题在另两家都各有至少一页合理竞争材料，并配置条件近似但不满足的困难干扰项。记录原子需求—候选页覆盖矩阵；缺口先补语料或在解封前按理由剔除，不能按检索结果筛题、强插目标或竞品。另有独立开发题供提案和调试，测试题不向改写者开放。

### 19.3 条件、运行量与资源

| 臂 | 定义 |
|---|---|
| A | 原始页面版本，按同一清洗/分块索引 |
| B | 一次普通 LLM 改写，同一已审事实包和编辑范围，不提供诊断结果 |
| D | 简化 DE-GEO：原子需求、官网/已审 KB 同源折叠、内部问题分流，只对有一方有效证据的可修缺口做一次局部编辑；其余 no-op/补采/内部修复/拒判 |

只用 BM25，单生成模型，A/B/D 每条件一次，30×3=90 个回答；检索可确定性跑 30×3 个语料视图，不计生成回答。预登记 12–20 次页面编辑/提案（硬上限 20 次）另列成本上限，不将每个提案默认视为一次付费调用。模型、事实、提示、输出限制、分块、top-k、角标规则、预算须在封存前冻结。首轮无 C 臂；原先 100 题×4臂×3次=1200答保留为第二轮。

费用公式按实际 usage：若 90 答平均输入 I、输出 O token，百万 token 输入/输出单价 p/q，费用约 `90*I*p/1e6 + 90*O*q/1e6`，另加预登记 12–20 次（硬上限 20 次）编辑和重试。未核价或无审批则只做本地检索/手工副本，生成指标填未运行。费用预算与回答调用分别登记。

### 19.4 MVP-T01 至 MVP-T10（独立工作包）

| ID | 目标/输入输出 | 文件/方法 | 验收条件 | 可映射正式任务 |
|---|---|---|---|---|
| MVP-T01 | 锁实际可用代码基线、方法说明、manifest/hash | 文件模式 `manifest.json`；记录本地 v7.2 或固定 V8 SHA | 同规格配置 hash稳定，方法身份和限制写清 | V8.0-T01/T02、V8.1-T01；不要求先完成V8 |
| MVP-T02 | 筛选3家竞争商家、6–10页、30–50背景页、独立开发题/30留出题 | 授权清单、JSONL、URL canonical/hash；评测员独立保管留出题 | 题题覆盖另外两商家竞争页+困难干扰；许可、快照和排除理由齐全 | V8.2-T01；MVP独立完成，不等待完整数据集 |
| MVP-T03 | 建立可独立 BM25 与按页替换索引 | 建议 `apps/api/scripts/geo_probe.py`、独立 `research/corpus.py/retrievers.py` | A/A排序一致；目标不可自然召回时保持 miss；一视图只有一个目标版本 | V8.1-T09/T10、V9.1-T01；复用仅限纯函数 |
| MVP-T04 | 原子约束与动作分流 | 小型规则表/JSON，不要求写入 `degeo`；记录不改、内部修复、补资料、补事实、FAQ/结构整理、拒判 | SKU不串用；单位/边界/否定不确定则拒判；内部故障网页干预为0 | V8.3-T01/T02/T03；正式功能和覆盖仍缺 |
| MVP-T05 | 生成 B/D 候选和保留 A | 文件脚本+批准模型适配器；同事实、同调用预算 | B不读诊断；D仅基于已审一方证据；记录拒绝与模型输出 | V9.0-T04；MVP一轮局部生成，不实现正式策略全套 |
| MVP-T06 | 目标块定位、差异和逆补丁 | 结构化块 + 唯一锚点/hash，副本操作 | 父hash漂移/重复定位阻断；逆补丁还原hash；保护事实不丢 | V9.0-T03/T04；无DB/UI |
| MVP-T07 | 解析回答归属与支持 | 保存实际入模文档及显式匿名角标，离线解映射 | URL来源≠引用；未入模ID/纯文本相似不计引用；逐主张标支持 | V8.1-T02/T04、V9.1-T01；精度不足人工逐条审 |
| MVP-T08 | 计算十项指标和必要分母/失败/配对/商家差 | JSON/CSV汇总脚本，手算小例 | 零分母 null；无效失败原因完整；主终点及诊断指标分开 | V8.1-T06/V9.1-T03；不做显著性推断 |
| MVP-T09 | 执行封存后的90回答与30题三臂对照 | 单模型、BM25、无会话、匿名版本，随机交错请求次序 | 预定单元对账、索引背景hash一致、预算未超；失败不替换差评 | V9.1-T01/T02；不建任务队列/API |
| MVP-T10 | 独立复算和失败定位报告 | `results.jsonl`、逐商家表、案例/成本/失败摘要 | 从快照→patch→index→answer→label可复算；结论允许负向/不确定 | V9.1-T03、V10.1-T01；首轮不做推断统计 |

文件模式仅用获准的只读快照、JSONL、manifest 与本地结果目录，不新增数据库表/API/前端工作台、不迁移、不训练、不分布式派发。正式版本映射只说明可复用内容与缺口，不形成反向依赖。

### 19.5 两周安排

| 日 | MVP 工作包 | 当日交付/并行事项 |
|---:|---|---|
| 1 | MVP-T01 | 固定候选代码身份、许可边界、主终点和预算空值处理 |
| 2 | MVP-T02 | 三商家候选筛选，评测员开始独立拟题 |
| 3 | MVP-T02 | 目标页清单、背景候选与授权/来源记录；题族隔离 |
| 4 | MVP-T03 | 页面快照、canonical、去重、BM25手算例 |
| 5 | MVP-T03 | A/A、单页替换、无强插/无旧块残留检查 |
| 6 | MVP-T07 | 中性引用 ID 协议、开发回答双标、修订歧义手册 |
| 7 | MVP-T04 | 原子需求、内部故障负对照、动作分流检查 |
| 8 | MVP-T05/T06 | 在授权副本准备预登记 12–20 次（硬上限 20 次）编辑/候选，做 Diff 和回退验收 |
| 9 | MVP-T05/T07 | 开发集三臂流程预试；解析角标与实际入模映射 |
| 10 | MVP-T02/T08 | 留出题封存、manifest/配置/缺失规则/预算锁定，解盲密钥独立保管 |
| 11 | MVP-T03/T09 | 只检查封存与背景一致，再跑首批回答；异常先停派 |
| 12 | MVP-T09 | 完成剩余已批准单元；盲标并记录失败/费用 |
| 13 | MVP-T08 | 仲裁标签、指标手算对拍、逐商家差和案例复核 |
| 14 | MVP-T10 | 第二人离线复算、失败报告、决定继续/改方向/停止 |

题库制备（第2–5日）与开发标注手册（第6–9日）可并行；封存配置前不得使用测试题优化。若人员或许可不足，缩小单元并标可行性研究，不虚构补齐；90答都须分别有三臂结果或明确失败原因。

### 19.6 结果表和失败诊断

| 臂 | 有效题/页/商家 | Hit@5 | MRR@10 | 目标页引用率 | 有支持目标页引用率 | 事实采纳率 | Wrong/Missed Repair | Unsupported Claim | 修改比 | Token/费用/P50/P95 |
|---|---|---|---|---|---|---|---|---|---|---|
| A 原文 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 不适用 | 不适用 | 0 | 待测 |
| B 普通改写 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 |
| D DE-GEO | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 | 待测 |

另列 D−A 和 D−B 的逐题配对数、缺侧数、逐商家方向和匿名例子，不填显著性。Hit 上升而有支持引用不升，查入模截断/角标解析；引用上升而采纳不升，查主张—来源支持；D−B为负，查拒判率、实际上下文、修改范围与事实风险，若负效应稳定就简化或停止策略，不用测试集调参。

---

## 20. 风险、验收与失败处理

A/A 不一致、旧版本索引残留、目标被强插、候选身份泄漏或实际上下文不可复原时，相关单元无效并停止扩展。未支持事实、实体错配、限定/单位丢失、授权撤销或预算超限时，阻断导出/派发；记录原始尝试，不能覆盖失败。技术验收与效果胜出分开：完整可复算但无提升是有效工程结果，不可写成算法有效。

正式研究若需统计推断：独立二元配对可用 exact McNemar；重复/页面/商家聚类用配对簇 bootstrap；只有随机分配或可交换时做簇级置换；DiD 需审查前趋势、对照污染和同期干预。MVP不使用以上推断，最多描述配对差和逐商家方向。样本量以小试估 p0、配对不一致率、簇相关、有效率和预登记最小有意义差后模拟；不能用同题重复替代独立商家/页面簇。

---

## 21. 结题交付与后续独立研究

中期可演示：消费者问题→证据定位→不应修改反例→一个可逆网页副本补丁→匿名检索/引用回放。三个月最低目标依团队资源调整为：独立检索基线、人工应改/不应改集、内部故障负对照、受控主实验和复算包。消融、真实联网、泛化或模型训练没有完成时必须明确标待测/延期。

论文和更大范围创新性评估保留为独立阶段，不纳入首轮 MVP 前置或验收。软著/结题材料仅依据实际交付版本、许可和可复算数据整理；无再分发许可时不公开原文。不得将开源方案/第三方 API 称为独创，不将受控引擎结果说成消费端或商业效果。

---

## 22. 下一步开发顺序（仅供另行授权后使用）

如果后续收到明确开发授权，第一步是确认完整 Git 工作树与目标 V8 SHA；随后先做 MVP-T01/T02，确保三家同业竞争商家、授权语料和逐题候选竞争覆盖，再做 MVP-T03 的 BM25/A-A。并行准备 MVP-T07 的引用标注规则。仅当内部故障负对照通过、候选补丁能回滚且预算已核后，才进入回答生成。该顺序不要求完成 V8.1–V10.1，也不自动授权任何付费 API、数据库迁移或真实发布。

---

# 附录 A：全部研发任务总览与完成状态

本附录为唯一任务索引。状态体系：TODO、READY、IN_PROGRESS、BLOCKED、TESTING、DONE、DEFERRED。MVP-T01工具单元测试通过，真实清单待审批执行，状态TESTING，MVP-T02为BLOCKED，其余状态按表设置，V9.3 两项因授权/预算 BLOCKED，V10.0-T01 因样本前置 DEFERRED。未获授权、样本/许可/预算前置未满足的工作不能标 READY。正式版本共 34 项，首轮文件模式另有 MVP-T01 至 MVP-T10；两套编号命名空间独立。

| 编号 | 任务名称 | 状态 | 优先级 | 依赖 | 估算 |
|---|---|---|---|---|---:|
| V8.0-T01 | 固定源码身份与分支差异清单 | TODO | P0 | 无 | 1d |
| V8.0-T02 | 冻结 DE-GEO 历史输入输出 | TODO | P0 | T01 | 2d |
| V8.1-T01 | 实验 manifest 与版本冻结 | TODO | P0 | V8.0-T01 | 2d |
| V8.1-T02 | 回答/主张/引用双标协议 | TODO | P0 | T01 | 3d |
| V8.1-T03 | 抽取器金标准与一致性报告 | TODO | P0 | T02 | 2d |
| V8.1-T04 | 校准否定、引用和实体归属 | TODO | P0 | T03 | 4d |
| V8.1-T05 | 题库分层与重复配对 | TODO | P0 | T01 | 3d |
| V8.1-T06 | 统计/缺失/配对报告 | TODO | P0 | T03,T05 | 3d |
| V8.1-T07 | 权重敏感性分析 | TODO | P2 | T06 | 2d |
| V8.1-T08 | 监测指标 API 与解释视图 | TODO | P1 | T04,T06 | 3d |
| V8.1-T09 | 方法 registry 与独立基线 | TODO | P0 | T01,V8.0-T02 | 4d |
| V8.1-T10 | 文件语料快照与 BM25 探针 | TODO | P0 | T01 | 2d |
| V8.2-T01 | 研究数据集、许可和标注版本 | TODO | P0 | V8.1-T02 | 4d |
| V8.2-T02 | 独立检索与消融评估 | TODO | P0 | T01,V8.1-T09,T06 | 5d |
| V8.2-T03 | 可信度/新鲜度/冲突评估 | TODO | P1 | T01,T02 | 3d |
| V8.2-T04 | 采集并发成本边界（条件性） | TODO | P2 | 无 | 2d |
| V8.3-T01 | 原子事实与约束树 | TODO | P0 | V8.2-T01 | 3d |
| V8.3-T02 | 双层证据矩阵与有界补查 | TODO | P0 | T01,V8.2-T02 | 4d |
| V8.3-T03 | 选择性动作与错修/漏修评价 | TODO | P0 | T02,V8.1-T06 | 3d |
| V8.3-T04 | 授权竞品差距线索 | TODO | P1 | T02 | 2d |
| V9.0-T01 | 研究复算包/软著材料 | TODO | P1 | V10.0-T02 | 6d |
| V9.0-T02 | 审计、脱敏、预算/审批门禁 | TODO | P0 | V8.1-T08 | 5d |
| V9.0-T03 | 唯一锚点、可逆网页补丁 | TODO | P0 | V8.3-T03 | 4d |
| V9.0-T04 | 事实安全的生成策略与核验包 | TODO | P0 | T03 | 5d |
| V9.1-T01 | 单页替换的受控检索/生成引擎 | TODO | P0 | V8.1-T10,V9.0-T04 | 4d |
| V9.1-T02 | 研究单元账本与持久化/幂等 | TODO | P0 | T01,V9.0-T02 | 4d |
| V9.1-T03 | 回放、盲评、比较和导出 | TODO | P0 | T02,V8.1-T06 | 4d |
| V9.2-T01 | 开发集候选 Pareto 筛选 | TODO | P1 | V9.1-T03 | 4d |
| V9.2-T02 | 等预算反馈/多抽样对照 | TODO | P1 | T01 | 3d |
| V9.3-T01 | 授权商家匹配与前测 | BLOCKED | P1 | V8.1-T04/T05、商家/预算批准 | 3d |
| V9.3-T02 | 发布/收录事件与联网复测 | BLOCKED | P1 | T01、V9.1-T03、单独发布许可 | 4d |
| V10.0-T01 | 满足门槛后的轻量学习模型 | DEFERRED | P2 | V8.3-T03、样本门槛 | 4d |
| V10.0-T02 | 独立对照、消融与泛化报告 | TODO | P0 | V9.1-T03；反馈臂另依赖V9.2-T02 | 8d |
| V10.1-T01 | 离线复算及结题封存 | TODO | P0 | V10.0-T02,V9.0-T01 | 4d |

| MVP 编号 | 工作包 | 状态 | 优先级 | 依赖 | 估算 |
|---|---|---|---|---|---:|
| MVP-T01 | 基线身份/manifest | TESTING | P0 | 无 | 0.5d |
| MVP-T02 | 三商家、语料、题库与许可 | BLOCKED | P0 | T01 | 3d |
| MVP-T03 | 独立 BM25、单页替换索引 | TODO | P0 | T01,T02 | 2d |
| MVP-T04 | 原子决策与内部故障对照 | TODO | P0 | T02,T03 | 1d |
| MVP-T05 | A/B/D 候选生成 | TODO | P0 | T04 | 1d |
| MVP-T06 | 差异核验、保护项与逆补丁 | TODO | P0 | T05 | 1d |
| MVP-T07 | 实际上下文引用/支持归属 | TODO | P0 | T03,T05 | 1d |
| MVP-T08 | 十项指标/分母/失败/配对脚本 | TODO | P0 | T07 | 1d |
| MVP-T09 | 封存后 90 答执行 | TODO | P0 | T01–T08、预算/许可批准 | 1d |
| MVP-T10 | 独立复算与失败报告 | TODO | P0 | T09 | 1d |

正式任务与 MVP 的映射不表示 MVP 依赖正式版本完成；MVP 独立验收的适用范围和正式版缺口见第 19 章。

## 历史任务卡说明

本文件 v1.0 的原有任务卡片保留作历史审查轨迹，不再作为当前任务验收依据；如其任务范围、依赖或估算与第 18 章正式任务表冲突，以 v2.0 的第 18 章和附录 A 为准。稳定 ID 不因旧描述冲突而改号；后续不得将一个已完成的旧任务 ID 重新分配给无关工作。第 18 章已把旧任务映射为相同目的的后续拆分工作，凡属语义变化，执行前要由项目组在 ADR 确认。

## 任务卡片

### V8.1-T01 实验 manifest 与版本冻结

- **当前状态**：TODO；**优先级**：P0。
- **任务目标**：使每次实验可由代码版本、题库、别名、模型、提示、抽取器和指标版本重建。
- **现有代码依据**：`apps/api/app/models.py:158-190` 已有 experiment/batch；`models.py:214-225` 保存运行参数和版本字段。
- **前置依赖**：无。
- **实现思路**：增加 manifest schema 和创建/校验服务；在 batch 创建时冻结；运行前拒绝缺失版本字段。
- **涉及文件**：规划 `apps/api/app/monitor/experiments.py`、`schemas.py`、对应迁移和测试；实现时才修改。
- **输入输出**：输入实验配置 JSON；输出不可变 manifest、校验错误和 manifest hash。
- **验收方法**：同一 manifest 在独立环境重建相同 run 组合；缺字段测试失败。
- **量化标准**：100% 正式 batch 有 manifest；重建字段覆盖率 100%；禁止覆盖旧版本。
- **预计工作量**：2 人日。
- **潜在风险**：模型供应商返回版本不稳定；需保存原始 provider 字段和采集时间。

### V8.1-T02 建立人工标注协议

- **当前状态**：TODO；**优先级**：P0。
- **任务目标**：定义 span、实体、极性、推荐、推荐位次、URL 等级和无法判断标签。
- **现有代码依据**：`monitor/extract.py:16-46,131-177` 已定义机器字段。
- **前置依赖**：T01。
- **实现思路**：编写标注指南，双人独立标注，分歧仲裁，保留原文 hash。
- **涉及文件**：规划 `docs/research/annotation_protocol.md`（本轮不创建）；后续可新增数据 schema。
- **输入输出**：回答 JSONL；输出标注 JSONL、分歧日志和标签字典。
- **验收方法**：抽样复核、盲标、κ/α 统计。
- **量化标准**：正式 test 集每个关键类别均有足够正例；双标一致性阈值在 ADR 中冻结；不得以单人标签作为金标准。
- **预计工作量**：4 人日。
- **潜在风险**：隐含推荐难判；保留 `uncertain`，不强行二值化。

### V8.1-T03 建立抽取器金标准与一致性报告

- **当前状态**：TODO；**优先级**：P0。
- **任务目标**：定量回答当前规则抽取器的误差和改进空间。
- **现有代码依据**：`extract.py:62-78` 最长匹配；`extract.py:136-152` 正负词；`extract.py:159-175` 推荐聚合。
- **前置依赖**：T02。
- **实现思路**：离线运行旧抽取器，对齐 span 和标签，输出混淆矩阵及错误类别。
- **涉及文件**：规划测试与 scripts，不在本轮修改代码。
- **输入输出**：标注集 + extractor version；输出 JSON/Markdown 报告。
- **验收方法**：固定 test 集一次性评估，人工核验抽样错误。
- **量化标准**：五类关键标签均有 precision/recall/F1、95% CI、错误样本和支持数。
- **预计工作量**：4 人日。
- **潜在风险**：类别极不均衡；同时报告 PR-AUC 和 support。

### V8.1-T04 校准否定、推荐位次和引用等级

- **当前状态**：TODO；**优先级**：P0。
- **任务目标**：在不破坏 v7.1 回归的前提下减少明显误判。
- **现有代码依据**：`extract.py:10-11,136-173`；`dashscope.py` 的 `official_site_hit` 调用路径。
- **前置依赖**：T03。
- **实现思路**：增加范围化否定、推荐触发事件、L1/L2/L3 引用字段和版本化输出。
- **涉及文件**：`apps/api/app/monitor/extract.py`、`schemas.py`、tests、迁移（实施时）。
- **输入输出**：回答与来源；输出事件级 evidence。
- **验收方法**：旧 test 全通过；新 test 覆盖否定、竞品、嵌套列表、中文/英文别名。
- **量化标准**：关键标签 test 集不低于 T03 预注册阈值；任何旧字段语义变化必须有迁移说明。
- **预计工作量**：5 人日。
- **潜在风险**：规则复杂度上升；优先可解释规则，模型仅作辅助候选。

### V8.1-T05 题库分层、版本和成对随机化

- **当前状态**：TODO；**优先级**：P0。
- **任务目标**：消除题目族、商家、平台和时间混杂。
- **现有代码依据**：`monitor/questions.py:270-305`；`models.py:133-155`。
- **前置依赖**：T01。
- **实现思路**：冻结 question_version，记录模板参数，按商家×问题族分层并随机调用顺序。
- **涉及文件**：`questions.py`、monitor service、schema、tests（实施时）。
- **输入输出**：商家档案与题库配置；输出冻结题集和 pair manifest。
- **验收方法**：同 pair 可追溯同一文本/版本；随机顺序可复现。
- **量化标准**：正式实验 100% runs 关联 question_id/version；配对缺失可解释；不得用文本模糊匹配替代 ID。
- **预计工作量**：4 人日。
- **潜在风险**：题目包含商家名导致偏差；保留 `include_brand_name` 并分层报告。

### V8.1-T06 实现 bootstrap/配对统计报告

- **当前状态**：TODO；**优先级**：P0。
- **任务目标**：把当前描述性汇总升级为带不确定性的研究报告。
- **现有代码依据**：`metrics.py:33-36,57-151,200-260`。
- **前置依赖**：T03、T05。
- **实现思路**：先支持 paired bootstrap、Wilson 区间、McNemar；样本足够再引入混合效应模型。
- **涉及文件**：规划 `monitor/statistics.py`、`metrics.py`、tests、export。
- **输入输出**：冻结 runs；输出估计、CI、效应量、方法和警告。
- **验收方法**：合成数据测试边界、全成功、全失败、零分母、配对缺失。
- **量化标准**：所有主要指标都有 n/CI；零有效样本返回 null 而非 0；统计结果可重算。
- **预计工作量**：4 人日。
- **潜在风险**：重复 run 非独立；按 question/merchant 聚类 bootstrap。

### V8.1-T07 可见性权重敏感性与校准实验

- **当前状态**：TODO；**优先级**：P1。
- **任务目标**：验证固定权重是否稳健，并建立权重决策记录。
- **现有代码依据**：`metrics.py:11-28,84-102`。
- **前置依赖**：T06。
- **实现思路**：当前公式、等权、专家权重、敏感性区间四组；只用 calibration 调整。
- **涉及文件**：`metrics.py`、实验脚本和报告（实施时）。
- **输入输出**：事件指标和人工重要性标签；输出排序稳定性、权重和解释。
- **验收方法**：Kendall/Spearman、等级变化和专家一致性。
- **量化标准**：预注册主要指标；禁止以最终 test 结果迭代权重。
- **预计工作量**：4 人日。
- **潜在风险**：人工重要性主观；报告不同专家/行业切片。

### V8.1-T08 统一监测指标 API 与前端解释展示

- **当前状态**：TODO；**优先级**：P1。
- **任务目标**：让用户看懂分母、状态、分数版本和证据等级。
- **现有代码依据**：`apps/web/src/pages/MonitorHistoryPage.tsx`、`AnalyticsPage.tsx`、`metrics.py:110-151`。
- **前置依赖**：T04、T06。
- **实现思路**：增加指标 schema 与解释面板；缺失/不可比状态明确显示。
- **涉及文件**：相关 API schema、`apps/web/src/monitor/display.ts`、监测页面和测试。
- **输入输出**：统计 payload；输出分项卡片、原始证据链接和警告。
- **验收方法**：前端 node test、API test、人工 UX 检查。
- **量化标准**：所有综合分显示 scoring version；无 paired sample 不显示差异百分比。
- **预计工作量**：4 人日。
- **潜在风险**：过度简化科学不确定性；保留详细展开层。

### V8.2-T01 建立主张—证据标注集

- **当前状态**：TODO；**优先级**：P0。
- **任务目标**：把 URL 命中与真实主张支持区分开。
- **现有代码依据**：`monitor/extract.py:94-117,169-177`、`qa/grounding.py:118-231`。
- **前置依赖**：T02。
- **实现思路**：按主张切分，标注 URL/段落支持等级，保留无法判断。
- **涉及文件**：后续新增 schema、标注脚本和报告。
- **输入输出**：回答、sources、页面段落；输出 claim-evidence records。
- **验收方法**：双标与仲裁；按问题族分层。
- **量化标准**：每个问题族有标注样本；支持等级定义在协议中冻结。
- **预计工作量**：5 人日。
- **潜在风险**：网页动态变化；保存抓取时间、内容 hash 和许可信息。

### V8.2-T02 混合检索与冲突处理消融

- **当前状态**：TODO；**优先级**：P1。
- **任务目标**：验证检索模块各组件的独立贡献。
- **现有代码依据**：`retrieval/hybrid.py:50-79`、`retrieval/adapt.py`、`knowledge/credibility.py`。
- **前置依赖**：T01、T06、V8.2-T01。
- **实现思路**：固定生成和问题，逐项加入 lexical/dense/credibility/freshness/conflict。
- **涉及文件**：retrieval 模块、脚本、tests（实施时）。
- **输入输出**：知识快照与问题；输出 hits、证据质量、延迟和成本。
- **验收方法**：固定快照复跑，报告每项消融。
- **量化标准**：主要终点 CI 与效应量齐全；不可把检索 recall 当可见性提升。
- **预计工作量**：6 人日。
- **潜在风险**：向量模型变更造成混淆；保存 embedding model/version。

### V8.2-T03 新鲜度/可信度/覆盖率联合评估

- **当前状态**：TODO；**优先级**：P1。
- **任务目标**：研究内容质量信号与证据支持之间的关系。
- **现有代码依据**：`knowledge/credibility.py:51-186`、`knowledge/freshness.py`、`knowledge/passages.py`。
- **前置依赖**：T01、T02。
- **实现思路**：冻结知识快照，分层比较有/无质量信号。
- **涉及文件**：knowledge、retrieval、实验脚本和报告。
- **输入输出**：页面/段落质量特征；输出支持率、冲突率、新鲜度分层。
- **验收方法**：回放同一快照，避免同时更新网页和算法。
- **量化标准**：至少报告分层样本数和置信区间；结论只写相关性除非有因果设计。
- **预计工作量**：5 人日。
- **潜在风险**：质量分本身含标签泄漏；审查特征计算时点。

### V8.2-T04 采集并发与成本边界复现实验

- **当前状态**：TODO；**优先级**：P1。
- **任务目标**：验证 v7.2 有界并发在固定负载下的工程收益。
- **现有代码依据**：`knowledge/concurrency.py`、`scripts/bench_crawl_v72.py`、`tests/test_crawl_v72.py`。
- **前置依赖**：无。
- **实现思路**：比较 serial/1/2/4/8，记录等待、运行、成功、失败和取消。
- **涉及文件**：仅实验脚本和报告为主；不在本轮执行。
- **输入输出**：固定 URL fixture；输出 CSV/JSON 指标。
- **验收方法**：重复运行并检查日志阶段。
- **量化标准**：成功率不降低超过预注册容差；报告 P50/P95 和错误类型。
- **预计工作量**：2 人日。
- **潜在风险**：网络波动；本地 fixture 与真实网络结果分开。

### V9.0-T01 研究数据包、论文图表和软著材料

- **当前状态**：TODO；**优先级**：P1。
- **任务目标**：把已验收结果转成可引用、可审计的材料。
- **现有代码依据**：全部实验报告与导出接口。
- **前置依赖**：V8.1、V8.2 任务完成。
- **实现思路**：统一图表字段、方法段、局限段、版本和 hash。
- **涉及文件**：论文/材料目录（实施时另行确认，当前不创建）。
- **输入输出**：脱敏数据与报告；输出研究包和软著技术说明。
- **验收方法**：第三方按 manifest 复算关键表。
- **量化标准**：每个数字可追溯到实验 ID；无待测数字冒充结果。
- **预计工作量**：6 人日。
- **潜在风险**：平台条款限制原文再分发；只发布摘要/哈希。

### V9.0-T02 生产级告警、审计与脱敏检查

- **当前状态**：TODO；**优先级**：P0。
- **任务目标**：将研究边界固化为系统保护。
- **现有代码依据**：`monitor/errors.py`、`monitor/cost.py`、`monitor/service.py:189-300`。
- **前置依赖**：T08、V8.2-T01。
- **实现思路**：密钥扫描、预算门禁、状态告警、敏感字段脱敏和审计日志。
- **涉及文件**：监测服务、配置、测试；任何 `.env`/CI 变更须单独审批。
- **输入输出**：运行状态和配置；输出阻断/警告/审计记录。
- **验收方法**：模拟无密钥、超预算、失败、取消和敏感内容。
- **量化标准**：无密钥不入队；失败不进成功指标；导出不含 secret。
- **预计工作量**：5 人日。
- **潜在风险**：门禁过严影响调试；提供显式 dry-run。

---

# 附录 B：核心评价指标及数学公式速查表

| 指标 | 公式/定义 | 分母 | 解释边界 |
|---|---|---|---|
| 有效样本数 | $valid_n=\sum I(status=succeeded)$ | 无 | 不是请求总数 |
| 成功率 | $valid_n/total$ | total | 需同时报告失败类型 |
| 提及率 | $M=mention_n/valid_n$ | valid_n | 只表示出现 |
| 推荐率 | $R=recommend_n/valid_n$ | valid_n | 正向推荐规则/标注 |
| 首位推荐率 | $F=first_recommend_n/valid_n$ | valid_n | 不等于首次提及 |
| 引用率 | $C=citation_n/valid_n$ | valid_n | 需注明 L1/L2/L3 |
| 官方引用率 | $O=official_cite_n/valid_n$ | valid_n | 官方域名命中不等于事实支持 |
| 竞品推荐率 | $C_R=competitor_recommend_n/valid_n$ | valid_n | 按切片计算 |
| 竞品空隙 | $G=1-C_R$ | valid_n 间接 | mention_n=0 时总分不加免费分 |
| 当前可见性 | $100(0.25M+0.30R+0.20F+0.15O+0.10G)$ | valid_n | `scoring_version` 必须随结果返回 |
| 平均提及位次 | $\sum mention_rank/n$ | 有 rank 的成功样本 | 不是搜索引擎真实排名 |
| Recall@k | 相关人工证据进入 top-k 的比例 | 相关 query 数 | 只评价检索；多相关证据时与 Hit 不同 |
| Precision@k | top-k 中相关证据数/k | query 数 | K 中空位算未命中 |
| Hit@k | 至少命中一条相关证据的题数/有相关证据题数 | 有相关证据的 query | 不等于 Recall@k |
| MRR@10 | 题均 1/首个相关证据排名 | 可评 query | 无相关返回 0 |
| Target Page Citation Rate | 显式引用本次目标页回答数/有效回答数 | 引用可判回答 | 仅页命中，不等于主张支持 |
| Supported Target Citation Rate | 目标页引用且支持对应主张回答数/有效回答数 | 有效回答 | 页面效果主终点；未知另报 |
| Fact Adoption Rate | 正确采纳预登记原子事实机会/全部适用机会 | 适用题×事实机会 | 不能替代目标页可追溯支持 |
| Wrong Repair Rate | 错误/不该改的实质网页干预/全部实质网页干预 | 实质干预 | 需人工审补丁内容与动作 |
| Missed Repair Rate | 应改而未实施有效修复案例/应改案例 | 人工裁定应改案例 | 与拒判率并报 |
| Unsupported Claim Rate | 补丁无支持新/改主张/全部新/改主张 | 可核验新/改主张 | 不能与回答侧 unsupported 混用 |
| Content Modification Ratio | 可见文本编辑距离/较长版本规范化长度 | 页面版本对 | 成本/干预量指标，不表示提升 |
| Token/Latency | 实际 usage；端到端 P50/P95 | 调用/有效题 | 费用未知如实标记 |
| 支持率 | supported claims / verifiable claims | 可核验主张 | 需标注协议 |
| 成本/成功样本 | total cost / valid_n | valid_n | 费用缺失要报告缺失 |

历史分数公式仅用于兼容，权重在完成校准前不得作唯一商家排序或因果解释。
指标不适用时返回 `null`，不能返回 0；0 是“有分母且事件未发生”。

---

# 附录 C：现有代码模块与未来改动文件映射表

| 模块 | 当前文件/代码依据 | 复用职责 | 后续任务映射 | 边界/风险 |
|---|---|---|---|---|
| 诊断 | `apps/api/app/diagnosis/evaluate.py`、`rules.py` | 现有技术检查和证据 | V8.3-T01/T03 | 技术分不等于 GEO 收益 |
| 知识与页面段落 | `apps/api/app/knowledge/passages.py`、`credibility.py`、`freshness.py` | 清洗、分块、可信度、冲突、新鲜度 | V8.2-T03、MVP-T02 | 业务索引可变；实验必须快照 |
| 检索 | `apps/api/app/retrieval/{retriever,ranker,hybrid,embedder}.py` | Keyword/Hybrid/BGE 模块化复用 | V8.1-T09、V8.2-T02、MVP-T03 | 产品 Keyword 与独立基线区分；BGE不回退 |
| QA 与引用 | `apps/api/app/qa/{service,grounding}.py` | EvidenceHit、上下文拼装纯函数 | V8.1-T04、V9.1-T01、MVP-T07 | 只评实际入模文本和显式引用 |
| 监测/抽取/指标 | `apps/api/app/monitor/{adapters,extract,metrics,service,comparability}.py` | 官方适配器、状态、usage、原始响应 | V8.1-T04/T05/T06/T08 | 来源≠引用；指标版本兼容 |
| DE-GEO（仅远程 V8） | 远程 `apps/api/app/degeo/`、`experiments/` | facts/evidence/gates/planner 有限回放 | V8.0-T01/T02、V8.1-T09、V8.3-T01–T04 | 固定 SHA；本地未含该实现 |
| ORM/迁移 | `apps/api/app/models.py`、Alembic | 现有 monitor bank/batch/run | V9.1-T02 | 首轮无迁移；未来只增量、隔离库演练 |
| 优化 UI | `apps/web/src/pages/OptimizePage.tsx` | 仅保留演示入口 | V9.0-T02/03/04 | 当前模拟，不能冒充真实编辑 |
| 研究工具 | `apps/api/scripts/`、`apps/api/tests/` | 离线脚本、mock 测试 | MVP-T01–T10、各 V8/V9任务 | 不运行 live 脚本；mock不证明线上 |
| 前端评估 | `apps/web/src/pages/Monitor*.tsx`、远程 V8 EvaluationPage | 现有历史/监测显示 | V8.1-T08、V9.1-T03 | 只展示有来源的结果和分母 |

---

# 附录 D：科研论文与参考资料

以下为原规划保留的参考线索，不代表本轮重新完成全文研读或系统性综述；本轮仅在算法定义、指标和实验边界需要时使用针对性资料。AgentGEO、S2G-RAG、IntentGEO 等作为团队已有参考，后续若要把具体方法作为实现依据，需固定论文版本并核查与本项目代码/数据的对应关系。引用论文不构成项目有效性证据。

1. Lewis et al. (2020/2021), *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*. NeurIPS 2020. [arXiv:2005.11401](https://arxiv.org/abs/2005.11401)。支持检索器与生成器结合的 RAG 基础，但不证明本项目 GEO 指标有效。
2. Gao et al. (2023/2024), *Retrieval-Augmented Generation for Large Language Models: A Survey*. [arXiv:2312.10997](https://arxiv.org/abs/2312.10997)。用于 RAG 组件、评估和模块化设计综述。
3. Karpukhin et al. (2020), *Dense Passage Retrieval for Open-Domain Question Answering*. EMNLP. [ACL Anthology](https://aclanthology.org/2020.emnlp-main.550/)。用于稠密段落检索基线；不直接支持 GEO 结论。
4. Nogueira and Cho (2019), *Passage Re-ranking with BERT*. [arXiv:1901.04085](https://arxiv.org/abs/1901.04085)。用于候选重排思路。
5. Robertson and Zaragoza (2009), *The Probabilistic Relevance Framework: BM25 and Beyond*. Foundations and Trends in Information Retrieval. [DOI](https://doi.org/10.1561/1500000019)。用于词法检索基线的经典依据。
6. Vaswani et al. (2017), *Attention Is All You Need*. NeurIPS. [arXiv:1706.03762](https://arxiv.org/abs/1706.03762)。用于 Transformer 背景，不作为本系统效果证据。
7. McNemar (1947), *Note on the Sampling Error of the Difference between Correlated Proportions or Percentages*. Psychometrika. [DOI](https://doi.org/10.1007/BF02295996)。用于成对二分类结果检验。
8. Efron and Tibshirani (1993), *An Introduction to the Bootstrap*. Chapman & Hall/CRC。用于 bootstrap 置信区间方法。
9. Cohen (1960), *A Coefficient of Agreement for Nominal Scales*. Educational and Psychological Measurement. [DOI](https://doi.org/10.1177/001316446002000104)。用于人工标注 Cohen’s kappa。
10. Krippendorff (2011), *Computing Krippendorff’s Alpha-Reliability*. [文献页面](https://repository.upenn.edu/entities/publication/01b6e0c1-0e94-4b15-9b0e-0f9e3ea8a025)。用于多标注者一致性；正式采用前需确认版本和实现。
11. Aggarwal et al. (2024), *GEO: Generative Engine Optimization*. KDD 2024. [arXiv:2311.09735](https://arxiv.org/abs/2311.09735)。提出 GEO-bench 并报告不同领域的可见性变化；其结果不能直接外推到本项目平台或商家。
12. Gao et al. (2023), *Enabling Large Language Models to Generate Text with Citations*. EMNLP 2023. [ACL Anthology](https://aclanthology.org/2023.emnlp-main.398/)。ALCE 评估流畅性、正确性和引用质量，支持主张—证据标注思路，但不等于本项目在线监测结果。
13. 关于 GEO 的任何新论文，必须在纳入本项目结论前记录题目、版本、数据集、任务定义和可复现实验；不能仅凭标题声称优化能提高平台曝光。

---

# 附录 E：技术术语及缩写解释

| 术语 | 解释 |
|---|---|
| GEO | Generative Engine Optimization；本项目限定为真实、可验证信息的生成式引擎可见性研究 |
| LLM | Large Language Model，大语言模型 |
| RAG | Retrieval-Augmented Generation，检索增强生成 |
| L1/L2/L3 | URL 存在/实体域名对齐/主张—证据支持三级引用证据 |
| Mention | 回答中出现品牌/别名，不等同推荐 |
| Recommend | 回答明确给出正向建议 |
| First recommend | 正向推荐实体中的首位，不等同首次提及 |
| Valid n | 状态为 `succeeded` 的运行数 |
| Paired n | 两平台同一题目且两侧均成功的成对样本数 |
| Baseline | 预先冻结、用于对照的算法或配置 |
| Ablation | 去掉一个组件以估计其独立贡献的实验 |
| Manifest | 描述实验版本、参数、样本和环境的不可变配置记录 |
| Claim | 回答中可以被事实核验的主张 |
| Evidence | 支持或反驳主张的页面/段落/来源证据 |
| ADR | Architecture Decision Record，技术决策记录 |
| CI | Confidence Interval，置信区间 |
| P50/P95 | 延迟分布的 50/95 百分位 |

---

# 附录 F：实验结果记录模板

```markdown
## 实验 [ID]：[题目]

- 状态：planned / running / completed / blocked
- 负责人：
- 日期（UTC）：
- 研究问题/假设：
- 主要终点：
- 次要终点/诊断指标：
- 环境类别：MVP-file / controlled / official API / business outcome
- 实验臂：A / B / D（或后续扩展臂）
- 商家行业、同业关系与许可范围：
- 目标页版本 hash / 背景语料 hash：
- 题库版本、题族和开发/留出隔离 hash：
- 预注册时间：
- 代码 revision：
- manifest hash：
- question/alias/extractor/metric version：
- 平台与模型：
- 请求总数：
- succeeded / failed / unconfigured / cancelled / incomplete：
- 数据集分层与抽样：
- 基线：
- 处理组：
- 统计方法：
- MVP十项指标及分母：Hit@5 / MRR@10 / Target Cite / Supported Target Cite / Fact Adoption / Wrong Repair / Missed Repair / Unsupported Claim / Modification Ratio / Resource Record
- 请求总数、90单元对账、有效题/页/商家、配对数/缺侧数：
- 失败类别和不可判比例：
- D−A 描述差 / D−B 主比较差 / 逐商家方向：待测
- 结果（点估计）：待测
- 95% CI：仅在适用且预登记时；首轮不作显著性推断
- 效应量：待测
- 成本/延迟：待测
- 失败样本分析：待测
- 限制：
- 原始导出文件/hash：
- 审查人：
- 是否允许写入论文：否，直至验收
```

---

# 附录 G：待确认问题及技术决策记录（ADR）

## 待确认问题

1. 何时提供可核验的完整 Git 工作树与本地 SHA，以验收 V8.0 候选？
2. 是否能找到同一细分市场、直接竞争且官网研究许可齐全的三家商家？
3. 6–10 目标页、30–50 背景页及每题双竞品覆盖是否满足留出题要求？
4. 30 留出题和独立开发题由谁封存；标注/仲裁人力如何安排？
5. 首轮单模型是否本地/已批准；如付费，单次及总预算、停止阈值是什么？
6. 原文、回答和网页快照的保存期/脱敏/许可边界是什么？
7. 是否授权任何真实网站发布或官方 API 复测（均需独立决定）？
8. 首轮主终点、最小有意义差、保护事实和最大编辑/Token预算何时冻结？
9. 是否具备独立无生产写路径的实验目录和评测员盲码保管方式？
10. 只有后续数据证明存储/性能瓶颈时，是否再评估研究 schema、pgvector 或 Cross-Encoder？

## ADR-001：保持联网与离线严格分离

- **状态**：Accepted（继承 v7.2 架构约束）。
- **决策**：普通 LLM 不标记为联网搜索；顶层联网指标只用 `web_search=true`。
- **依据**：避免把不可比能力混入同一指标。
- **后果**：样本量可能变小，但结果可解释性提高。

## ADR-002：保留当前评分并新增版本，不覆盖历史

- **状态**：Proposed。
- **决策**：`v7.1-explicit-recommend` 继续作为兼容分数；新算法另设版本。
- **依据**：历史报告可重算，避免静默改变结论。
- **待确认**：版本命名、迁移字段和前端展示。

## ADR-003：引用采用 L1/L2/L3 分级

- **状态**：Proposed。
- **决策**：URL 出现、官方域名命中、主张支持必须分别报告。
- **依据**：当前 `cited` 与 `official_cite` 不能证明事实归因。
- **待确认**：L3 标注规模、网页快照许可和仲裁规则。

## ADR-004：独立V8基线与候选数据边界

- **状态**：Accepted（2026-12-15，本轮工程范围）。
- **决策**：在独立clone的 `feature/mvp-wireless-mouse` 上使用固定V8 SHA；保留原目录。可比性分叉与V8对应提交的stable patch-id一致，无需为本轮文件工具合并分支。
- **资料状态**：仅保存已观测来源元数据和短摘录，研究、全文留存、改编及再分发许可均待确认。三品牌未正式选择；不将候选页计为批准目标/背景页。
- **待人工处理**：提供符合用途的资料许可；复核SKU/条件；由独立评测员完成30题及竞争证据封存。

---

# 附录 H：研发路线图及里程碑

```mermaid
gantt
    title 见引 GEO 规划阶段（相对顺序，起始日期待批准）
    dateFormat YYYY-MM-DD
    axisFormat %m/%d
    section 首轮（独立授权后）
    MVP-T01至T04 基线语料诊断 :mvp1, 2027-01-04, 6d
    MVP-T05至T08 补丁与评分 :mvp2, after mvp1, 4d
    MVP-T09/T10 对照复算 :mvp3, after mvp2, 4d
    section 正式工程（不阻塞首轮）
    V8.0候选验收 :v80, 2027-01-04, 3d
    V8.1独立测量与方法 :v81, after v80, 28d
    V8.2数据与检索 :v82, after v81, 14d
    V8.3选择性诊断 :v83, after v82, 12d
    V9.0可逆补丁 :v90, after v83, 14d
    V9.1受控平台 :v91, after v90, 12d
    V9.2反馈候选 :v92, after v91, 7d
    V9.3授权联网观察 :v93, after v91, 7d
    V10.0正式对照/泛化 :v100, after v92, 12d
    V10.1复算结题 :v101, after v100, 4d
```

> 日期仅示例相对排序，尚未批准人员、费用或授权，不代表开始实施。MVP独立于正式版本完成。

- **M0 文件可复算**：MVP-T01–T10 完成；交付只读快照、可逆副本差异、90单元对账和负结果报告。
- **M1 基线可追溯**：V8.0-T01/T02 固定源码身份与历史输入输出。
- **M2 测量可信**：V8.1-T02/T03/T04/T05/T06 有独立标注、定义和配对记录。
- **M3 诊断可控**：V8.3-T01–T03 通过内部故障与错误干预负对照。
- **M4 修改可回滚**：V9.0-T03/T04 提供唯一定位、事实核验和逆补丁。
- **M5 受控复测**：V9.1 文件/平台流程能够复算，不与真实联网混合。
- **M6 真实效果可讨论**：V9.3 单独授权并达到可比观察条件；不足时明确只作描述。
- **M7 可独立复算**：V10.0/V10.1 输出完整配对、失败和许可信息。

---

# 附录 I：文档更新日志（Changelog）

| 日期 | 版本 | 变更 | 审查人 |
|---|---|---|---|
| 2026-12-14 | v1.0.0 | 基于 v7.2 项目文档、模型、监测抽取/指标、检索与测试目录建立总体规划；新增任务索引、实验方案、公式、ADR 和 AI 助手指南 | 待项目组审查 |
| 2026-12-15 | v2.0.1 | 在独立V8工作树完成MVP-T01工具与28项隔离测试，真实清单生成待审批执行；MVP-T02保存真实候选元数据与待审事实，因许可、完整语料、竞争覆盖及独立留出题缺失保持BLOCKED；补充Target Hit@5/MRR@10契约和真实测试记录 | 待项目组验收 |
| 2026-12-15 | v2.0.0 | 依最新审批重构首轮为3家同业竞争商家、30题、A/B/D共90答；保留1,200答为第二轮；分离诊断与网页收益；加入MVP-T01至T10、34项正式任务、原子证据决策、局部可逆补丁和受控文件实验；精简文献调研范围 | 待项目组审查 |

---

# 附录 J：后续 AI 编程助手使用指南

未来 Claude Code 或其他 AI 编程助手收到开发任务时，按以下顺序执行；本规划本身不是开发授权。任务 ID、依赖和用户当轮明确范围优先，MVP 文件模式不得被未完成的正式版本依赖阻塞。

1. **先读本规划**：读文档控制信息、阶段边界、附录 A 任务索引、具体任务卡、相关代码证据和 ADR。
2. **确认仓库状态**：检查真实分支、Commit SHA、工作树变化、README、`docs/architecture.md`、`docs/progress.md` 与相关测试；不能验证 Git 状态时明确说明。
3. **识别获准任务与目录**：按稳定 ID 映射；明确允许改动文件、是否允许测试/构建、数据库/外网/付费/真实站点权限。文档写有某项计划不等于用户授权。
4. **检查依赖与路线**：正式版本按第 18 章依赖执行；MVP-T01–T10 按第 19 章独立运行，不要求先完成完整 V8.1–V9.1。缺失的强制依赖标 BLOCKED，不以任务命名相似为由绕过。
5. **建立验收标准**：按任务卡覆盖输入、输出、零分母、失败、取消、未配置、重复、版本兼容、事实边界和回滚。不得只验证 happy path。
6. **最小改动**：保留官方适配器边界、联网/离线隔离、历史版本和原始证据；规则变化用新评分/抽取版本，不覆盖旧结果。
7. **执行授权内验证**：只运行用户允许且无生产副作用的测试/构建/离线实验；付费 API、迁移、外部写入或真实网站发布均需专门授权。记录命令、环境、成功/失败和异常。
8. **记录结果**：用附录 F 保存真实结果或 `待测`；区分受控环境、官方 API 观测和业务价值，报告样本、失败、成本、延迟及限制。
9. **更新任务和文档**：代码、验证、量化门槛与审查全部通过才能标 DONE；同步附录 A、ADR、Changelog 和行号。若用户限定只改某文件，不改其它内容。
10. **如实汇报并停止**：指出变更文件、验证边界、未完成项和风险；不得自动进入下个版本或开展文档中的其他工作。


AI 助手的默认工作顺序可概括为：

```python

def execute_task(task_id):
    plan = read_plan(task_id)
    repo = inspect_repo_and_git()
    assert_scope(plan, repo)
    if not dependencies_done(task_id, plan):
        mark_blocked(task_id, reason="dependency")
        return
    tests = design_acceptance_tests(plan)
    implement_minimal_change(plan)
    run_tests(tests)
    record_results(plan, real_results_or_pending=True)
    update_task_and_changelog(task_id)
    report_truthfully()
```

任何助手都不得：跳过标注和基线直接声称算法提升；把 `unconfigured` 当负面样本；把 URL 当事实支持；把离线聊天当联网搜索；覆盖历史结果；为通过测试删除失败样本；或在未批准时调用付费 API。
