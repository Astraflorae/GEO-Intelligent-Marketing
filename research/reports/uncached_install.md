# 从空依赖缓存重建 Windows 演示应用

## 从监测记录回查同商家网页

2026 年 12 月 26 日，在 Windows x64 运行 `py -3.14 -I -B -S -X utf8 apps/api/scripts/reproduce_uncached.py`。应用代码对应 `16d9e56`，重建目录为 `.local/goal/uncached-8c55a4691d8c`。从空缓存重新获取并核实 55 个 Python 包，共 102,189,602 字节。npm 核对了 87 个压缩包，安装 94 个依赖项，锁文件中的 78 个可选项未安装。程序完成依赖检查、构建、练习库启动、桌面和窄屏交互及两份 64 单元的虚构监测结果复算，共 14 项检查通过。即时对照中只使用虚构商家。

与[同机离线重建](../../docs/clean_install.md)的 `clean-659967c63357` 逐文件核对。两边 323 个源文件一致，构建后未改变。两份构建与工作区的 45 个前端产物逐字节相同。每份隔离环境留存 41 张浏览器截图，截图只核验存在。尚未在第二台电脑或真实商家环境验收。

| 本机复核文件 | SHA-256 |
| --- | --- |
| 两次重建的 sources.json | `0b861bdcd8bb8959f0c6a6c2b3e95cf9b2e78d741c19a4c5a286ae314a6ec4ac` |
| 空缓存 verification.json | `a5e14aade0645d7991caabe498c03213228f378c8d2e7930a78285eedf16561e` |
| 离线 verification.json | `f1a560568da3d7528b572ef6a8bc7382c50028f86c51ec98d5bee04ca8ec7b00` |

## 问答原文核对与冲突复核

应用 `c4ac39d` 在 `.local/goal/uncached-27408071f18b` 完成 14 项检查。空缓存验证记录 SHA-256 为 `c30a64e4d27be72f98752d3b4e291fc51df9cf30509b1c27c7965d91fd5002fb`。使用缓存的 `clean-685940112417` 通过 10 项检查，验证记录 SHA-256 为 `602f6d44c9fe28864c05e541eb4edd48aff6b3ce0b18152e40679dfb3a64e8a3`。两份清单均为 283 份应用源文件，SHA-256 为 `1289af566c5126b385228fc3ffe3138d4d6cf70b4d2cbae0532cc64a6602f22d`。两轮均在同一台电脑上重建，并从临时空库执行迁移。此前一次重建因并行修改了问答历史标记而触发源码漂移，未将那次结果计作通过。

## 双行业陈述核查与无线鼠标草稿保护

应用 `7b15f45` 在 `.local/goal/uncached-4ef47d3630b5` 的 14 项检查通过。与使用缓存的 `clean-6b0470b83779` 完成的 10 项检查使用相同的 281 份应用源文件。清单 SHA-256 为 `986c616d516b927c9aac329d952e4b85afe719f899df8e5fecb6ed4163c24d68`，两边均未检测到源码漂移。空缓存验证记录的 SHA-256 为 `f970af43db8e56432b87d0fd656a185c009f6dd2d17421f2cc8594e04e718906`，使用缓存的记录为 `8edf728e16fbe7d2d941aa1564f0fef6d8b803c6b505cede3bb8a7a3eab93d1b`。重建均在同一台 Windows 电脑完成。

## 第八轮检索与问答引用修订版

应用 `f7ff4b3` 新增了饮食问题检索模块。2026-12-19 在 `.local/goal/uncached-8004bdda463a` 完成空缓存重建，55 个 Python 发行包共 102,189,602 字节。14 项检查成功，阶段为 `complete`，退出码 0，保存 19 张截图，未发现源码漂移。对照重建 `.local/goal/clean-c1e383b340b9` 的 10 项检查通过。两边均为 280 份相同的应用源文件，同一台电脑。另见[安装复核](../../docs/clean_install.md)。

| 文件 | SHA-256 |
| --- | --- |
| 两份 `sources.json` | `d3691353c66ac7c8cea4f045212a0a7f29e6c82a629ee8d3ebb8f03e9c6e19d8` |
| 空缓存 `wheels.json` | `6a321e8e383fcb20bb578d92c352e536f2397e6265fdf3f20ea57a8745c5e1fa` |
| 空缓存 `verification.json` | `d088ec2154d3d72120d1e7f77adc44511a9193e49d516219031ae25a89269803` |
| 使用缓存 `verification.json` | `8ab9575ab681ab0950ff532093ed9587c09419d6e16ad0158f66c2efdc300c2e` |

## 五例问答版的完整复验

2026-12-19 使用 `86efcff` 从空依赖缓存重新运行。新环境 `.local/goal/uncached-e88039dd0714` 全部 14 个检查阶段均成功，包括重新取得 55 个 Python 发行包（102,189,602 字节）、npm 安装和校验 87 个下载归档、启动虚构练习、浏览器流程与两份练习导出复算。安装和浏览器验证在同一轮内完成，进程退出码 0，阶段为 `complete`，源文件无漂移。生成 19 张截图，含本地模型卡片和交叉对照。两个重建环境使用相同的 279 份源文件，详见[安装记录](../../docs/clean_install.md)。

| 空缓存复验记录 | SHA-256 |
| --- | --- |
| `sources.json` | `938fe5aef09e204129be35c840c7ae9b5f63112f5e42da02ccbed2abed1985ac` |
| `wheels.json` | `6a321e8e383fcb20bb578d92c352e536f2397e6265fdf3f20ea57a8745c5e1fa` |
| `verification.json` | `04c37978010cb8690d21d1601cd3973afabc08ecd5a27523e1feaaa4c247b1da` |

## 早期安装与故障排查

2026-12-19 在同一台 Windows x64 电脑上，使用公开发行包重建了提交 `069281e6f0fbc54b41e9b7b44737fddf9aabb9c2` 的应用副本。安装、前端构建、临时库启动及浏览器复验均通过。安装和浏览器检查分两次执行。复验时工作目录已有 17 份源文件发生变化，结果为 **`snapshot_only`**，只覆盖冻结的副本。后续改动需另行验收。

## 如何复现

从仓库根目录运行 [联网安装脚本](../../apps/api/scripts/reproduce_uncached.py)。实测系统预装 CPython 3.14.3 x64、Node.js v24.20.0、npm 11.19.0、PostgreSQL 19.0 工具及 Edge 159.0.4402.55。新环境的 pip 版本为 25.3。若 PostgreSQL 另装，请将第一行改成实际的 `bin` 目录。

```powershell
$env:GEO_TEST_PG_BIN = (Resolve-Path -LiteralPath '.local/pgsql/bin').Path
py -3.14 -I -S -B -X utf8 apps/api/scripts/reproduce_uncached.py
```

脚本按 [离线复现脚本](../../apps/api/scripts/reproduce_clean.py) 的文件清单复制当前应用，在全新的 `.local/goal/uncached-<随机编号>` 内运行。每次联网重新取包。本轮保留的安装目录约 744 MB，另需下载和解压时的临时空间。需要先冻结源码时，可预先用同一清单建立仅含源文件和 `sources.json` 的独立目录，执行时附加 `--prepared uncached-<12位小写十六进制编号> --sha256 <预先核准的清单摘要>`。已安装或混入额外文件的目录不能复用。

新一轮验收应同时满足进程退出码 0、`verification.json` 中 `stage=complete` 且 `source_drift=[]`。如仅出现 `snapshot_only`，脚本会返回非零退出码。请核对工作目录变动并在稳定版本上重跑。详见[本地隔离机制](../../docs/clean_install.md)。

## 实测记录

| 项目 | 检查结果 |
| --- | --- |
| 来源 | 274 份文件与本地 `clean-79e8c2b01441/sources.json` 清单逐一相符。逐文件对照 Git 对象，75 项字节相同，199 项仅有换行符差异。复验后全部副本文件仍符合原始清单。 |
| Python | 从 PyPI 取得 55 个已锁定的 wheel，共 102,189,602 字节。逐包校验 SHA-256，在新虚拟环境中以 `--no-cache-dir --no-index --require-hashes` 安装。直接依赖、`pip check`、包版本及安装位置检查通过。 |
| 前端 | [锁文件](../../apps/web/package-lock.json) 中的公开包使用 npm 官方源。安装前独立 npm 缓存无内容，`npm ci` 禁用安装脚本。安装 94 项，另有 78 项可选依赖未安装。对照锁文件复核 87 份不同的压缩包及 SHA-512，共 64,320,310 字节。`npm run build` 通过。 |
| 启动 | `demo_web.py --check --practice` 使用临时 PostgreSQL 实例和虚构样本通过启动检查。未连接业务库。 |
| 浏览器 | [Edge 检查](../../apps/api/scripts/smoke_web.py) 覆盖 390 和 1440 像素宽度的商家录入、审核、检索、餐饮及鼠标示例、两期对照等操作。留存 17 张截图。两份导出分别离线复算，均为 `verified=true`、`origin=practice`、`units=64`，对应同一组练习数据。 |

首次探测因本机缓存中的文件别名与公开发行名不一致而停止。修正后在另一份无依赖副本中从头安装。对 colorama、flatbuffers、tzdata 和 playwright 使用发行方的真实文件名及平台标签，保留锁定的包名、版本和摘要，拒绝已撤回或摘要不符的包。上表的下载量仅统计完成安装的有效包体，不含元数据和早期探测。

安装阶段临时设置用户目录、缓存目录和临时目录。首次浏览器检查沿用这些目录，Edge 启动时报 `TargetClosedError`。最小启动对照确认使用系统用户路径可启动。随后仅在浏览器阶段恢复 Windows 用户路径，Playwright 继续使用单独的临时浏览器配置。再核对源码、wheel 和 npm 包体后，在同一套已安装副本上补跑了浏览器检查与离线复算，未重新下载或修改应用源码。原失败记录保留。

## 留存与边界

本地记录位于 `.local/goal/uncached-42af44b0f939/`，不随仓库分发。

| 记录 | SHA-256 |
| --- | --- |
| `sources.json` | `3bf5cda2b0e481f0ff18be4dd9708277f008704847a38e0af5f0c24ee25132b3` |
| `apps/web/package-lock.json` | `7b1cf5d01bb22a9c823027b882d30749aa810d4cf397c93c19e8a971777e3bc7` |
| `wheels.json` | `6a321e8e383fcb20bb578d92c352e536f2397e6265fdf3f20ea57a8745c5e1fa` |
| `verification.json`，首次浏览器启动失败 | `324585d0b8197769553e2f0e1d010794c054a9a7a0d7609fdcc51ee5965f1a2f` |
| `browser-verification.json`，合并复验结果及 17 项工作目录变动 | `faf2c0096ffa5bad9d93ca17b1dde646dbb1e14591ef527e64ff5136a4d1df16` |

本次隔离的是本地 Python 和 npm 应用依赖缓存。操作系统、浏览器和数据库工具均已存在。未验证全新电脑、网络中间缓存、生产部署、模型下载或真实 AI 推荐效果。复算只检验软件流程。

[独立测试](../../apps/api/research/tests/test_reproduce_uncached.py) 不需要联网，覆盖来源限制、发行包标签与摘要、快照污染和 npm 包体异常。六项均通过。

```powershell
py -3.14 -I -S -B -X utf8 -m unittest discover -s apps/api/research/tests -p test_reproduce_uncached.py
```
