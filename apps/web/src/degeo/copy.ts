export const GAP_LABEL: Record<string, string> = {
  missing_site: "已爬子集未覆盖",
  crawl_gap: "采集缺口",
  extract_gap: "抽取缺口",
  retrieve_gap: "检索缺口",
  insufficient: "证据不足",
  unknown: "无供给缺口",
};

export const VERDICT_LABEL: Record<string, string> = {
  covered: "该场景已有官网与知识库证据",
  theme_only: "只检索到主题相近段落，尚未找到可核对的事实",
  missing_site: "已爬官网子集未覆盖该事实",
  crawl_gap: "暂无可用证据",
  extract_gap: "官网已有可核对事实，知识库尚未收录",
  retrieve_gap: "库里能扫到，检索没有排上来",
  insufficient: "现有摘录还不够支持该事实",
  unknown: "现有证据还不能判定",
  no_evidence: "暂无可用证据",
};

export const ACTION_LABEL: Record<string, string> = {
  fix_reachability: "修复可访问性",
  add_https: "启用 HTTPS",
  add_robots: "补充 robots.txt",
  allow_ai_crawlers: "放行 AI 爬虫",
  add_llms_txt: "补充 llms.txt",
  add_sitemap: "补充 Sitemap",
  fix_meta: "补充标题描述",
  fix_structure: "整理标题层级",
  add_schema: "补充 Schema",
  add_citability_block: "补充可引用段落",
  recrawl: "重新采集",
  fix_extract: "检查抽取入库",
  publish_on_site: "人工发布到官网",
  clarify_entity: "核对实体关键词",
  add_monitor_sample: "补监测样本",
  investigate: "进一步调查",
  do_not_act: "本轮不行动",
};

export const NEXT_LABEL: Record<string, string> = {
  retrieve: "继续检索",
  diagnose: "对照诊断/监测",
  act: "输出动作",
  abstain: "拒答",
};

export const ABC_LABEL: Record<string, string> = {
  A: "官网优化",
  B: "系统知识库修复",
  C: "进一步调查",
};

export const GROUP_LABEL: Record<string, string> = {
  technology: "官网技术",
  site_content: "官网内容",
  internal_kb: "系统知识库（调查用，不是曝光提升）",
  investigate: "进一步调查",
};

export const JOB_STATUS_LABEL: Record<string, string> = {
  queued: "排队中",
  running: "分析中",
  cancelling: "取消中",
  cancelled: "已取消",
  completed: "已完成",
  failed: "失败",
};

export const LAYER_QUALITY_LABEL: Record<string, string> = {
  related: "检索到/主题相关",
  supports_fact: "支持所需事实",
  sufficient: "足以回答该问句",
};

export const TASK_STATUS_LABEL: Record<string, string> = {
  pending: "待处理",
  in_progress: "处理中",
  done: "已处理",
  skipped: "暂不执行",
};

export function gapHeadline(label: string, bounded?: boolean, verdict?: string) {
  if (verdict === "covered") return VERDICT_LABEL.covered;
  if (label === "crawl_gap" || verdict === "crawl_gap") return "暂无可用证据。这不是官网质量为 0，也不是整站缺失。";
  if (label === "missing_site" && bounded) return "已爬到的页面子集未覆盖该意图。采集上限 10 页，不能写成整站没有。";
  if (verdict && VERDICT_LABEL[verdict]) return VERDICT_LABEL[verdict];
  return GAP_LABEL[label] || label;
}

export function layerName(layer: string) {
  if (layer === "site") return "官网层";
  if (layer === "kb") return "知识库层";
  if (layer === "tech") return "技术诊断";
  if (layer === "monitor") return "监测";
  return layer || "其他";
}

export function formatScore(score?: number | null, available = true) {
  if (!available || score == null) return "暂无可用证据";
  return score.toFixed(2);
}

export function evidenceLayerCaption(layer?: Record<string, unknown> | null, name = "摘录") {
  const ev = layer || {};
  const excerpt = String(ev.excerpt || "").trim();
  const reject = Array.isArray(ev.reject) ? ev.reject.map((item) => String(item)).filter(Boolean) : [];
  const retrieved = Boolean(ev.retrieved) || Boolean(excerpt) || Boolean(ev.kind) || Boolean(ev.url);
  if (!retrieved) {
    return `${name}：未检索到摘录`;
  }
  const supports = ev.supports_claim === true || ev.role === "supports";
  if (!supports || ev.role === "rejected" || reject.length) {
    const why = reject.length ? reject.join("；") : String(ev.note || "已检索到正文，但未采纳为支持该结论的证据。");
    return `${name}（已检索，未采纳为支持该结论的证据）：${excerpt} 未采纳原因：${why}`;
  }
  return `${name}（支持该结论）：${excerpt}`;
}
