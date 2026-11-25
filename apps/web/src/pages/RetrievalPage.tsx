import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useState, type ReactNode } from "react";
import { listMerchants, type Merchant } from "../api/merchants";
import {
  clearRetrievalHistory,
  deleteRetrievalHistory,
  getRetrievalHit,
  listRetrievalHistory,
  searchKnowledge,
  type HitDetail,
  type RetrievalHistory,
  type RetrievalResult,
} from "../api/retrieval";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { ease } from "../motion";

type RetrievalDialog = "history" | "histories" | null;

const METHODS = { keyword: "关键词基线", vector: "向量", hybrid: "混合" } as const;
const KINDS = [
  ["", "全部类型"],
  ["brand_name", "品牌名称"],
  ["introduction", "品牌介绍"],
  ["industry", "所属行业"],
  ["history", "品牌历史"],
  ["products", "产品及服务"],
  ["stores", "门店信息"],
  ["hours", "营业时间"],
  ["contact", "联系方式"],
  ["address", "地址"],
  ["faq", "常见问题"],
] as const;

export function RetrievalPage() {
  const reduce = useReducedMotion();
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [kind, setKind] = useState("");
  const [method, setMethod] = useState<"keyword" | "vector" | "hybrid">("hybrid");
  const [confirmedOnly, setConfirmedOnly] = useState(false);
  const [question, setQuestion] = useState("");
  const [phase, setPhase] = useState<"idle" | "loading" | "ready" | "empty" | "error">("idle");
  const [result, setResult] = useState<RetrievalResult | null>(null);
  const [history, setHistory] = useState<RetrievalHistory[]>([]);
  const [openId, setOpenId] = useState("");
  const [error, setError] = useState("");
  const [debug, setDebug] = useState(false);
  const [expanded, setExpanded] = useState<HitDetail | null>(null);
  const [dialog, setDialog] = useState<RetrievalDialog>(null);
  const [pendingHistory, setPendingHistory] = useState("");
  const [dialogBusy, setDialogBusy] = useState(false);

  useEffect(() => {
    listMerchants({})
      .then(setMerchants)
      .catch(() => setError("商家目录暂时无法读取。"));
    listRetrievalHistory()
      .then(setHistory)
      .catch(() => setHistory([]));
  }, []);

  function run(text = question) {
    const asked = text.trim();
    if (!asked || phase === "loading") return;
    setQuestion(asked);
    setError("");
    setResult(null);
    setOpenId("");
    setPhase("loading");
    searchKnowledge({ question: asked, merchant_id: merchantId || undefined, kind, confirmed_only: debug ? confirmedOnly : false, mode: method, debug })
      .then((row) => {
        setResult(row);
        setPhase(row.hits.length ? "ready" : "empty");
        return listRetrievalHistory();
      })
      .then(setHistory)
      .catch((reason: unknown) => {
        setPhase("error");
        setError(reason instanceof Error ? reason.message : "检索没有完成。");
      });
  }

  function hostOf(url: string) {
    try {
      return url ? new URL(url).host : "无来源";
    } catch {
      return url || "无来源";
    }
  }

  return (
    <div>
      <p className="text-[11px] tracking-[0.22em] text-pine">RETRIEVAL</p>
      <h1 className="mt-2 text-4xl font-semibold text-ink">知识检索</h1>
      <p className="mt-3 max-w-2xl text-sm leading-6 text-muted">
        只查知识库。展示关键词、摘要、来源、可信度与排序，不调用模型。自然语言回答请到问答。
      </p>

      <form
        className="mt-8 rounded-[28px] bg-white p-4"
        onSubmit={(event) => {
          event.preventDefault();
          run();
        }}
      >
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="例如：海底捞是什么时候创立的？"
          className="w-full bg-transparent px-2 py-3 text-lg text-ink outline-none"
        />
        <div className="mt-2 flex flex-wrap items-center gap-3 border-t border-line pt-3">
          <select value={merchantId} onChange={(event) => setMerchantId(event.target.value)} className="bg-transparent text-sm text-ink outline-none">
            <option value="">全部商家</option>
            {merchants.map((item) => (
              <option key={item.id} value={item.id}>{item.name}</option>
            ))}
          </select>
          <select value={kind} onChange={(event) => setKind(event.target.value)} className="bg-transparent text-sm text-ink outline-none">
            {KINDS.map(([key, label]) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </select>
          <select value={method} onChange={(event) => setMethod(event.target.value as "keyword" | "vector" | "hybrid")} className="bg-transparent text-sm text-ink outline-none">
            <option value="hybrid">混合</option>
            <option value="keyword">关键词基线</option>
            <option value="vector">向量</option>
          </select>
          <button type="button" onClick={() => setDebug((value) => !value)} className={`rounded-full px-3 py-1 text-xs ${debug ? "bg-ink text-white" : "bg-jade text-ink"}`}>
            {debug ? "调试信息已打开" : "调试信息"}
          </button>
          {debug ? (
            <button type="button" onClick={() => setConfirmedOnly((value) => !value)} className={`rounded-full px-3 py-1 text-xs ${confirmedOnly ? "bg-ink text-white" : "bg-jade text-ink"}`}>
              {confirmedOnly ? "只看已确认" : "包含未确认"}
            </button>
          ) : null}
          <button type="submit" disabled={phase === "loading"} className="ml-auto rounded-full bg-ink px-4 py-2 text-sm text-white disabled:opacity-60">
            {phase === "loading" ? "检索中" : "检索"}
          </button>
        </div>
      </form>

      {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : null}
      {phase === "loading" ? <p className="mt-4 text-sm text-pine">正在查询知识库。</p> : null}
      {result ? <p className="mt-4 text-sm text-pine" role="status">{result.message}</p> : null}
      {result && debug ? (
        <p className="mt-2 text-xs text-muted">
          模式 {METHODS[(result.mode as keyof typeof METHODS) || "hybrid"]} · {result.elapsed_ms ?? 0} 毫秒 · 嵌入 {result.diagnostics?.embed_status ?? "—"} · 结构化 {result.diagnostics?.structured_after_filter ?? "—"} · 关键词正文 {result.diagnostics?.keyword_passages ?? "—"} · 向量 {result.diagnostics?.vector_passages ?? "—"}
        </p>
      ) : null}
      {result?.keywords?.length ? (
        <p className="mt-2 text-xs text-pine">关键词 {result.keywords.join("、")}</p>
      ) : null}
      <ul className="mt-6 grid gap-3">
        <AnimatePresence initial={false}>
          {(result?.hits ?? []).map((item, index) => {
            const open = openId === item.item_id;
            return (
              <motion.li
                layout
                key={item.item_id}
                initial={reduce ? false : { opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.4, delay: reduce ? 0 : index * 0.04, ease }}
                className="rounded-[24px] bg-white px-5 py-4"
              >
                <button type="button" onClick={() => setOpenId(open ? "" : item.item_id)} className="flex w-full items-start justify-between gap-4 text-left">
                  <span>
                    <span className="text-xs text-pine">{item.merchant_name} · {item.source_kind === "passage" ? "网页正文" : "结构化知识"} · {item.kind_label} · {hostOf(item.source_url)} · 可信度 {item.credibility_score ?? 0} · {item.freshness_status || "时效未知"} · {item.updated_at.slice(0, 16).replace("T", " ")}</span>
                    <span className="mt-2 block text-base leading-7 text-ink">
                      <Highlight text={excerpt(item.snippet || item.content, 160)} terms={item.matched_terms} />
                    </span>
                  </span>
                  <span className="shrink-0 text-xs text-muted">{open ? "收起" : "查看"}</span>
                </button>
                <AnimatePresence initial={false}>
                  {open ? (
                    <motion.div key="detail" initial={reduce ? false : { height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.35, ease }} className="overflow-hidden">
                      <div className="mt-4 border-t border-line pt-4 text-sm leading-6">
                        <p className="text-xs text-muted">摘要</p>
                        <p className="mt-1 text-ink"><Highlight text={item.snippet || excerpt(item.content, 160)} terms={item.matched_terms} /></p>
                        <p className="mt-3 text-xs text-muted">来源网页</p>
                        <p className="break-all text-ink">{item.source_url || "没有网页来源"}</p>
                        <p className="mt-3 text-xs text-muted">原始摘录</p>
                        <p className="text-pine"><Highlight text={item.evidence} terms={item.matched_terms} /></p>
                        <button
                          type="button"
                          className="mt-3 text-xs text-pine"
                          onClick={() => {
                            getRetrievalHit(item.item_id, item.source_kind || "item")
                              .then(setExpanded)
                              .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "原文没有打开。"));
                          }}
                        >
                          展开原文
                        </button>
                        {expanded && expanded.item_id === item.item_id ? <p className="mt-3 whitespace-pre-wrap text-ink">{expanded.content}</p> : null}
                        {debug ? <p className="mt-3 text-xs text-muted">匹配方式 {METHODS[(item.match_method as keyof typeof METHODS) || "keyword"]} · 匹配词 {item.matched_terms.join("、") || "语义相近"} · 分数 {item.score}</p> : null}
                      </div>
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </motion.li>
            );
          })}
        </AnimatePresence>
      </ul>
      {phase === "empty" && !result?.message ? <p className="mt-4 text-sm text-muted">没有与这个问题匹配的知识。</p> : null}
      <section className="mt-10">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-ink">检索记录</h2>
          {history.length > 0 ? <button type="button" onClick={() => setDialog("histories")} className="text-xs text-[#9a5a4a]">清空检索记录</button> : null}
        </div>
        <div className="mt-3 flex flex-wrap gap-2">
          {history.map((item) => (
            <span key={item.id} className="inline-flex items-center gap-2 rounded-full bg-jade px-3 py-1 text-xs text-ink">
              <button type="button" onClick={() => run(item.question)}>{item.question} · {item.result_count} 条</button>
              <button type="button" onClick={() => { setPendingHistory(item.id); setDialog("history"); }} className="text-[#9a5a4a]" aria-label={`删除检索记录 ${item.question}`}>删除</button>
            </span>
          ))}
        </div>
        {history.length === 0 ? <p className="mt-3 text-sm text-muted">还没有检索记录。</p> : null}
      </section>
      <ConfirmDialog
        open={dialog === "history"}
        title="删除检索记录"
        body="只删除这一条检索记录，不删除知识本身。"
        confirmLabel="删除记录"
        busy={dialogBusy}
        onCancel={() => { setDialog(null); setPendingHistory(""); }}
        onConfirm={() => {
          const id = pendingHistory;
          setDialogBusy(true);
          deleteRetrievalHistory(id)
            .then(() => {
              setHistory((items) => items.filter((item) => item.id !== id));
              setDialog(null);
              setPendingHistory("");
            })
            .finally(() => setDialogBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog === "histories"}
        title="清空检索记录"
        body="将清空检索记录。商家知识、采集记录和对话不会改变。"
        phrase="确认清空"
        danger
        secondConfirm
        confirmLabel="清空检索"
        busy={dialogBusy}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          setDialogBusy(true);
          clearRetrievalHistory("确认清空", merchantId || undefined)
            .then(() => {
              setHistory([]);
              setDialog(null);
            })
            .finally(() => setDialogBusy(false));
        }}
      />
    </div>
  );
}

function excerpt(text: string, limit = 160) {
  const flat = text.replace(/\s+/g, " ").trim();
  if (flat.length <= limit) return flat;
  return `${flat.slice(0, limit)}…`;
}

function Highlight({ text, terms }: { text: string; terms: string[] }) {
  const kept = [...new Set(terms.filter((term) => term.trim().length >= 2))].sort((left, right) => right.length - left.length);
  if (!kept.length) return <>{text}</>;
  const pattern = new RegExp(`(${kept.map(escapeRegExp).join("|")})`, "gi");
  const parts = text.split(pattern);
  const nodes: ReactNode[] = [];
  parts.forEach((part, index) => {
    if (!part) return;
    const hit = kept.some((term) => term.toLowerCase() === part.toLowerCase());
    nodes.push(hit ? <mark key={`${part}-${index}`} className="rounded-sm bg-jade px-0.5 text-ink">{part}</mark> : <span key={`${part}-${index}`}>{part}</span>);
  });
  return <>{nodes}</>;
}

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
