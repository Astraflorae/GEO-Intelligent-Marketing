# 代码基线审计

审计日期为 2026-12-15，执行范围为 MVP-T01 与 MVP-T02。

|项目|核查结果|
|---|---|
|原目录|`E:/大创plus/GEO-Intelligent-Marketing-main`，解压目录，无 Git 工作树|
|开发目录|`E:/大创plus/GEO-Intelligent-Marketing-Dev`，独立完整 clone|
|origin|https://github.com/Astraflorae/GEO-Intelligent-Marketing.git|
|基线|`origin/feature/v8.0`|
|基线完整 SHA|`6e1143e306a1f7b5710e228c05137adbbb0e1afe`|
|开发分支|`feature/mvp-wireless-mouse`|
|main SHA|`47ad1c4121669855f698374cfadf72256074ca8b`|
|提交关系|main 是 V8 祖先，V8 领先 14、落后 0|
|可比性分叉|`e65d12e19513ecf68ffa63592224f0f1a21a9b51`，相对 V8 独有 1 个提交，V8 独有 6 个|
|补丁核查|V8 的 d54862f 与 e65d12e 使用 `git patch-id --stable` 均得到 `b4a740a7a3875186e4cf3206044c29a665aece69`|
|其他远程分支|`git log --all --not origin/feature/v8.0` 仅显示 e65d12e|
|迁移链|V8 包含 020–024；022→021、023→022、024→023，未执行迁移|
|DE-GEO 完整性|degeo、experiments、monitor、知识/检索、对应测试和前端页面存在，完成静态核查；运行行为待另行验证|
|Git 状态|基线提交保持原值，本轮文件为未提交修改和未跟踪产物|

原规划复制后，两份文件初始 SHA-256 均为 `cebe431cd0ff422b6df306dff9c200fb688980d43abbbd2412b33134dc1aa8c2`。本轮在新目录更新执行记录，旧目录保留原件。

旧目录业务源码、迁移、测试、脚本、前端、docs、README 和 CHANGELOG 共检查 198 个文件，0 个旧目录独有文件、194 个字节不同文件。完整清单见 [local_file_inventory.json](local_file_inventory.json)。字节差异可能包含换行与版本变更，该清单不推断每处差异的来源。旧目录全部保留，除规划外未将旧文件覆盖到 V8。

原目录的 `.env`、`pyvenv.cfg`、`PG_VERSION` 定向文件搜索无结果，该搜索范围不能证明机器其他位置不存在环境、数据库和模型。现有数据库位置待原运行环境确认，后续可复用原连接配置与缓存位置。当前未复制数据库目录、虚拟环境或模型缓存。

本轮未执行应用启动、业务测试、数据库操作、依赖安装、模型调用、网站发布或 Git 提交/推送/合并。独立研究单元测试与数据校验记录见 [execution_report.md](execution_report.md)。
