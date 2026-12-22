import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { compareReports, createReport, diagnosisRules, getReport, listReports, type DiagnosisCheck, type DiagnosisCompare, type DiagnosisReport, type DiagnosisRules } from "../api/diagnosis";
import { ScoreRing } from "../components/ScoreRing";
import { isForeignReport } from "../metrics";
import { diagnosisMotion, ease } from "../motion";
import { useMerchant } from "../store";
import { PageFrame } from "../visual/PageFrame";

const STATUS_LABEL = { pass: "通过", warn: "警告", fail: "失败", unable: "无法检测" };

function historyMode(mode: string) {
  if (mode === "rendered") return " · 动态渲染";
  if (mode === "static") return " · 静态提取";
  if (mode === "render_failed") return " · 渲染未完成";
  return "";
}

function extractNote(report: DiagnosisReport) {
  if (report.extract_mode === "static") return "提取方式：静态 HTML。";
  if (report.extract_mode === "render_failed") return "提取方式：动态渲染未完成。失败不能说明网站没有内容。";
  if (report.extract_mode !== "rendered") return "";
  const elapsed = report.extract_evidence["耗时毫秒"];
  const timing = typeof elapsed === "number" ? `耗时 ${elapsed} 毫秒。` : "";
  const rows = report.extract_evidence["对比"];
  const compared = Array.isArray(rows)
    ? rows
        .map((row) => {
          if (!row || typeof row !== "object") return "";
          const item = row as Record<string, unknown>;
          return `${String(item["项目"])} ${String(item["静态分"])}→${String(item["渲染分"])}`;
        })
        .filter(Boolean)
        .join("，")
    : "";
  return `提取方式：动态渲染。${timing}${compared ? `同一规则下，静态提取与渲染结果：${compared}。` : ""}`;
}

function evidenceLines(evidence: Record<string, unknown>) {
  return Object.entries(evidence)
    .filter(([, value]) => value !== "" && value !== null && !(Array.isArray(value) && value.length === 0))
    .map(([key, value]) => `${key}：${typeof value === "string" || typeof value === "number" ? value : JSON.stringify(value)}`);
}

export function DiagnosisPage() {
  const { merchantId } = useMerchant();
  return <MerchantDiagnosis key={merchantId} />;
}

function MerchantDiagnosis() {
  const reduce = useReducedMotion();
  const { merchantId, merchant } = useMerchant();
  const [draft, setDraft] = useState<string | null>(null);
  const url = draft ?? merchant?.site ?? "";
  const selection = useRef(0);
  const comparisonRequest = useRef(0);
  const [rules, setRules] = useState<DiagnosisRules | null>(null);
  const [reports, setReports] = useState<DiagnosisReport[]>([]);
  const [activeId, setActiveId] = useState("");
  const report = reports.find((row) => row.id === activeId);
  const [compareWith, setCompareWith] = useState("");
  const [comparison, setComparison] = useState<DiagnosisCompare | null>(null);
  const [openKey, setOpenKey] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [listError, setListError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const foreign = isForeignReport(report?.merchant_id, merchantId);

  useEffect(() => {
    diagnosisRules()
      .then(setRules)
      .catch(() => setRules(null));
  }, []);

  useEffect(() => {
    let alive = true;
    listReports(merchantId)
      .then((rows) => {
        if (!alive) return;
        const history = rows.filter((row) => !merchantId || row.merchant_id === merchantId);
        // A newly created report may have arrived ahead of the initial history.
        setReports((current) => [...current, ...history.filter((row) => !current.some((r) => r.id === row.id))]);
        setActiveId((id) => id || history[0]?.id || "");
      })
      .catch(() => {
        if (alive) setListError("历史报告暂时无法读取。");
      });
    return () => { alive = false; };
  }, [merchantId]);

  const running = report?.status === "running";
  useEffect(() => {
    if (!activeId) return;
    let alive = true;
    let pending = false;
    const refresh = () => {
      if (pending) return;
      pending = true;
      getReport(activeId)
        .then((row) => {
          if (!alive) return;
          if (row.id !== activeId || (merchantId && row.merchant_id !== merchantId)) {
            throw new Error("报告与当前选择不一致。");
          }
          setReports((current) => current.map((item) => item.id === activeId ? row : item));
        })
        .catch(() => {
          if (alive) setError(running ? "诊断进度暂时没有读到。" : "这份诊断报告没有读到。");
        })
        .finally(() => { pending = false; });
    };
    refresh();
    const handle = running ? window.setInterval(refresh, 700) : undefined;
    return () => {
      alive = false;
      window.clearInterval(handle);
    };
  }, [activeId, merchantId, running]);

  function resetComparison(id = "") {
    comparisonRequest.current++;
    setCompareWith(id);
    setComparison(null);
    setError("");
  }

  function selectReport(id: string) {
    selection.current++;
    resetComparison();
    setNotice("");
    setOpenKey("");
    setActiveId(id);
  }

  const catalog = rules?.checks ?? [];
  const arrived = new Map((report?.checks ?? []).map((item) => [item.key, item]));
  const rows = catalog.length ? catalog.map((item) => ({ ...item, check: arrived.get(item.key) ?? null })) : (report?.checks ?? []).map((item) => ({ key: item.key, title: item.title, max_score: item.max_score, check: item }));
  const finished = report?.status === "completed" && report.score !== null;
  const doneCount = report?.checks.length ?? 0;
  const totalCount = catalog.length || Math.max(doneCount, 1);

  function start(targetUrl = url, targetMerchant = merchantId) {
    if (submitting) return;
    const expected = selection.current;
    resetComparison();
    setNotice("");
    setSubmitting(true);
    createReport({ merchant_id: targetMerchant || undefined, url: targetUrl.trim() })
      .then((row) => {
        if ((row.merchant_id ?? "") !== targetMerchant) throw new Error("新报告与所选商家不一致。");
        setReports((current) => [row, ...current.filter((item) => item.id !== row.id)]);
        if (selection.current !== expected) return;
        selectReport(row.id);
        setNotice("诊断已开始。进度来自后端已经完成的检查。");
      })
      .catch((reason: unknown) => {
        if (selection.current === expected) setError(reason instanceof Error ? reason.message : "诊断没有开始。");
      })
      .finally(() => setSubmitting(false));
  }

  function showCompare() {
    if (!report || !compareWith || compareWith === report.id || report.status !== "completed") return;
    resetComparison(compareWith);
    const request = comparisonRequest.current;
    compareReports(report.id, compareWith)
      .then((result) => {
        if (request !== comparisonRequest.current) return;
        if (result.left.id !== report.id || result.right.id !== compareWith ||
            result.left.merchant_id !== report.merchant_id ||
            result.right.merchant_id !== reports.find((item) => item.id === compareWith)?.merchant_id) {
          throw new Error("报告与当前选择不一致，请重新选择。");
        }
        setComparison(result);
      })
      .catch((reason: unknown) => {
        if (request === comparisonRequest.current) setError(reason instanceof Error ? reason.message : "对比没有完成。");
      });
  }

  return (
    <motion.div variants={diagnosisMotion} initial="hidden" animate="show" className="grid gap-10 lg:grid-cols-[1fr_260px]">
      <PageFrame kicker="DIAGNOSIS" title="网站诊断" lede={rules?.disclaimer ?? "这是网站技术评分，不等于真实 AI 推荐率。用顶栏切换商家后再开始诊断。"}>
        <div className="mt-8 flex flex-wrap items-end gap-3 border-b border-line pb-3">
          <input
            value={url}
            onChange={(event) => setDraft(event.target.value)}
            placeholder="https://"
            className="min-w-[240px] flex-1 bg-transparent text-lg outline-none"
          />
          <button type="button" disabled={submitting || report?.status === "running"} onClick={() => start()} className="rounded-full bg-ink px-4 py-2 text-sm text-white transition-colors hover:bg-pine disabled:opacity-60">
            {report?.status === "running" ? "诊断中" : "开始诊断"}
          </button>
        </div>
        {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : null}
        {foreign ? (
          <p className="mt-3 text-sm text-[#8a7048]" role="status">
            正在查看的历史报告属于 {report?.merchant_name || "其他商家"}，不是当前选择的 {merchant?.name || "商家"}。分数不能当作当前商家结果。
          </p>
        ) : null}
        {!merchantId ? <p className="mt-3 text-xs text-muted">全部商家会列出各家自己的报告，并标明所属商家。诊断请先在顶栏选一家。</p> : null}
        {notice ? <p className="mt-3 text-sm text-pine" role="status">{notice}</p> : null}
        <p className="mt-3 text-xs text-muted">{report?.status === "running" ? report.current_step || "正在等待后端返回第一项结果" : report?.status === "failed" ? report.error_message || "诊断没有完成。" : "每一项都等后端写入后再出现。"}</p>

        <div className="mt-6 h-1 overflow-hidden bg-jade">
          <motion.div className="h-full bg-pine" animate={{ width: `${Math.round((doneCount / totalCount) * 100)}%` }} transition={{ duration: reduce ? 0 : 0.45, ease }} />
        </div>

        <div className="mt-8 grid items-center gap-8 md:grid-cols-[180px_1fr]">
          <div className="jade-glass p-4">
            {finished && !foreign ? <ScoreRing score={report.score ?? 0} /> : <p className="py-3 text-center text-4xl font-semibold text-ink">—</p>}
            <p className="mt-2 text-center text-xs tracking-[0.16em] text-pine">{finished ? `${report?.band_label} · 技术分` : "等待真实结果"}</p>
          </div>
          <ul className="jade-glass space-y-4 p-5">
            {rows.map((item) => {
              const check = item.check;
              const width = check ? `${Math.round((check.score / Math.max(check.max_score, 1)) * 100)}%` : "0%";
              const active = report?.status === "running" && !check && report.current_step.includes(item.title);
              return (
                <li key={item.key}>
                  <div className="mb-1 flex justify-between gap-3 text-sm">
                    <span>{item.title}</span>
                    <span className="text-muted">{check ? `${check.score}/${check.max_score}` : active ? "正在检测" : ""}</span>
                  </div>
                  <div className="h-1 overflow-hidden bg-jade">
                    <motion.div className="h-full bg-pine" animate={{ width }} transition={{ duration: reduce ? 0 : 0.7, ease }} />
                  </div>
                </li>
              );
            })}
          </ul>
        </div>

        {report?.summary ? <p className="mt-8 max-w-2xl text-sm leading-6 text-pine">{report.summary}</p> : null}
        {report && extractNote(report) ? <p className="mt-3 max-w-2xl text-xs leading-5 text-muted">{extractNote(report)}</p> : null}
        {report?.status === "failed" ? (
          <button type="button" onClick={() => start(report.requested_url, report.merchant_id ?? "")} className="mt-4 text-sm text-pine">重试这次诊断</button>
        ) : null}

        <ul key={activeId} className="mt-8 border-t border-line">
          <AnimatePresence initial={false}>
            {(report?.checks ?? []).map((item) => (
              <CheckRow key={item.id} item={item} open={openKey === item.key} reduce={reduce} onToggle={() => setOpenKey((current) => (current === item.key ? "" : item.key))} />
            ))}
          </AnimatePresence>
        </ul>

        {comparison ? (
          <div className="mt-8 border-t border-gold/70 pt-4">
            <p className="text-sm text-ink">当前报告（{comparison.left.merchant_name || comparison.left.requested_url}）→ 对照报告（{comparison.right.merchant_name || comparison.right.requested_url}），右侧减左侧。</p>
            <ul className="mt-3 space-y-2">
              {comparison.deltas.map((item) => (
                <li key={item.key} className="flex justify-between text-sm">
                  <span>{item.title}</span>
                  <span className="text-muted">{item.left_score} → {item.right_score ?? "—"}（{item.delta === null ? "—" : item.delta > 0 ? `+${item.delta}` : item.delta}）</span>
                </li>
              ))}
            </ul>
            <p className="mt-3 text-sm text-pine">综合分 {comparison.left.score} → {comparison.right.score}</p>
          </div>
        ) : null}
      </PageFrame>
      <aside className="jade-glass h-fit p-5">
        <h2 className="text-sm font-semibold text-ink">历史</h2>
        {listError ? <p className="mt-3 text-sm text-[#9a5a4a]">{listError}</p> : null}
        <ul className="mt-4 space-y-4">
          {reports.length === 0 ? <li className="text-sm text-muted">完成后出现在这里。</li> : null}
          <AnimatePresence initial={false}>
            {reports.map((item) => (
              <motion.li key={item.id} initial={reduce ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.35, ease }} className="border-t border-gold/70 pt-3 text-sm">
                <button type="button" aria-pressed={activeId === item.id} onClick={() => selectReport(item.id)} className="w-full text-left">
                  <p className="truncate text-ink">{!merchantId && item.merchant_name ? item.merchant_name + " · " : ""}{item.requested_url}</p>
                  <p className="mt-1 text-pine">{item.status === "completed" ? `${item.score} · ${item.band_label}${historyMode(item.extract_mode)}` : item.status === "running" ? item.current_step || "诊断中" : "未完成"}</p>
                </button>
              </motion.li>
            ))}
          </AnimatePresence>
        </ul>
        {reports.filter((item) => item.status === "completed" && item.id !== report?.id).length > 0 && report?.status === "completed" ? (
          <div className="mt-6">
            <p className="text-xs text-muted">对比</p>
            <select value={compareWith} onChange={(event) => resetComparison(event.target.value)} className="mt-2 w-full border-b border-line bg-transparent py-1 text-xs outline-none">
              <option value="">选择另一份报告</option>
              {reports.filter((item) => item.status === "completed" && item.id !== report.id).map((item) => (
                <option key={item.id} value={item.id}>{!merchantId ? (item.merchant_name || item.requested_url) + " · " : ""}{item.score} · {new Date(item.created_at).toLocaleString("zh-CN")}</option>
              ))}
            </select>
            <button type="button" disabled={!compareWith} onClick={showCompare} className="mt-3 text-xs text-pine">查看分数变化</button>
          </div>
        ) : null}
      </aside>
    </motion.div>
  );
}

function CheckRow({ item, open, reduce, onToggle }: { item: DiagnosisCheck; open: boolean; reduce: boolean | null; onToggle: () => void }) {
  const tone = item.status === "fail" ? "text-[#9a5a4a]" : item.status === "warn" ? "text-[#8a7048]" : item.status === "unable" ? "text-muted" : "text-pine";
  return (
    <motion.li initial={reduce ? false : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4, ease }} className="diagnosis-row border-b border-line py-3">
      <button type="button" onClick={onToggle} className="flex w-full items-start justify-between gap-4 text-left">
        <span>
          <span className="block text-sm text-ink">{item.title}</span>
          <span className="mt-1 block text-xs text-muted">{item.summary}</span>
        </span>
        <span className={`shrink-0 text-xs ${tone}`}>{STATUS_LABEL[item.status]} · {item.score}</span>
      </button>
      <AnimatePresence initial={false}>
        {open ? (
          <motion.div initial={reduce ? false : { height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: reduce ? 0 : 0.35, ease }} className="overflow-hidden">
            <div className="space-y-2 pt-3 text-sm leading-6 text-muted">
              <p>{item.detail}</p>
              {item.suggestion ? <p className="text-pine">{item.suggestion}</p> : null}
              {evidenceLines(item.evidence).map((line) => (
                <p key={line} className="break-all text-xs">{line}</p>
              ))}
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </motion.li>
  );
}
