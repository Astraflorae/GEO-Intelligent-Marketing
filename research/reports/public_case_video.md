# 有了引用，回答就可靠吗？

本机演示片 `.local/goal/demo/geo-public-cases.mp4`，73.16 秒，中文字幕，无声。适合在答辩中演示如何从模型回答追溯到原句，并判断改写能解释多少变化。

**本片选取五个公开资料案例中的两个。** 页面实时计算本地 BM25 排名，再展示此前由 Qwen3-0.6B 生成的原始回答。五例共 24 条生成记录、20 种不同输入。片中观察尚未经独立人工评审，计入正式实验的回答为 0 条。

## 观看提示

| 位置 | 画面与可核查的发现 |
| --- | --- |
| 00:04 | 初代 Magic Mouse 的两份摘要都写明两节 AA。复测时，目标摘要在三份同业摘要中从第 2 名升至第 1 名。 |
| 00:15 | 点开两条回答各自的 `[S1]`。原版的一节 AA 来自罗技 M185。候选版引用初代 Magic Mouse 的摘要，答出两节。 |
| 00:25 | 点击「拆开看文字和顺序」。只换文字时仍答一节。保留原文、改用候选顺序时答两节。来源编号与顺序一起变化，无法单独估计两者的影响。 |
| 00:36 | 改述问题，两版都答两节。原版用 `S1:`，缺少方括号，按预定规则不计为角标。 |
| 00:42 | 天天渔港案例保留原文，两次输入相同，回答均声称九点仍可点餐。 |
| 00:53 | 点开引用。指南把两个地址和一个营业时段列在一起，缺少人民路店当晚最后接单时间。应向分店核实。 |
| 01:06 | 片尾列出所用四个英文条目的作者、版本链接、中文改编说明和许可。 |

原始资料由 Wikipedia 和 Wikivoyage 贡献者撰写，中文节选、翻译、归纳与改编按 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 共享。[资料表](../datasets/open_examples_v1/README.md)列出原作和固定版本。[问答核对报告](public_case_qa.md)说明全部案例、预定规则和[模型运行记录](../datasets/open_examples_v1/case_answers.json)。历史条目不能证明门店现状，本次开发试验也无法估计线上推荐率或商业收益。

## 录制与核验

2026 年 12 月 19 日使用本机 Edge、隔离临时 PostgreSQL 和已构建的应用录制。浏览器只允许访问本次本机服务。页面复测使用实际接口，未联网查询、重新调用模型、访问业务库或发布网页。操作画面来自真实视口截图，片头、片尾、停留时间、光标、下划线和字幕经过编排。校对后用同一组截图重新编码字幕。

成片为 H.264，1920 × 1080，25 帧/秒，1,829 帧，共 5,385,738 字节。FFprobe 检出单一视频流，FFmpeg 完整解码通过。抽查 16 帧，覆盖两组问题、点击、对照、来源及片尾。

视频 SHA-256 为 `f6a58f5a7ffb29fb24dfed0eea69709904ce5afca14fd8538f0ec1310b0a1f90`。

在已安装项目依赖、浏览器、PostgreSQL、FFmpeg 与 FFprobe 的新副本中，可用以下命令复现。[录制脚本](../../apps/api/scripts/record_public_cases.py)会核对固定回答记录和实际复测请求，已有同名成片时停止。不同浏览器、字体与编码器可能造成重录文件的哈希不同。

```powershell
npm.cmd --prefix apps/web run build
& .\apps\api\.venv\Scripts\python.exe -B -X utf8 apps/api/scripts/record_public_cases.py
Get-FileHash -LiteralPath .local/goal/demo/geo-public-cases.mp4 -Algorithm SHA256
```
