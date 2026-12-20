import type { DegeoJob, DegeoReport, DegeoSource, DegeoTask, MonitorScope, ReportIssue } from "../api/degeo";
import type { Archive, Decision } from "../api/copyReview";

export function parseCopyFile(text: string): unknown {
  const parsed: unknown = JSON.parse(text);
  const serialized = JSON.stringify(parsed);
  if (/"[^"]*(?:token|api_key|password|cookie|secret|authorization)[^"]*"\s*:/i.test(serialized)
    || /"https?:\/\/[^"]*[?#@]/i.test(serialized)
    || /"acceptance_receipt":(?!null)/i.test(serialized)) {
    throw new Error("材料可能含有凭证或带参数的链接，请移除敏感信息后重试。");
  }
  return parsed;
}

export function prepareReplay(text: string, recent?: Decision) {
  const archive = parseCopyFile(text) as Archive;
  if (!archive?.material || (!!archive.preview === !!archive.records)
    || (archive.records && (!Array.isArray(archive.records) || !archive.records.length || archive.records.length > 2))) {
    throw new Error("请选择从副本审核导出的复核或诊断记录。");
  }
  const record = archive.records?.[0];
  if (archive.records?.length === 1 && record?.operation === "accept"
    && recent?.operation === "accept" && recent.acceptance_receipt
    && recent.preview_id === record.preview_id && recent.after.hash === record.after?.hash
    && recent.recorded_at === record.recorded_at && recent.review.reviewer_id === record.review?.reviewer_id) {
    record.acceptance_receipt = recent.acceptance_receipt;
  }
  return archive;
}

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
  theme_only: "有相关内容，但不足以回答完整问题",
  missing_site: "已爬官网子集未覆盖该事实",
  crawl_gap: "暂无可用证据",
  extract_gap: "官网有可核对事实，知识库缺少可用条目",
  retrieve_gap: "知识已存在，但本次检索未命中",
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
  add_monitor_sample: "核对历史监测样本",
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
  if (!available || score == null || !Number.isFinite(score)) return "暂无可用证据";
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

const words: Record<string, string> = {
  ...JOB_STATUS_LABEL, ...ACTION_LABEL, ...VERDICT_LABEL,
  pending: "待执行", done: "已完成", skipped: "已跳过", succeeded: "成功", failed: "执行失败",
  partial: "部分成功", partial_success: "部分成功", partial_failed: "部分成功", cancelled: "已取消",
  never: "尚未采集", unconfigured: "尚未配置", no_valid: "无有效样本", below_n_min: "样本不足",
  link_history: "先核历史样本",
  sufficiency: "证据充分性", sufficient: "证据充分", valid_n: "有效样本数", unconfigured_n: "未配置数量",
  mention_rate: "提及率", recommend_rate: "推荐率", official_cite_rate: "官网引用率", search_executed: "实际执行搜索",
  web_capable_succeeded_n: "联网平台成功数", search_executed_n: "实际执行搜索数", unlinked_n: "同文未关联数",
  offline_succeeded_n: "非联网成功数", "per-question": "单问", pooled: "汇总", "web-capable": "支持联网",
  not_mentioned: "没有提及品牌", mentioned_not_cited: "提及但未引用", mentioned_not_recommended: "提及但未推荐",
  monitor_weak: "监测表现有待改善", monitor: "监测", tech: "网站技术", knowledge: "知识库",
  technology: "官网技术", site_content: "官网内容", internal_kb: "系统知识库", kb: "知识库", site: "官网",
  pass: "通过", passed: "通过", fail: "未通过", warn: "需注意", warning: "需注意", ok: "正常",
  missing: "未找到", error: "出错", unavailable: "暂不可用", not_applicable: "不适用",
  pending_review: "待审核", reviewed: "已审核", verified: "已核实", approved: "审核通过", rejected: "未采纳",
  unverified: "未核实", needs_review: "需要审核", manual_review: "人工审核", draft: "草稿",
  passage: "网页段落", item: "知识条目", products: "产品", address: "地址", hours: "营业时间",
  contact: "联系方式", reputation: "口碑与评价", other: "其他", diagnosis_check: "技术检查",
  brand_name: "品牌名", introduction: "企业介绍", stores: "门店", history: "发展历程", industry: "行业",
  faq: "常见问题", franchise: "加盟合作", price: "价格",
  organic: "自然提问", brand_direct: "品牌直问", offline: "非联网对照", web: "联网平台",
  qwen: "千问", doubao: "豆包", deepseek: "DeepSeek", __tech__: "官网技术", __claim__: "事实核查",
};

// Only translate generated copy. Source excerpts, questions and research data stay verbatim.
export function plain(text?: string | null) {
  return (text || "").replace(/\b(?:per-question|web-capable|[a-zA-Z_]+)\b/g, key => Object.hasOwn(words, key) ? words[key] : key);
}

export function jobStatus(job: Pick<DegeoJob, "status" | "failed">) {
  return job.status === "completed" && job.failed > 0 ? "部分成功" : JOB_STATUS_LABEL[job.status] || plain(job.status) || "状态未知";
}

export function isRunning(job: DegeoJob) {
  return ["queued", "running", "cancelling"].includes(job.status);
}

const dateFormat = new Intl.DateTimeFormat("zh-CN", { timeZone: "Asia/Shanghai", dateStyle: "medium", timeStyle: "medium", hour12: false });
export function jobTime(iso?: string) {
  if (!iso || Number.isNaN(Date.parse(iso))) return "未记录";
  return dateFormat.format(new Date(iso));
}

export function jobRange(job: DegeoJob) {
  return job.range_label || (job.batch_id ? "选定监测批次" : "全部已存监测");
}

const percent = new Intl.NumberFormat("zh-CN", { style: "percent", maximumFractionDigits: 2 });
export function rate(value?: number | null, n?: number | null) {
  if (n == null || n <= 0 || value == null || !Number.isFinite(value)) return "—";
  return percent.format(value);
}

export function scopeOf(report: DegeoReport = {}): MonitorScope {
  const scope = report.merchant_view?.monitor_scope;
  const sections = report.sections;
  const overview = sections?.geo_overview;
  const platforms = scope?.platforms ?? sections?.platform_monitor;
  return {
    valid_n: overview?.valid_n,
    visibility_score: overview?.visibility_score,
    ...platforms?.web,
    ...sections?.valid_n_scope,
    ...scope,
    platforms,
  };
}

export function platformList(scope: MonitorScope) {
  const names = scope.platform_names?.length ? scope.platform_names : Object.keys(scope.platforms?.by_platform ?? {});
  return names.map(plain).join("、") || "未记录";
}

export function snapshotTasks(report: DegeoReport = {}) {
  const fixes = report.merchant_view?.recommended_fixes;
  const legacy = report.sections?.executable_tasks;
  const tasks = [fixes?.technology, fixes?.site_content, fixes?.internal_kb, fixes?.investigate].flatMap(rows => rows ?? []);
  if (tasks.length) return tasks;
  const older = [legacy?.A, legacy?.B, legacy?.C].flatMap(rows => rows ?? []);
  return older.length ? older : report.sections?.priorities ?? [];
}

// A task can be merged across jobs. Never import later conclusions, evidence or priorities into a saved report.
export function withLiveStatus(task: DegeoTask, live?: DegeoTask) {
  if (!live || !task.id || live.id !== task.id || (task.merchant_id && live.merchant_id !== task.merchant_id)) return task;
  return { ...task, status: live.status, status_label: live.status_label };
}

export function scenesOf(item: DegeoTask) {
  const scenes = [...(item.contributing_scenes ?? []), ...(item.extra?.contributing_scenes ?? []),
    ...(item.contributions ?? []).map(row => row.scene), item.scene];
  return [...new Set(scenes.filter(scene => scene && !scene.startsWith("__")))];
}

export function questionsOf(item: DegeoTask) {
  return [...new Set([...(item.contributing_questions ?? []), ...(item.extra?.contributing_questions ?? []),
    ...(item.contributions ?? []).map(row => row.question), item.consumer_need].filter(Boolean))];
}

export const emptyFilters = { type: "", priority: "", status: "", scene: "", search: "" };
const priorityOrder = { 高: 3, 中: 2, 低: 1 };
export function compareTasks(a: DegeoTask, b: DegeoTask) {
  // The numeric peak is a tie-breaker, not the merchant's readiness/impact label.
  const level = (item: DegeoTask) => item.priority_label ? priorityOrder[item.priority_label] : 0;
  return level(b) - level(a) || (b.priority ?? -1) - (a.priority ?? -1);
}

export function matchesTask(item: DegeoTask, filters: typeof emptyFilters) {
  return (!filters.type || filters.type === item.abc)
    && (!filters.priority || filters.priority === (item.priority_label || "未分级"))
    && (!filters.status || filters.status === item.status)
    && (!filters.scene || scenesOf(item).includes(filters.scene))
    && (!filters.search.trim() || [item.title, item.description, ...questionsOf(item)].join(" ").toLowerCase().includes(filters.search.trim().toLowerCase()));
}

export function issueSources(issue: ReportIssue): DegeoSource[] {
  const sources = [...(issue.candidates ?? [])];
  for (const layer of ["site", "kb"] as const) {
    const source = issue.evidence?.[layer] ?? {
      excerpt: issue[`${layer}_excerpt`], url: issue[`${layer}_url`], kind: issue[`${layer}_kind`],
      reject: issue[`${layer}_reject`], sufficient: issue[`${layer}_sufficient`],
    };
    if (!source.excerpt && !source.url && !source.reject?.length && !source.reject_reasons?.length) continue;
    if (!sources.some(row => row.layer === layer && row.excerpt === source.excerpt && row.url === source.url
      && (row.reject_reasons ?? []).join() === (source.reject_reasons ?? source.reject ?? []).join())) {
      sources.push({ ...source, layer });
    }
  }
  return sources;
}
