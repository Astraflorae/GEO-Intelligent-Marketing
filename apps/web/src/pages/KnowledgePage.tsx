import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useMemo, useState } from "react";
import {
  createItem,
  clearLibrary,
  deleteItem,
  deleteItems,
  deleteJob,
  cancelJob,
  getJob,
  getKnowledgeGraph,
  getLibrary,
  listConflicts,
  listItems,
  listJobs,
  retryFailedJob,
  reviewItems,
  startJob,
  updateItem,
  type CrawlJob,
  type KnowledgeConflict,
  type KnowledgeItem,
  type KnowledgeGraphPayload,
  type KnowledgeLibrary,
} from "../api/knowledge";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ease, knowledgeMotion } from "../motion";
import { useMerchant } from "../store";
import { KnowledgeGraph } from "../visual/kg/KnowledgeGraph";
import { PageFrame } from "../visual/PageFrame";

const REVIEW_BATCH = 100;
type ReviewGroup = { label: string; ids: string[]; page: number };

type KnowledgeDialog =
  | { kind: "item"; item: KnowledgeItem }
  | { kind: "batch" }
  | { kind: "review"; status: KnowledgeItem["review_status"] }
  | { kind: "clear"; scope: "items" | "passages" | "crawls" | "all" }
  | { kind: "job"; jobId: string };

const TIER_LABEL: Record<number, string> = {
  1: "已确认事实",
  2: "官网高可信未确认",
  3: "来源不明/过期/冲突",
  4: "已拒绝",
};

const REVIEW: Record<KnowledgeItem["review_status"], string> = {
  pending: "待审核",
  confirmed: "已确认",
  rejected: "已拒绝",
  needs_review: "需要核实",
};

const SOURCE: Record<string, string> = {
  official_site: "官网",
  same_brand_host: "同品牌主机",
  manual: "手工",
  off_site: "站外",
  unknown: "未知来源",
};

function modeLabel(mode: string) {
  if (mode === "rendered") return "动态渲染";
  if (mode === "render_failed") return "渲染未完成";
  if (mode === "static") return "静态提取";
  return "";
}

export function KnowledgePage() {
  const { merchantId } = useMerchant();
  return <MerchantKnowledge key={merchantId} />;
}

function MerchantKnowledge() {
  const reduce = useReducedMotion();
  const { merchantId, merchant } = useMerchant();
  const [library, setLibrary] = useState<KnowledgeLibrary | null>(null);
  const [job, setJob] = useState<CrawlJob | null>(null);
  const [jobs, setJobs] = useState<CrawlJob[]>([]);
  const [items, setItems] = useState<KnowledgeItem[]>([]);
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");
  const [attentionOnly, setAttentionOnly] = useState(true);
  const [query, setQuery] = useState("");
  const [section, setSection] = useState("");
  const [sourceClass, setSourceClass] = useState("");
  const [freshness, setFreshness] = useState("");
  const [tier, setTier] = useState<number | "">("");
  const [conflicts, setConflicts] = useState<KnowledgeConflict[]>([]);
  const [group, setGroup] = useState<ReviewGroup | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const [graph, setGraph] = useState<KnowledgeGraphPayload | null>(null);
  const [humanOpen, setHumanOpen] = useState("");
  const [openId, setOpenId] = useState("");
  const [draft, setDraft] = useState("");
  const [manualKind, setManualKind] = useState("stores");
  const [manualContent, setManualContent] = useState("");
  const [manualEvidence, setManualEvidence] = useState("");
  const [savingManual, setSavingManual] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [dialog, setDialog] = useState<KnowledgeDialog | null>(null);
  const [dialogBusy, setDialogBusy] = useState(false);

  // Reviewing one side can close a conflict. Keep the IDs captured on entry
  // until the user returns to their original filters or switches merchant.
  const filters = useMemo(() => group
    ? { item_ids: group.ids.slice(group.page * REVIEW_BATCH, (group.page + 1) * REVIEW_BATCH) }
    : { kind, status, q: query.trim(), section: section.trim(), attention: attentionOnly && !status, source_class: sourceClass, freshness, tier: tier || undefined },
  [group, kind, status, query, section, attentionOnly, sourceClass, freshness, tier]);
  const [listed, setListed] = useState<{ filters: typeof filters; error: string } | null>(null);
  const loadingItems = !!merchantId && listed?.filters !== filters;
  const listError = !loadingItems && listed?.error;

  function changeGroup(next: ReviewGroup | null) {
    setSelected([]);
    setOpenId("");
    setHumanOpen("");
    setConfirmDelete("");
    setNotice("");
    setError("");
    setItems([]);
    setGroup(next);
    window.requestAnimationFrame(() => {
      document.getElementById(next ? "group-review" : "knowledge-filters")?.focus();
    });
  }

  useEffect(() => {
    // KnowledgePage remounts this component (including its group) for each merchant.
    if (!merchantId) return;
    let alive = true;
    const expected = merchantId;
    getLibrary(merchantId)
      .then((row) => {
        if (!alive || expected !== merchantId) return;
        setLibrary(row);
        setJob(row.latest_job);
      })
      .catch((reason: unknown) => {
        if (alive && expected === merchantId) setError(reason instanceof Error ? reason.message : "知识库没有读到。");
      });
    listJobs(merchantId)
      .then((rows) => {
        if (alive && expected === merchantId) setJobs(rows);
      })
      .catch(() => {
        if (alive && expected === merchantId) setJobs([]);
      });
    getKnowledgeGraph(merchantId)
      .then((row) => {
        if (alive && expected === merchantId) setGraph(row);
      })
      .catch(() => {
        if (alive && expected === merchantId) setGraph(null);
      });
    return () => {
      alive = false;
    };
  }, [merchantId]);

  useEffect(() => {
    if (!merchantId) return;
    let alive = true;
    const expected = merchantId;
    listItems(merchantId, filters)
      .then((rows) => {
        if (!alive || expected !== merchantId) return;
        setItems(rows);
        setListed({ filters, error: "" });
        const visible = new Set(rows.map((row) => row.id));
        setSelected((current) => current.filter((id) => visible.has(id)));
      })
      .catch((reason: unknown) => {
        if (!alive || expected !== merchantId) return;
        setItems([]);
        setSelected([]);
        setListed({ filters, error: reason instanceof Error ? reason.message : "知识条目没有读到。" });
      });
    listConflicts(merchantId)
      .then((rows) => {
        if (alive && expected === merchantId) setConflicts(rows);
      })
      .catch(() => {
        if (alive && expected === merchantId) setConflicts([]);
      });
    return () => {
      alive = false;
    };
  }, [merchantId, filters, library?.updated_at, job?.status, job?.pages_done]);

  useEffect(() => {
    if (!merchantId) return;
    getKnowledgeGraph(merchantId, job?.id)
      .then(setGraph)
      .catch(() => setGraph(null));
  }, [merchantId, job?.id, job?.pages_done, job?.status, job?.pages_running, library?.updated_at]);

  const runningId = job?.status === "running" ? job.id : "";
  useEffect(() => {
    if (!runningId) return;
    const handle = window.setInterval(() => {
      getJob(runningId)
        .then((row) => {
          setJob(row);
          setJobs((current) => current.map((item) => (item.id === row.id ? row : item)));
          if (row.status !== "running") {
            setNotice(row.status === "failed" ? row.error_message || "采集没有完成。" : row.status === "cancelled" ? "采集已停止。" : "采集已结束。");
            getLibrary(merchantId)
              .then(setLibrary)
              .catch(() => setError("采集结束后没有读到知识库。"));
            getKnowledgeGraph(merchantId, runningId).then(setGraph).catch(() => undefined);
          } else {
            getLibrary(merchantId)
              .then(setLibrary)
              .catch(() => undefined);
            getKnowledgeGraph(merchantId, runningId).then(setGraph).catch(() => undefined);
          }
        })
        .catch(() => setError("采集进度暂时没有读到。"));
    }, 700);
    return () => window.clearInterval(handle);
  }, [runningId, merchantId]);

  function begin() {
    if (!merchantId || submitting) return;
    setError("");
    setNotice("");
    setSubmitting(true);
    startJob(merchantId, { concurrency_mode: "adaptive", concurrency_target: 4 })
        .then((row) => {
        setJob(row);
        setJobs((current) => [row, ...current.filter((item) => item.id !== row.id)]);
        setNotice(row.status === "running" ? "采集已开始。进度来自后端已经处理的页面，不是预估进度。" : row.status === "failed" ? row.error_message || "采集没有完成。" : "采集已结束。");
        getKnowledgeGraph(merchantId, row.id).then(setGraph).catch(() => undefined);
      })
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "采集没有开始。"))
      .finally(() => setSubmitting(false));
  }

  function review(item: KnowledgeItem, reviewStatus: KnowledgeItem["review_status"]) {
    if (reviewing) return;
    setReviewing(true);
    setError("");
    setNotice("");
    updateItem(item.id, { review_status: reviewStatus })
      .then((row) => {
        setItems((current) => current.map((entry) => (entry.id === row.id ? row : entry)));
        setNotice(group ? `审核状态已更新为“${REVIEW[row.review_status]}”。` : `已保存为${REVIEW[row.review_status]}。`);
        return getLibrary(merchantId);
      })
      .then(setLibrary)
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "审核没有保存。"))
      .finally(() => setReviewing(false));
  }

  function saveContent(item: KnowledgeItem) {
    if (reviewing) return;
    const content = draft.trim();
    if (!content) {
      setError("知识内容不能为空。");
      return;
    }
    setReviewing(true);
    setError("");
    setNotice("");
    updateItem(item.id, { content })
      .then((row) => {
        setItems((current) => current.map((entry) => (entry.id === row.id ? row : entry)));
        setOpenId("");
        setNotice(item.review_status === "confirmed" && row.review_status === "needs_review"
          ? "修改已保存，条目已转为“需要核实”。请对照保留的原始摘录重新确认。"
          : "修改已保存。原始摘录仍留在这条知识上。");
        return getLibrary(merchantId);
      })
      .then(setLibrary)
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "修改没有保存。"))
      .finally(() => setReviewing(false));
  }

  function remove(item: KnowledgeItem) {
    setDialog({ kind: "item", item });
  }

  function removeSelected() {
    if (selected.length === 0) return;
    setDialog({ kind: "batch" });
  }

  function clearScope(scope: "items" | "passages" | "crawls" | "all") {
    if (!merchantId) return;
    setDialog({ kind: "clear", scope });
  }

  function removeJob(jobId: string) {
    setDialog({ kind: "job", jobId });
  }

  function addManual() {
    if (savingManual) return;
    const content = manualContent.trim();
    if (!merchantId || !content) {
      setError("请填写要手工录入的内容。");
      return;
    }
    setSavingManual(true);
    setError("");
    setNotice("");
    createItem({ merchant_id: merchantId, kind: manualKind, content, evidence: manualEvidence.trim() })
      .then((row) => {
        setAttentionOnly(false);
        setKind("");
        setStatus("");
        setQuery("");
        setSection("");
        setSourceClass("");
        setFreshness("");
        setTier("");
        setSelected([]);
        setItems((current) => [row, ...current.filter((item) => item.id !== row.id)]);
        setOpenId(row.id);
        setDraft(row.content);
        setHumanOpen("");
        setManualContent("");
        setManualEvidence("");
        setNotice("手工条目已保存，来源标记为手工录入。");
        window.requestAnimationFrame(() => document.getElementById("knowledge-" + row.id)?.scrollIntoView({ block: "center" }));
        return getLibrary(merchantId).then(setLibrary).catch(() => setError("条目已保存，统计暂未刷新。"));
      })
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "手工条目没有保存。"))
      .finally(() => setSavingManual(false));
  }

  function stopCrawl() {
    if (!job || job.status !== "running") return;
    cancelJob(job.id)
      .then((row) => {
        setJob(row);
        setNotice("已请求停止采集。");
      })
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "停止没有发出。"));
  }

  function retryFailed() {
    if (!job || submitting) return;
    setSubmitting(true);
    retryFailedJob(job.id)
      .then((row) => {
        setJob(row);
        setJobs((current) => [row, ...current.filter((item) => item.id !== row.id)]);
        setNotice("正在重试失败页面。");
      })
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "失败页重试没有开始。"))
      .finally(() => setSubmitting(false));
  }

  const found = job?.pages_found ?? 0;
  const done = job?.pages_done ?? 0;
  const waiting = job?.pages_wait ?? Math.max(0, found - done);
  const runningCount = job?.pages_running ?? 0;
  const okCount = job?.pages_ok ?? job?.pages.filter((page) => page.status === "ok").length ?? 0;
  const failCount = job?.pages_fail ?? job?.pages.filter((page) => page.status === "failed").length ?? 0;
  const width = found > 0 ? Math.round((done / found) * 100) : 0;
  const running = job?.status === "running";
  const elapsedSec = Math.round((job?.elapsed_ms ?? 0) / 1000);
  const etaSec = Math.round((job?.eta_ms ?? 0) / 1000);

  return (
    <motion.div variants={knowledgeMotion} initial="hidden" animate="show">
      <PageFrame
        kicker="KNOWLEDGE"
        title="商家知识库"
        lede={merchantId ? "条目来自官网摘录或手工录入。关系图只画已采集页面与冲突，不编造额外实体。" : "请先在顶栏选择一家商家。全部商家总览不混合知识库。"}
      >

      <div className="mt-8 flex flex-wrap items-end gap-3 border-b border-line pb-3">
        <p className="min-w-0 flex-1 truncate text-sm text-muted">{merchantId ? library?.site || merchant?.site || "选择商家后读取官网" : "全部商家总览不混合知识库。"}</p>
        <button type="button" disabled={!merchantId || submitting || running} onClick={begin} className="rounded-full bg-ink px-4 py-2 text-sm text-white transition-colors hover:bg-pine disabled:opacity-60">
          {running ? `采集中 ${done}/${found || "?"}` : job ? "重新采集" : "开始采集"}
        </button>
        {running ? (
          <button type="button" onClick={stopCrawl} className="rounded-full px-4 py-2 text-sm text-[#9a5a4a]">
            停止
          </button>
        ) : null}
      </div>
      {!group && error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : null}
      {!group && notice ? <p className="mt-3 text-sm text-pine" role="status">{notice}</p> : null}

      <section className="jade-glass mt-6 px-5 py-4">
        <h2 className="text-sm font-semibold text-ink">资料管理</h2>
        <p className="mt-2 text-xs leading-5 text-muted">四种操作范围不同。删除采集记录不会删除已确认知识。清空整个知识库才会同时删除结构化知识、网页正文和采集记录，商家本身仍保留。</p>
        <p className="mt-2 text-xs text-pine">结构化知识 {(library?.counts.pending ?? 0) + (library?.counts.confirmed ?? 0) + (library?.counts.rejected ?? 0) + (library?.counts.needs_review ?? 0)} 条 · 需关注 {library?.counts.attention ?? 0} 条 · 冲突 {library?.counts.conflict ?? 0} 条 · 人工已确认 {library?.counts.confirmed ?? 0} 条 · 网页正文 {library?.passage_count ?? 0} 块 · 采集 {library?.job_count ?? 0} 次</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button type="button" disabled={selected.length === 0} onClick={removeSelected} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">删除所选结构化知识</button>
          <button type="button" disabled={selected.length === 0} onClick={() => setDialog({ kind: "review", status: "confirmed" })} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">审核所选为已确认</button>
          <button type="button" disabled={selected.length === 0} onClick={() => setDialog({ kind: "review", status: "needs_review" })} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">标记所选需核实</button>
          <button type="button" disabled={selected.length === 0} onClick={() => setDialog({ kind: "review", status: "rejected" })} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">拒绝所选</button>
          <button type="button" onClick={() => clearScope("items")} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">清空结构化知识</button>
          <button type="button" onClick={() => clearScope("passages")} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">清空网页正文</button>
          <button type="button" onClick={() => clearScope("crawls")} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">清空采集历史</button>
          <button type="button" onClick={() => clearScope("all")} className="rounded-full px-3 py-1 text-xs text-[#9a5a4a]">清空整个知识库</button>
        </div>
      </section>

      <div className="mt-6 grid gap-4 md:grid-cols-[1.4fr_0.8fr]">
        <div className="jade-glass p-6">
          <div className="flex items-baseline justify-between gap-4">
            <p className="text-sm text-ink">{running ? job?.current_step || "正在等待后端返回页面" : job?.status === "failed" ? "采集没有完成" : job?.status === "cancelled" ? "采集已停止" : job?.status === "completed" ? (job.current_step && job.current_step !== "采集完成" ? job.current_step : "采集已结束") : "还没有采集"}</p>
            <p className="text-sm text-pine">发现 {found} · 完成 {okCount}</p>
          </div>
          <div className="mt-4 h-1 overflow-hidden bg-jade">
            <motion.div className="h-full bg-pine" animate={{ width: `${width}%` }} transition={{ duration: reduce ? 0 : 0.45, ease }} />
          </div>
          <p className="mt-3 text-xs text-muted">
            发现 {found} · 等待 {waiting} · 进行中 {runningCount} · 完成 {okCount} · 失败 {failCount}
            {job?.pages_skipped ? ` · 跳过 ${job.pages_skipped}` : ""}
          </p>
          {running && job?.current_url ? (
            <p className="mt-2 truncate text-xs text-pine">
              {job.current_stage || "http"} · {job.current_url}
            </p>
          ) : null}
          <p className="mt-2 text-xs text-muted">
            并发 {job?.concurrency_limit ?? 4}
            {job?.concurrency_mode ? ` · ${job.concurrency_mode === "serial" ? "串行基线" : job.concurrency_mode === "fixed" ? "固定" : "自适应"}` : ""}
            {job?.elapsed_ms ? ` · 已用 ${elapsedSec}s` : ""}
            {running && etaSec > 0 ? ` · 预计剩余 ${etaSec}s` : ""}
            {typeof job?.items_written === "number" ? ` · 已写入知识 ${job.items_written}` : ""}
          </p>
          {job?.status === "failed" || job?.status === "cancelled" ? (
            <div className="mt-4 rounded-2xl bg-jade px-4 py-3 text-sm text-ink">
              <p>{job.error_message || "采集中断。"}</p>
              <div className="mt-3 flex flex-wrap gap-3">
                <button type="button" onClick={begin} className="text-sm text-pine">重新采集</button>
                {failCount > 0 ? (
                  <button type="button" onClick={retryFailed} className="text-sm text-pine">重试失败页</button>
                ) : null}
              </div>
            </div>
          ) : null}
        </div>
        <fieldset disabled={!!group} className="grid grid-cols-2 gap-3 disabled:opacity-50">
          <button type="button" onClick={() => { setSelected([]); setAttentionOnly(true); setStatus(""); }} className={`rounded-[24px] px-4 py-4 text-left ${attentionOnly && !status ? "bg-ink text-white" : "bg-white text-ink"}`}>
            <span className="block text-2xl font-semibold">{library?.counts.attention ?? 0}</span>
            <span className="mt-1 block text-xs">需关注</span>
          </button>
          <button type="button" onClick={() => { setSelected([]); setAttentionOnly(false); setStatus(""); }} className={`rounded-[24px] px-4 py-4 text-left ${!attentionOnly && !status ? "bg-ink text-white" : "bg-white text-ink"}`}>
            <span className="block text-2xl font-semibold">{(library?.counts.pending ?? 0) + (library?.counts.confirmed ?? 0) + (library?.counts.rejected ?? 0) + (library?.counts.needs_review ?? 0)}</span>
            <span className="mt-1 block text-xs">全部</span>
          </button>
        </fieldset>
      </div>

      <section className="jade-glass mt-6 p-5 kg-frame">
        <h2 className="font-display text-lg text-ink">知识关系</h2>
        <p className="mt-1 text-xs text-muted">默认知识思维导图：商家 → 真实分类 → 实体 → 证据。采集来源图可切换。分类边与采集边分开计数，语义边为零则不画。</p>
        <div className="mt-3">
          <KnowledgeGraph merchantId={merchantId} payload={graph} categories={(library?.kinds ?? []).map((item) => ({ key: item.key, title: item.title }))} />
        </div>
      </section>

      <div id="knowledge-filters" tabIndex={-1} hidden={!!group} onChangeCapture={() => setSelected([])}>
      <div className="mt-8 flex gap-2 overflow-x-auto pb-2">
        <button type="button" onClick={() => { setSelected([]); setKind(""); }} className="relative shrink-0 rounded-full px-3 py-1 text-sm text-ink">
          {kind === "" ? <motion.span layoutId="kind-chip" className="absolute inset-0 rounded-full bg-jade" transition={{ duration: reduce ? 0 : 0.35, ease }} /> : null}
          <span className="relative">全部</span>
        </button>
        {(library?.kinds ?? []).map((item) => (
          <button key={item.key} type="button" onClick={() => { setSelected([]); setKind(item.key); }} className="relative shrink-0 rounded-full px-3 py-1 text-sm text-ink">
            {kind === item.key ? <motion.span layoutId="kind-chip" className="absolute inset-0 rounded-full bg-jade" transition={{ duration: reduce ? 0 : 0.35, ease }} /> : null}
            <span className="relative">{item.title}{item.absent ? " · 未发现" : ` · ${item.count}`}</span>
          </button>
        ))}
      </div>

      <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索知识内容" className="mt-4 w-full border-b border-line bg-transparent py-2 text-sm outline-none" />
      <input value={section} onChange={(event) => setSection(event.target.value)} placeholder="按栏目标题筛选" className="mt-2 w-full border-b border-line bg-transparent py-2 text-sm outline-none" />
      <div className="mt-3 flex flex-wrap gap-2 text-xs">
        <select value={status} onChange={(event) => { setStatus(event.target.value); setAttentionOnly(false); }} className="rounded-full bg-white px-3 py-1 text-ink">
          <option value="">审核状态</option>
          <option value="pending">待审核</option>
          <option value="confirmed">已确认</option>
          <option value="needs_review">需要核实</option>
          <option value="rejected">已拒绝</option>
        </select>
        <select value={sourceClass} onChange={(event) => setSourceClass(event.target.value)} className="rounded-full bg-white px-3 py-1 text-ink">
          <option value="">来源</option>
          <option value="official_site">官网</option>
          <option value="same_brand_host">同品牌主机</option>
          <option value="manual">手工</option>
          <option value="off_site">站外</option>
          <option value="unknown">未知来源</option>
        </select>
        <select value={freshness} onChange={(event) => setFreshness(event.target.value)} className="rounded-full bg-white px-3 py-1 text-ink">
          <option value="">时效</option>
          <option value="fresh">较新</option>
          <option value="aging">偏旧</option>
          <option value="stale">过期</option>
        </select>
        <select value={tier === "" ? "" : String(tier)} onChange={(event) => setTier(event.target.value ? Number(event.target.value) : "")} className="rounded-full bg-white px-3 py-1 text-ink">
          <option value="">准入分层</option>
          <option value="1">已确认事实</option>
          <option value="2">官网高可信未确认</option>
          <option value="3">来源不明/过期/冲突</option>
          <option value="4">已拒绝</option>
        </select>
      </div>

      <section className="mt-8">
        <h2 className="text-lg font-semibold text-ink">已采集网页</h2>
        <ul className="mt-3 divide-y divide-line">
          <AnimatePresence initial={false}>
            {(job?.pages ?? []).map((page) => (
              <motion.li key={page.id} initial={reduce ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.35, ease }} className="py-3">
                <div className="flex items-baseline justify-between gap-3">
                  <p className="truncate text-sm text-ink">{page.title || page.url}</p>
                  <span className="shrink-0 text-xs text-muted">{page.status === "ok" ? modeLabel(page.extract_mode) || "已采集" : "失败"}</span>
                </div>
                <p className={`mt-1 text-xs text-muted ${page.redirect_chain ? "break-all" : "truncate"}`}>{page.redirect_chain || page.final_url || page.url}</p>
                {page.status === "failed" ? <p className="mt-1 text-sm text-[#9a5a4a]">{page.error_message}</p> : <p className="mt-1 text-sm leading-6 text-pine">{page.summary || "这一页没有可摘录的正文。"}</p>}
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
        {job && job.pages.length === 0 ? <p className="mt-3 text-sm text-muted">{running ? "正在发现网页。" : "这次采集没有留下网页。"}</p> : null}
        {job ? (
          <div className="mt-4 flex flex-wrap gap-2">
            {jobs.length > 1
              ? jobs.map((item) => (
                  <button key={item.id} type="button" onClick={() => setJob(item)} className={`rounded-full px-3 py-1 text-xs ${job.id === item.id ? "bg-ink text-white" : "bg-white text-ink"}`}>
                    {item.status === "running" ? "进行中" : item.status === "failed" ? "未完成" : "已完成"} · {item.pages_done} 页
                  </button>
                ))
              : null}
            <button type="button" onClick={() => removeJob(job.id)} disabled={job.status === "running"} className="rounded-full px-3 py-1 text-xs text-[#9a5a4a] disabled:opacity-40">删除这次采集</button>
          </div>
        ) : null}
      </section>

      {conflicts.length > 0 ? (
        <section className="mt-10 rounded-[24px] bg-white px-5 py-4">
          <h2 className="text-lg font-semibold text-ink">冲突</h2>
          <ul className="mt-3 divide-y divide-line">
            {conflicts.map((row) => (
              <li key={row.id} className="py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm text-ink" id={"conflict-" + row.id}>{row.kind_label} · {row.item_ids.length} 条</p>
                  <button
                    type="button"
                    aria-describedby={"conflict-" + row.id}
                    disabled={!row.item_ids.length || savingManual || reviewing || dialogBusy}
                    onClick={() => changeGroup({ label: row.kind_label, ids: [...row.item_ids], page: 0 })}
                    className="rounded-full bg-ink px-4 py-2 text-xs text-white disabled:opacity-50"
                  >
                    复核这一组
                  </button>
                </div>
                <p className="mt-1 text-xs leading-5 text-pine [overflow-wrap:anywhere]">{row.normalized_values.join(" / ")}</p>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      </div>

      {group ? (
        <section id="group-review" tabIndex={-1} aria-label="冲突组复核" className="mt-8 rounded-[24px] bg-jade px-5 py-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold text-ink">复核{group.label} · 共 {group.ids.length} 条</h2>
            <button type="button" disabled={reviewing || dialogBusy} onClick={() => changeGroup(null)} className="rounded-full border border-pine px-4 py-2 text-xs text-pine disabled:opacity-50">
              退出复核，恢复筛选
            </button>
          </div>
          <p className="mt-2 text-sm leading-6 text-ink">原筛选已暂停。即使冲突解除，本组其余条目也会保留在此处，方便逐条核对。</p>
          {group.ids.length > REVIEW_BATCH ? (
            <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
              <span>第 {group.page + 1} / {Math.ceil(group.ids.length / REVIEW_BATCH)} 批，每批最多 {REVIEW_BATCH} 条。换批后清除勾选。</span>
              {[-1, 1].map((step) => (
                <button
                  type="button" key={step}
                  disabled={loadingItems || reviewing || dialogBusy || group.page + step < 0 || (group.page + step) * REVIEW_BATCH >= group.ids.length}
                  onClick={() => changeGroup({ ...group, page: group.page + step })}
                  className="rounded-full bg-white px-3 py-1 text-pine disabled:opacity-50"
                >{step < 0 ? "上一批" : "下一批"}</button>
              ))}
            </div>
          ) : null}
          {error ? <p role="alert" className="mt-2 text-sm text-[#9a5a4a]">{error}</p> : null}
          {notice ? <p role="status" className="mt-2 text-sm text-pine">{notice}</p> : null}
        </section>
      ) : null}

      <section className="mt-10">
        <h2 className="text-lg font-semibold text-ink">知识条目</h2>
        {loadingItems ? <p role="status" className="mt-2 text-sm text-pine">正在读取条目…</p> : null}
        {listError ? (
          <p role="alert" className="mt-2 text-sm text-[#9a5a4a]">
            {listError}
            {group ? <button type="button" className="ml-3 text-pine" onClick={() => changeGroup({ ...group })}>重试</button> : null}
          </p>
        ) : null}
        {group && !loadingItems && !listError && items.length < (filters.item_ids?.length ?? 0) ? (
          <p className="mt-2 text-sm text-muted">本批可查看 {items.length} 条，其余条目已移除或不可访问。</p>
        ) : null}
        <ul key={group?.page ?? "filtered"} aria-busy={loadingItems} className="mt-4 grid gap-3">
          <AnimatePresence initial={false}>
            {items.map((item) => {
              const open = openId === item.id;
              return (
                <motion.li layout key={item.id} initial={reduce ? false : { opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.4, ease }} className="rounded-[24px] bg-white px-5 py-4">
                  <div id={"knowledge-" + item.id} className="flex items-start gap-3 [overflow-wrap:anywhere]">
                    <input
                      type="checkbox"
                      disabled={loadingItems || reviewing}
                      className="mt-1"
                      checked={selected.includes(item.id)}
                      aria-label={`选择 ${item.kind_label}`}
                      onChange={() => setSelected((current) => (current.includes(item.id) ? current.filter((id) => id !== item.id) : [...current, item.id]))}
                    />
                    <button type="button" onClick={() => { setOpenId(open ? "" : item.id); setDraft(item.content); }} className="flex w-full items-start justify-between gap-4 text-left">
                    <span>
                      {group ? (
                        <>
                          <span className="mr-2 inline-block rounded-full bg-jade px-2 py-1 text-xs font-medium text-ink">{REVIEW[item.review_status]}</span>
                          <span className="text-xs text-pine">{item.kind_label} · {SOURCE[item.source_class] ?? item.source_class}{item.conflict_group_id ? " · 存在冲突" : ""}</span>
                        </>
                      ) : (
                        <span className="text-xs text-pine">{item.kind_label} · {item.section_title || "未分栏"} · {item.display_label} · {item.credibility_score} 分 · {SOURCE[item.source_class] ?? item.source_class} · {item.freshness_days} 天 · {TIER_LABEL[item.admission_tier ?? 3] ?? REVIEW[item.review_status]}</span>
                      )}
                      <span className="mt-1 block text-sm leading-6 text-ink">{item.content}</span>
                    </span>
                    <span className="shrink-0 text-xs text-muted">{open ? "收起" : "证据"}</span>
                  </button>
                  </div>
                  <AnimatePresence initial={false}>
                    {open ? (
                      <motion.div key="detail" initial={reduce ? false : { height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.35, ease }} className="overflow-hidden">
                        <div className="mt-4 border-t border-line pt-4 text-sm leading-6">
                          <p className="text-xs text-muted">来源</p>
                          <p className="break-all text-ink">{item.source_url || "没有网页来源"}</p>
                          <p className="mt-3 text-xs text-muted">原始摘录</p>
                          <p className="text-pine">{item.evidence}</p>
                          <label htmlFor={"edit-" + item.id} className="mt-4 block text-xs text-muted">修改内容</label>
                          {item.review_status === "confirmed" ? <p className="text-xs text-muted">修改已确认的内容后，需要重新核实。</p> : null}
                          <textarea id={"edit-" + item.id} value={draft} onChange={(event) => setDraft(event.target.value)} className="mt-1 w-full rounded-2xl bg-jade px-3 py-2 text-sm text-ink outline-none" rows={3} />
                          {item.credibility_reasons?.length ? (
                            <div className="mt-3">
                              <p className="text-xs text-muted">分数说明</p>
                              <ul className="mt-1 text-xs text-pine">
                                {item.credibility_reasons.map((row) => (
                                  <li key={row.code}>{row.code} {row.delta > 0 ? "+" : ""}{row.delta}</li>
                                ))}
                              </ul>
                            </div>
                          ) : null}
                          <div className="mt-3 flex flex-wrap gap-2">
                            <button type="button" disabled={reviewing || loadingItems} onClick={() => saveContent(item)} className="rounded-full bg-ink px-3 py-1 text-xs text-white disabled:opacity-50">保存修改</button>
                            <button type="button" onClick={() => remove(item)} className="rounded-full px-3 py-1 text-xs text-[#9a5a4a]">{confirmDelete === item.id ? "确认删除" : "删除"}</button>
                            <button type="button" onClick={() => setHumanOpen((current) => (current === item.id ? "" : item.id))} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">{humanOpen === item.id ? "收起人工标记" : "人工标记"}</button>
                          </div>
                          {humanOpen === item.id ? (
                            <fieldset disabled={reviewing || loadingItems} className="mt-2 flex flex-wrap gap-2 disabled:opacity-50">
                              <button type="button" onClick={() => review(item, "confirmed")} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">确认</button>
                              <button type="button" onClick={() => review(item, "needs_review")} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">需核实</button>
                              <button type="button" onClick={() => review(item, "rejected")} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">拒绝</button>
                              <button type="button" onClick={() => review(item, "pending")} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">待审核</button>
                              {reviewing ? <span role="status" className="text-xs text-muted">正在保存…</span> : null}
                            </fieldset>
                          ) : null}
                        </div>
                      </motion.div>
                    ) : null}
                  </AnimatePresence>
                </motion.li>
              );
            })}
          </AnimatePresence>
        </ul>
        {!group && !loadingItems && !listError && items.length === 0 ? <p className="mt-4 text-sm text-muted">{kind && library?.kinds.find((item) => item.key === kind)?.absent ? "这个分类还没有可靠来源，没有生成条目。" : "当前筛选下没有知识条目。"}</p> : null}
      </section>

      <section hidden={!!group} className="mt-10 rounded-[28px] bg-jade p-6">
        <h2 className="text-lg font-semibold text-ink">手工录入</h2>
        <p className="mt-2 text-sm text-pine">只保存你写下的内容，不会替你补全其他字段。</p>
        <fieldset disabled={savingManual} className="min-w-0">
        <div className="mt-4 flex flex-wrap gap-3">
          <select aria-label="录入类别" value={manualKind} onChange={(event) => setManualKind(event.target.value)} className="bg-transparent text-sm text-ink outline-none">
            {(library?.kinds ?? []).map((item) => (
              <option key={item.key} value={item.key}>{item.title}</option>
            ))}
          </select>
          <input aria-label="知识内容" value={manualContent} onChange={(event) => setManualContent(event.target.value)} placeholder="知识内容" className="min-w-0 basis-56 grow bg-transparent text-sm outline-none" />
        </div>
        <input aria-label="备注，可选" value={manualEvidence} onChange={(event) => setManualEvidence(event.target.value)} placeholder="备注，可选" className="mt-3 w-full bg-transparent text-sm outline-none" />
        <button type="button" onClick={addManual} className="mt-4 rounded-full bg-ink px-4 py-2 text-sm text-white">{savingManual ? "正在保存…" : "保存条目"}</button>
        </fieldset>
      </section>
      <ConfirmDialog
        open={dialog?.kind === "item"}
        title="删除这条知识"
        body={dialog?.kind === "item" && dialog.item.review_status === "confirmed" ? "将删除这一条已确认的结构化知识。网页正文和采集记录不会删除。" : "将删除这一条结构化知识。网页正文和采集记录不会删除。"}
        deleted={["所选结构化知识"]}
        kept={["网页正文", "采集记录", "商家"]}
        danger={dialog?.kind === "item" && dialog.item.review_status === "confirmed"}
        secondConfirm={dialog?.kind === "item" && dialog.item.review_status === "confirmed"}
        confirmLabel="删除"
        busy={dialogBusy}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          if (dialog?.kind !== "item") return;
          const item = dialog.item;
          setDialogBusy(true);
          deleteItem(item.id)
            .then(() => {
              setItems((current) => current.filter((entry) => entry.id !== item.id));
              setSelected((current) => current.filter((id) => id !== item.id));
              setConfirmDelete("");
              setNotice("这条结构化知识已删除。网页正文和采集记录仍保留。");
              setDialog(null);
              return getLibrary(merchantId);
            })
            .then(setLibrary)
            .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "删除没有完成。"))
            .finally(() => setDialogBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog?.kind === "batch"}
        title="删除所选知识"
        body={`将删除 ${selected.length} 条结构化知识，其中已确认 ${items.filter((item) => selected.includes(item.id) && item.review_status === "confirmed").length} 条。不会删除网页正文和采集记录。`}
        deleted={["所选结构化知识"]}
        kept={["网页正文", "采集记录", "商家"]}
        phrase={items.some((item) => selected.includes(item.id) && item.review_status === "confirmed") ? "确认清空" : undefined}
        danger
        secondConfirm
        confirmLabel="删除所选"
        busy={dialogBusy}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          const confirmed = items.filter((item) => selected.includes(item.id) && item.review_status === "confirmed").length;
          setDialogBusy(true);
          deleteItems(selected, confirmed ? "确认清空" : "")
            .then((result) => {
              setItems((current) => current.filter((item) => !selected.includes(item.id)));
              setSelected([]);
              setNotice(`已删除 ${result.deleted} 条结构化知识，其中已确认 ${result.confirmed} 条。网页正文和采集记录仍保留。`);
              setDialog(null);
              return getLibrary(merchantId);
            })
            .then(setLibrary)
            .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "批量删除没有完成。"))
            .finally(() => setDialogBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog?.kind === "clear"}
        title="清空知识资料"
        body={
          dialog?.kind === "clear"
            ? {
                items: "将删除这个商家的全部结构化知识，包括已确认条目。网页正文和采集记录保留。",
                passages: "将删除这个商家的全部网页正文。结构化知识（含已确认）和采集记录保留。",
                crawls: "将删除这个商家的全部采集记录和页面摘要。结构化知识（含已确认）保留。网页正文保留，只是不再指向这些采集。",
                all: "将清空这个商家的整个知识库，包括结构化知识、网页正文和采集记录。商家本身保留。",
              }[dialog.scope]
            : ""
        }
        phrase={dialog?.kind === "clear" && dialog.scope === "all" ? "清空知识库" : "确认清空"}
        danger
        secondConfirm
        confirmLabel="确认清空"
        busy={dialogBusy}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          if (dialog?.kind !== "clear" || !merchantId) return;
          const scope = dialog.scope;
          const expected = scope === "all" ? "清空知识库" : "确认清空";
          setDialogBusy(true);
          clearLibrary(merchantId, scope, expected)
            .then((result) => {
              setNotice(result.note);
              setSelected([]);
              setJob(null);
              setDialog(null);
              return Promise.all([getLibrary(merchantId), listJobs(merchantId), listItems(merchantId, filters)]);
            })
            .then(([libraryRow, jobRows, itemRows]) => {
              setLibrary(libraryRow);
              setJobs(jobRows);
              setJob(libraryRow.latest_job);
              setItems(itemRows);
            })
            .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "清空没有完成。"))
            .finally(() => setDialogBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog?.kind === "review"}
        title="审核所选知识"
        body={
          dialog?.kind === "review"
            ? `只审核已勾选的 ${selected.length} 条，不会把全部待审标为已确认。本次操作：${REVIEW[dialog.status]}。`
            : ""
        }
        phrase={dialog?.kind === "review" && dialog.status === "confirmed" ? "确认审核所选条目" : undefined}
        danger={dialog?.kind === "review" && dialog.status === "confirmed"}
        secondConfirm={dialog?.kind === "review" && dialog.status === "confirmed"}
        confirmLabel="审核所选"
        busy={dialogBusy}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          if (dialog?.kind !== "review") return;
          const reviewStatus = dialog.status;
          setDialogBusy(true);
          reviewItems(selected, reviewStatus, reviewStatus === "confirmed" ? "确认审核所选条目" : "")
            .then((result) => {
              setNotice(`已更新 ${result.updated} 条为${REVIEW[reviewStatus]}。未勾选的待审条目未改动。`);
              setSelected([]);
              setDialog(null);
              return Promise.all([getLibrary(merchantId), listItems(merchantId, filters)]);
            })
            .then(([libraryRow, itemRows]) => {
              setLibrary(libraryRow);
              setItems(itemRows);
            })
            .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "批量审核没有完成。"))
            .finally(() => setDialogBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog?.kind === "job"}
        title="删除采集记录"
        body="只删除这一次采集记录和当时的页面摘要。结构化知识会保留，已确认的知识不会删除。网页正文会保留，只是不再指向这次采集。"
        deleted={["这次采集任务与页面摘要"]}
        kept={["结构化知识", "网页正文", "商家"]}
        danger
        confirmLabel="删除采集"
        busy={dialogBusy}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          if (dialog?.kind !== "job") return;
          setDialogBusy(true);
          deleteJob(dialog.jobId)
            .then(() => {
              setNotice("这次采集记录已删除。结构化知识和网页正文仍保留。");
              setDialog(null);
              return Promise.all([listJobs(merchantId), getLibrary(merchantId)]);
            })
            .then(([jobRows, libraryRow]) => {
              setJobs(jobRows);
              setLibrary(libraryRow);
              setJob(libraryRow.latest_job);
            })
            .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "采集记录没有删除。"))
            .finally(() => setDialogBusy(false));
        }}
      />
      </PageFrame>
    </motion.div>
  );
}
