# Windows 上从空环境复现应用

## 制作组内练习包

使用[制作脚本](../apps/api/scripts/package_practice.py)时，在仓库根目录传入同一版本完成的离线、空缓存重建目录。程序逐文件比对两次构建和工作区，检查应用源文件清单，并保留本地练习所需的公开资料及依赖声明。输出路径必须尚不存在。以下为本机示例，换机请替换为该机两次复现所得的目录。

```powershell
py -3.14 -I -B -S -X utf8 apps/api/scripts/package_practice.py --offline .local/goal/clean-659967c63357 --uncached .local/goal/uncached-8c55a4691d8c --out 见引-Windows练习包.zip
```

2026-12-26　本机生成的压缩包共 377 个文件，1,660,943 字节，SHA-256 为 `c862f31a90beb01faabdbab1964146097204f5d5675b69971ef2f767c12fcf74`。包内 376 个文件和一份清单。运行前可将摘要通过可信渠道单独告知组员。更改启动器、说明或依赖版本后请重新计算摘要。该压缩包用于内部演示，不含数据库、已装 Python 依赖、模型或 PostgreSQL。

在两个独立解压目录分别用 `--wheels` 从已核验的本地依赖安装和用 `Start.cmd --check` 从 PyPI 首次安装。另在已装目录重复运行自检并复用原有虚拟环境。三次均用 `GEO_TEST_PG_BIN` 指向本机 PostgreSQL 目录，完成临时库迁移、练习数据与页面入口核验后停止服务。浏览器交互另由下方同版本的两次重建覆盖。[组员操作说明](delivery/windows_practice.md)随包提供。

## 本机重建记录

2026-12-26　原句核查版又在[空依赖缓存](../research/reports/uncached_install.md)完成安装。新目录 `uncached-8c55a4691d8c` 通过 14 项检查，含 390 和 1440 两种宽度下的两期导出复算。与下方离线重建使用相同的 323 份源文件，均保存 41 张截图。两套新环境构建出的 45 个前端文件与工作树逐字节相同。这两次重建共用本机的运行时、浏览器和 PostgreSQL 工具。

2026-12-22　原句核查版 `16d9e56` 在同一台 Windows 电脑完成离线重建 `clean-659967c63357`。使用 Python 3.14.3、Node 24.20.0，10 项检查通过，保存 41 张截图。323 份源文件清单 SHA-256 为 `0b861bdcd8bb8959f0c6a6c2b3e95cf9b2e78d741c19a4c5a286ae314a6ec4ac`，构建前后无变化。记录见本机 `.local/goal/clean-659967c63357/verification.json`。本次使用已有缓存，尚未换电脑复验。

**复查从监测回答到网页的核对过程。** 安装下文依赖后，在仓库根目录运行以下命令。第一条构建前端并检查两家虚构商户各有甲、乙两条练习回答，检查后退出。第二条在新的临时库运行[浏览器测试](../apps/api/scripts/smoke_web.py)。手动操作可双击 [demo-preview.cmd](../demo-preview.cmd)，在启动窗口打开「从虚构回答核对餐饮网页」或「从虚构回答核对鼠标网页」，按[验收手册](delivery/user_acceptance.md#从监测回答核对网页)操作。

```powershell
.\demo-preview.cmd --check
& apps/api/.venv/Scripts/python.exe -I -B -X utf8 apps/api/scripts/smoke_web.py --output .local/goal/smoke-claims
```

检查截图 `answer-check-1440.png`（桐叶小馆）和 `answer-check-390.png`（汀狐配件），比对网页原文与临时改稿。脚本另行断言还原后重新出现缺口，返回时保留未提交的原句、判断和理由，核查记录没有变化。来源过期由报告入口单独验证。在临时库更新知识版本后，沿用旧选择提交应返回 HTTP 409，清除结果和对照，保留顾客问题并提示重新选择。

2026-12-26　在开发机用 `--claims` 录制虚构鼠标练习，成片 `.local/goal/demo/geo-claims.mp4` 为 72.08 秒、1920 × 1080、无音轨。构建完成并安装下文所列录制工具后，可运行以下命令另存一份。输出必须是新文件。录制只使用临时库，不调用真实搜索平台。

```powershell
& apps/api/.venv/Scripts/python.exe -I -B -X utf8 apps/api/scripts/record_preview.py --claims --out new-claims.mp4
```

2026-12-22　应用 `3ebe7c8` 在同机完成离线重建 `clean-6f46f5e83dcb`。使用 Python 3.14.3 和 Node 24.20.0，10 项检查通过，保存 39 张截图。323 份源文件清单 SHA-256 为 `90cec3165b311fc00acc0b7a0c2d52cc203a802c04e24e8b9c202e62808ac03e`，源文件无变化。工作树和独立安装生成的 45 份前端文件相同。静态检查无警告。构建仍提示三维图和图表模块分别为 541 kB 和 560 kB。尚未换电脑复验。

安装前后端依赖和 Edge 后，在仓库根目录执行下列命令可验证切换商家、改选报告和监测确认。第一项浏览器测试直接读取刚构建的页面并模拟延迟返回，第二项单独渲染监测控件。两项均不需要启动应用后端，使用断网浏览器和虚构数据。无付费请求和真实删除。

```powershell
npm.cmd --prefix apps/web run build
.\apps\api\.venv\Scripts\python.exe -I -B -X utf8 apps/web/scripts/check-merchant-switch.py
.\apps\api\.venv\Scripts\python.exe -I -B -X utf8 apps/web/scripts/check-monitor-execution.py
```

2026-12-22　[知识库核对版](../research/reports/linked_review.md)应用 `d0b6ca1` 在同机完成离线重建 `clean-87130d4947a5`。Python 3.14.3、Node 24.20.0，10 项检查通过，39 张截图。321 份源文件清单 SHA-256 为 `251652db09aaeb681345ca925f0c2bac0864a8211941662043e90c40e3067258`，构建前后源文件没有变化。桌面端测试餐饮，手机宽度测试无线鼠标，均经过报告带入问题、资料选取、临时修改、还原和版本过期拦截。尚未异机验证。

构建完成后，在仓库根目录执行 `.\apps\api\.venv\Scripts\python.exe -I -B -X utf8 apps/api/scripts/record_preview.py --sources --out new-sources.mp4` 可录制带字幕的资料选择演示。脚本仅在临时库把一条虚构知识改为需复审，检查前一次选择失效，未修改真实商家记录。依赖和手填录制方法见下文。

2026-12-22　[单题核对版](../research/reports/preview_transfer.md)应用 `9829a0e` 在同机完成离线重建 `clean-8f270aa1a397`。Python 3.14.3、Node 24.20.0，10 项检查全部通过。318 份文件清单摘要为 `c12a75105bf410f9af8226c5161bcff6683bbe89dd9cc9549f20a6ea27771ffb`，构建结束没有源文件变化。35 张截图包含 390 和 1440 像素宽度的接听时间、同题对照与鼠标型号检查。此版本尚未另换电脑或重新执行空缓存下载。

装好依赖后可从项目根目录用 `.\demo-preview.cmd --check` 构建并核查临时演示库，或双击 [demo-preview.cmd](../demo-preview.cmd) 打开单题核对。两个启动文件在应用清单外验证。退出时在命令窗口按 Ctrl+C。截取字幕演示时，先完成构建，再用后端虚拟环境运行 `python -I -B -X utf8 apps/api/scripts/record_preview.py --out new-demo.mp4`。需有 Playwright、Edge、带 libass 和 libx264 的 FFmpeg 及 ffprobe。只录制内置虚构练习。视频由本机真实页面截图按步骤剪辑，另加指针、停留时间和字幕，无音轨。

2026-12-22　[订座诊断版](../research/reports/booking_review.md)应用 `05ca695` 在同一台电脑用离线缓存重建 `clean-56095f67a20b`，10 项检查全部通过，浏览器保存 29 张截图。314 份应用文件清单摘要为 `cc6701cc35dd2a5ce259a272760999be801791028a8e8056522b995d3c54afd9`，构建结束时复核无源码变化。新版本尚未在另一台电脑上重建。

2026-12-22　[限定条件检索](../research/reports/scope_search.md)应用 `5eb9735` 在本机重建 `clean-0be50b546ef1`，10 项检查全部通过。使用离线缓存、全新虚拟环境、Python 3.14.3 和 Node 24.20.0。应用清单新增型号及餐饮条件判断两个模块，共 314 份文件，清单摘要 `c46340c80c7da13e42a4bd6c3321c160cef1d3c76bc24d55ca7126f084b208dd`。构建完成后复核无源文件变化，浏览器保留 29 张截图。本次未另换电脑，原副本录入版压缩包仍保留其对应版本。

2026-12-22　副本录入版应用 `24576e2` 通过本机缓存重建 `clean-bff71a18f5aa` 的 10 项检查与空缓存重建 `uncached-3804e8bf0e26` 的 14 项检查。空缓存流程通过本机 HTTPS 代理下载并核验依赖。两次各有 29 张截图，均覆盖 390 和 1440 像素的录入、检索和撤销。两次的 312 份应用源文件清单摘要同为 `fda7bfcd2542f9bd7089f8ae31bac36a6ee8c1ed763fd98c3e86b322bec2416c`，与工作区的 45 份前端产物逐字节一致。此前一次在构建中修改了演示启动脚本，校验发现变化，未计入通过。上述流程均在同一台电脑完成。

本版仓库另有 [Windows 演示启动文件](../demo-review.cmd)。它依赖工作区已有的后端虚拟环境、前端依赖和 PostgreSQL 工具。可从仓库根目录执行 `.\demo-review.cmd --check` 验证启动、练习数据和本机链接，无须打开浏览器。启动文件单独验证，不计入上述应用清单。

2026-12-22　商家问答修复版 `2c6b6fa` 在本机 `clean-8d154f12d6cc` 的缓存重建通过 10 项检查。重新创建 Python 虚拟环境、离线安装锁定依赖、构建前端并在空库运行桌面和手机宽度的流程，保存 25 张截图。307 份文件清单摘要为 `463455ecfab6c42b8687b18051392aacd0ebc1217e830f926d929d55a6e0de91`，未发现源文件变化。此版本尚未重新做空缓存下载或异机安装。

2026-12-22 加入联系类补检后，应用提交 `4b2a908` 的缓存重建 `clean-62cea2987f5a` 和空缓存重建 `uncached-768fd799861c` 各保存 25 张截图，分别通过 10 和 14 项检查。两个环境共享 307 项源码清单，SHA-256 为 `8dbbda67df289eec9a04b473e3ab3067828c7edcce0013aecd4dabd5070d271f`。这些检查仍在同一台机器完成。

2026-12-22 新题诊断版应用对应 `a92f827`。缓存重建 `clean-2beb60d660d0` 与空缓存重建 `uncached-92e2e449abb1` 分别通过 10 和 14 项检查，各保存 25 张截图。两个环境的 307 项源码清单 SHA-256 均为 `a44072a1beb6bdc3e16e268f9583be9936677e20037924a7fe56e3d0ea879717`，工作树和两次构建的 45 个前端产物逐字节一致。空缓存首次获取 Alembic 发布信息遇到网络错误，重试只给该进程指定了本机已有的 HTTPS 代理，保留发布源与分发文件摘要校验。重装均在同一台 Windows 电脑完成。

2026-12-19 在本机从单独的源文件副本重建 Python 和前端依赖，运行数据库迁移、API 及桌面和移动浏览器检查。以下验证覆盖本地应用演示路径。OCR、向量模型下载、生产部署、真实 AI 搜索和付费生成均未运行。

## 运行

2026-12-22 在应用提交 `78f760d` 将 Tailwind 的样式扫描限制在入口页和应用源码。之前两份独立安装的前端输出一致，但与工作树的样式文件不同。修正后，`clean-d33ebe5e0988` 与空缓存的 `uncached-638ac6cb6aa6` 分别完成 10 和 14 项检查，各保存 21 张截图。两份 305 项源文件清单的 SHA-256 均为 `0e9bc780bcd2f2677d21c5ea5878825b5bc4bea2360706732db7cffef4c87037`。工作树和两个独立环境的 45 个前端文件名与字节均一致，主样式表从隔离环境原来的 78,055 字节降至 45,411 字节。离线五例页面摘要不变。

如需复查，在另一份可信源码中按相同锁文件安装前端依赖并构建，在该目录对照成果包。将下方两个占位参数换成实际路径和单独取得的 SHA-256。命令只读取本地文件。成功时本版返回 `matching_web_files` 为 45。目录中的多余文件、缺少文件或内容差异会使检查失败。不要用包内自带的 dist 作为另一次独立构建。

```powershell
npm.cmd --prefix apps/web run build
py -3.14 -I -S -B -X utf8 apps/api/scripts/verify_delivery.py "成果包.zip" --sha256 "另行取得的文件摘要" --dist apps/web/dist
```

2026-12-22 在本机重建同题对照版，应用代码对应 `63d62a3`。`clean-50b0566cada8` 与空缓存的 `uncached-808b3a9bbbb5` 分别完成 10 和 14 项检查，各保存 21 张截图。两次的 305 份源文件均与当前应用逐字节一致，文件清单 SHA-256 为 `ad3457857d1c101edd8dbf663c2e6fa2aebea361e08375f6a09f1773c0d566f4`。在 `order-390.png` 与 `order-1440.png` 可核对同一营业时间问题的两条回答及来源。两次重建均在开发机完成，答辩机仍需独立复验。

2026-12-20 在应用提交 `664643a` 重建副本复算版。`clean-a975fe7b80a7` 和 `uncached-9636c69d05c8` 分别通过 10 和 14 项检查，各 19 张截图，均无源文件漂移。293 份应用文件清单 SHA-256 均为 `7d468a2b654c95dc6b32c7402b22e535f928f40ca99db7f7bc2efcce2cb4bcbf`。桌面和手机流程新增导出撤销记录后再导入复算，检查版本和只读状态。

2026-12-20 在应用提交 `75cbcb0` 重建提示对照版。`clean-104680d88bf4` 和 `uncached-581a97ce3500` 分别通过 10 和 14 项检查，各 19 张截图，均无源文件漂移。293 份应用文件清单 SHA-256 均为 `a11fab3ea3e495daa685c913104bba494d2b57ac287f50cfece110d3e2172a6b`。

2026-12-20 在应用提交 `31bbe99` 重建跨商家复核版。`clean-bf0a19187ad1` 和 `uncached-663e2f6e0a97` 分别通过 10 和 14 项检查，各 19 张截图，均无源文件漂移。291 份应用文件清单 SHA-256 均为 `dd378558e24fe386297e6b23a4b17acef96694bfbb76e9a2b213f620c9295de6`。

2026-12-20 在应用提交 `8013b18` 重建餐饮核算与来源抽屉修复版。`clean-1439b29c13d5` 和 `uncached-95cf9465974e` 分别通过 10 和 14 项检查，各 19 张截图，均无源文件漂移。288 份应用文件清单 SHA-256 均为 `9dd402bafd69c96dc7fcd5a029ff3d31295e5371a8b6bfd3ab18bf4b13f46733`。

2026-12-20 在应用提交 `d2988fc` 完成换问法压力测试后的修复重建。缓存与空缓存分别见 `clean-b66c246804e9` 和 `uncached-1b18a588bc33`，通过 10 和 14 项检查，各 19 张截图。287 份应用文件清单一致，SHA-256 为 `c5e1011c91d69fa351d292d93f71534559f71bdd630aca6aeee46d32adbc4f35`。

前一轮应用提交 `fd2ab1c` 增加了配送费、套餐和预订、设备能力以及共用校验代码。缓存重装 `clean-01024364ad6c` 与空缓存重建 `uncached-a0cd868fa684` 分别通过 10 和 14 项检查，各保留 19 张截图。两侧 287 个应用文件的清单 SHA-256 均为 `c690b1c1de3993316e2475deb1af4d274f74ab0f242a6d8c2c40f6fa23fed449`，无源文件变化。只验证了本机隔离环境。

此前应用提交为 `c4ac39d`。新增保修和问答规则后，`clean-685940112417` 和 `uncached-27408071f18b` 分别通过 10 和 14 项检查。两边各留存 19 张截图，283 份应用文件的清单 SHA-256 均为 `1289af566c5126b385228fc3ffe3138d4d6cf70b4d2cbae0532cc64a6602f22d`，无源码漂移。此前一轮空缓存重建期间修改了问答历史标记，验收程序检测到 `app/qa/service.py` 差异后退出。上面两个目录是冻结代码后重建的结果。另见[问答回放与复核说明](../research/reports/scoped_qa.md)。

### 鼠标产品证据与草稿保护

上轮复验使用应用 `7b15f45`。增加鼠标产品证据核实模块后，使用缓存的 `clean-6b0470b83779` 和空缓存的 `uncached-4ef47d3630b5` 均以 281 份应用源文件完成重建，清单 SHA-256 均为 `986c616d516b927c9aac329d952e4b85afe719f899df8e5fecb6ed4163c24d68`。分别通过 10 和 14 项检查，两套环境各保存 19 张截图，源码无漂移。在开发机上另行走查了大连零售商家从手填“无线鼠标”到编辑、重生成和取消清空的流程。未运行计费任务。

### 前一版复验记录

本次使用提交 `f7ff4b3`，同一台 Windows 电脑上对 280 份应用源文件分别新建两个环境。两份清单 SHA-256 均为 `d3691353c66ac7c8cea4f045212a0a7f29e6c82a629ee8d3ebb8f03e9c6e19d8`。两个进程退出码均为 0，阶段均为 `complete`，源文件无漂移。各保存 19 张截图和两份平台对照练习记录。

| 重建方式 | 本机记录 | 已检查内容 |
| --- | --- | --- |
| 使用本地锁定发行包缓存 | `.local/goal/clean-c1e383b340b9/verification.json` | 55 个 Python 包、前端依赖、隔离、构建、临时库及浏览器流程 |
| [从空依赖缓存下载](../research/reports/uncached_install.md) | `.local/goal/uncached-8004bdda463a/verification.json` | 新下载与核对依赖、重建、练习启动、两种宽度的浏览器操作及两份导出复算 |

新版本可在 1440 和 390 像素宽度切换五个案例的问法，核对实际回答、输入来源、交叉对照与撤销。问答记录锁定 Python 3.14 对应的 Unicode 16.0.0 分词版本。运行时不兼容时请换用已验证的解释器，保留校验规则。

此前提交 `86efcff` 在 `clean-6d9bd4aef262` 与 `uncached-e88039dd0714` 也通过，两个环境均为 279 份源文件，摘要 `938fe5aef09e204129be35c840c7ae9b5f63112f5e42da02ccbed2abed1985ac`。第八轮检索新增配料查询模块，安装清单已随应用更新。

更早的重建记录在 `.local/goal/clean-79e8c2b01441/verification.json`。274 个源文件的清单 SHA-256 为 `3bf5cda2b0e481f0ff18be4dd9708277f008704847a38e0af5f0c24ee25132b3`，10 个步骤全部通过，保留 17 张截图、两份离线复算文件，源文件无漂移。一次解压测试遇到本机端口无法绑定。临时库现改为初始化后再分配端口，只有日志明确显示回环地址绑定失败、未创建监听端口且不存在运行中的服务器标记时才会重试，最多三次。其他错误会直接报告。[测试](../apps/api/tests/test_isolated_start.py)覆盖上述边界。

两期对照版在 `.local/goal/clean-4b62ed6685b6/verification.json` 通过复验。274 份应用源文件的清单 SHA-256 为 `c412e54c004aa117e340e35476f3cdd452ff59cd1c6cd4307ce1edf4670f2ae0`。使用本机缓存重装 55 个 Python 包和锁定的前端依赖，迁移至 `202612190025`，构建后通过 1440 与 390 像素宽度的 Edge 流程。保留 17 张截图和两份供[复算](../research/reports/paired_monitoring.md)的练习记录，源文件无漂移。分别测试时段、蓝牙和接收器补句与撤销、冲突拒绝、两期顺序、失败原因、分组变化及回答跳转。该版本只验证本地交付路径。

上一版事实核查快照位于 `.local/goal/clean-03e925790082/verification.json`，清单 SHA-256 为 `a4fa9462dee0202617d8a466846b5bdf90aa647b330d7190a9eb3e9992a8c4ff`，含 266 份应用源文件与 13 张截图。[申请准备材料](delivery/filing/README.md)的源码盘点仍以该快照为例，未指定正式登记版本。

浏览器测试仅允许连接本机临时服务。新增检查覆盖从页面创建商家、录入并确认营业时间、核实检索结果、切换商家清空草稿，以及虚构联网样本的原句选择、回答日期与事实适用期核对、角标映射、分母、刷新和撤回。默认交互演示仍不会预填监测批次。要练习人工核查，可在 `demo_web.py` 后加 `--practice`。该参数只向临时库加入明确标记的虚构样本。见[操作手册](delivery/user_acceptance.md)第 5 节。

在仓库根目录用 PowerShell 执行。每次使用新的 `.local/goal/clean-<随机编号>`，不会覆盖已有试运行。需要本机已具备下列工具和发行包缓存。

```powershell
$env:GEO_TEST_PG_BIN = (Resolve-Path -LiteralPath '.local/pgsql/bin').Path
py -3.14 -I apps/api/scripts/reproduce_clean.py
```

如果使用另装的 PostgreSQL，可将环境变量指向其 `bin` 目录。脚本只借用 `initdb` 与 `pg_ctl` 及相应运行库，使用 [独立临时实例](../apps/api/scripts/isolated_check.py)，不会连接原项目业务库。

| 项目 | 本次实测条件 |
| --- | --- |
| 系统与工具 | Windows x64，CPython 3.14.3，pip 25.3，Node.js v24.20.0（含 npm 11.19.0），PostgreSQL 19.0，Edge 159.0.4402.55 |
| Python | [脚本](../apps/api/scripts/reproduce_clean.py) 的 WHEEL_LOCK 列出 55 个固定安装包文件名与 SHA-256，包含 FastAPI 0.165.0、Uvicorn 0.54.0、SQLAlchemy 2.1.9、Alembic 1.20.1、psycopg 3.3.9 和 Playwright 1.65.2 |
| 前端 | [npm 锁文件](../apps/web/package-lock.json) 固定版本和完整性摘要，含 React 19.3.1、Vite 8.3.8 和 TypeScript 7.0.2 |
| 离线来源 | `%LOCALAPPDATA%\pip\cache\http-v2`、`%LOCALAPPDATA%\npm-cache`，需要具备与两份锁定记录匹配的安装包。脚本不下载、不降级、不使用已有项目依赖目录。 |

## 验证步骤

1. 按 `SOURCES` 明确列出的相对路径复制应用源文件、构建配置、迁移代码、合成或公开示例及隔离演示脚本。检查间接路径与常见凭据格式，拒绝隐式加入新文件。保留逐文件哈希清单。不得将密钥写入应用源代码，正则检查无法识别所有秘密。
2. 从系统解释器运行 `venv --copies`。仅将匹配摘要的 wheel 暂存到一次性目录，按 `pip install --no-index --only-binary=:all: --require-hashes` 安装。再用同一离线来源验证 [直接依赖](../apps/api/requirements.txt)，运行 `pip check`。核对所有已装包的分发路径均在新环境内，版本与锁定集合逐一匹配。摘要基于本机缓存记录，不能独立证明外部发行来源。
3. 在副本的 `apps/web` 运行 `npm ci --offline --ignore-scripts --no-fund --no-audit` 和 `npm run build`。忽略安装生命周期脚本，构建时使用副本内安装的工具。只传入操作系统运行所需环境，关闭 npm 用户配置。
4. [浏览器检查](../apps/api/scripts/smoke_web.py) 通过一次性 PostgreSQL 运行迁移，用 Uvicorn 在本机回环地址提供 API 和刚构建的页面。浏览器只访问测试地址。测试创建虚构商家、保存并审核知识、查看图谱、按问题检索证据和查询历史、切换菜单、操作键盘、复测 5 条公开摘要及可撤销副本。检查完成后结束该服务和数据库。

## 无现成缓存时的安装路径

以下为 Windows 新机的联网安装命令，使用包管理器的默认发行渠道。本机空缓存验证使用上面的带锁脚本，这组手动命令和另一台新机仍需独立验证。先安装 Python 3.14、Node.js 24、PostgreSQL 工具及 Edge。只需 PostgreSQL 的二进制程序，无需预建数据库。请在刚取得的干净项目副本中执行。若系统 PATH 已能找到 `initdb.exe` 与 `pg_ctl.exe`，可省略设置 `GEO_TEST_PG_BIN`。否则将例子里的路径替换为已安装的 bin 目录。

```powershell
py -3.14 -m venv apps/api/.venv
$python = 'apps/api/.venv/Scripts/python.exe'
& $python -m pip install -r apps/api/requirements.txt
& $python -m pip check
npm.cmd --prefix apps/web ci
npm.cmd --prefix apps/web run build
$env:GEO_TEST_PG_BIN = 'C:\Program Files\PostgreSQL\19\bin'
& $python -I apps/api/scripts/demo_web.py --check
& $python -I apps/api/scripts/demo_web.py
```

按 Ctrl+C 停止。此模式下退出会清理数据，不要录入需要保留的业务资料。普通安装的 Python 依赖允许最低版本以上的发行包，可能与离线锁定版本有差异。如需正式长期部署，先在专用环境核准存储、访问权限、域名、备份及授权。此演示命令仅供本机使用。

## 结果与故障定位

以进程退出码 0、`verification.json` 的 `stage=complete` 和空的 `source_drift` 为本次复现通过条件。该目录另存 `sources.json`、`verified-requirements.txt` 和 `screens/`。检查失败时保留已完成阶段和错误类别，不复制可能含本机信息或临时口令的进程输出。若为 `snapshot_only`，说明验证期间源文件已变化，需基于稳定版本重跑。

副本审核版的记录位于本机 `.local/goal/clean-c0bf735e9ea3/verification.json`。260 个源文件的清单 SHA-256 为 `7b99faf13fe00bd6ddca371b16efca8ea255d17e486ccc9c9d369ab5ee3912d4`。新环境中 55 个锁定包及 pip 均来自该副本。安装、依赖一致性、隔离、构建与浏览器检查全部通过，产生 11 张截图。浏览器在两个尺寸分别运行通过、撤销、导出、重新导入、驳回、检索故障和无需修改的样例。测试完成时未发现源文件漂移。另一台机器或后续提交需要重新执行。

加入图表和问答冲突拦截后，一次验证在执行期间发现 `app/qa/service.py` 发生变化，故该次运行未通过。稳定代码后在本机 `.local/goal/clean-1597fdf0ea8c/verification.json` 重做。260 个源文件，清单 SHA-256 为 `d5138f9caf9ff641feb3d13ab2603572edfa29b49963a40a759adf6ec80c886b`，阶段为 `complete`，无漂移。此次另用独立的合成监测批次，确认自然问 1/3、全部联网成功回答中的推荐 4/6，另有 3 条联网失败和 3 条离线成功。趋势、漏斗、状态与域名图都能渲染。交互演示不预填这批监测数据。

若缺少指定 wheel，脚本在安装前列出缺项。若 npm 离线缓存不足，会在 `npm_ci` 阶段失败。可从可信发行渠道补齐锁定版本及原始缓存后重试。两种验证都沿用了已有的系统工具，其他电脑、操作系统和处理器架构需另行验证。
