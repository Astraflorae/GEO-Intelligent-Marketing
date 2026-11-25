"""把单项结果写成可执行的建议。建议只描述技术改动。"""

SUGGESTIONS: dict[tuple[str, str], str] = {
    ("reachability", "fail"): "先确认网址能在浏览器打开，并返回 200 一类的成功状态。诊断不能代替服务器修复。",
    ("reachability", "unable"): "这次没有取回网页。请检查域名、证书、防火墙和超时后再诊断，不要把未完成的请求当成检测结论。",
    ("reachability", "warn"): "页面声明了 noindex 或类似限制。网站本身可以打开，但部分搜索引擎会减少收录。",
    ("https", "fail"): "把网站转到 HTTPS，并让 HTTP 地址跳到 HTTPS。",
    ("https", "unable"): "网页没有取回，无法确认最终地址是不是 HTTPS。",
    ("robots", "warn"): "可以增加 robots.txt，写明允许或限制哪些爬虫。没有这个文件时协议默认允许抓取，并不等于 AI 不能访问网站。",
    ("robots", "unable"): "这次没读到 robots.txt，不能判断爬虫规则。请稍后重试，不要把它写成已经封禁。",
    ("robots", "fail"): "robots.txt 返回了成功状态，但内容不像规则文件。请改成纯文本规则。",
    ("ai_crawlers", "warn"): "如果希望这些 AI 爬虫抓取，请在 robots.txt 里用对应的 User-agent 明确 Allow。限制训练爬虫不会自动阻止搜索型爬虫。",
    ("ai_crawlers", "fail"): "列出的 AI 爬虫都被 Disallow。若希望被搜索型产品抓取，至少放行 OAI-SearchBot、Claude-SearchBot、PerplexityBot 或 Googlebot 中你需要的那些。",
    ("ai_crawlers", "unable"): "没有可读的 robots.txt，不能判断 AI 爬虫是否被允许。",
    ("llms", "warn"): "llms.txt 不是强制标准。缺少它只说明没有这份索引，不能解释为 AI 无法访问网站。需要时再在网站根目录提供 /llms.txt。",
    ("llms", "pass"): "可以继续用标题和链接把 llms.txt 写成一份简短索引，但它仍然不是访问网站的前提。",
    ("sitemap", "warn"): "在 robots.txt 中声明 Sitemap，或提供可访问的 /sitemap.xml。缺少 Sitemap 不会让网站变成无法访问。",
    ("sitemap", "unable"): "声明了 Sitemap，但这次没有取回。请检查该地址是否公开、是否返回 XML。",
    ("meta", "fail"): "补上非空的 title。标题是页面最基本的识别信息。",
    ("meta", "warn"): "补上清楚的 meta description，用一两句话说明页面提供什么。标题过短、过长或描述缺失都只影响摘要质量。",
    ("structure", "warn"): "保留一个明确的 H1，并用 H2 划分小节。不要只用图片表达主要信息。",
    ("structure", "fail"): "页面没有可读的标题层级。请用 H1 写出主题，再用 H2 组织段落。",
    ("schema", "warn"): "为机构或网站补充 Schema.org JSON-LD，至少包含类型、名称和网址。没有结构化数据不等于爬虫不能读取可见正文。",
    ("schema", "pass"): "结构化数据已能识别。让名称、网址和可见标题保持一致即可。",
    ("citability", "warn"): "增加可复制的正文、具体数字，以及列表或表格。短页面仍可被访问，只是可供引用的原文较少。",
    ("citability", "fail"): "几乎没有可提取的正文。请先提供文字内容，再考虑结构化数据。",
    ("citability", "unable"): "网页没有取回或不是 HTML，无法评估正文。",
}


def suggestion(key: str, status: str) -> str:
    return SUGGESTIONS.get((key, status), "")
