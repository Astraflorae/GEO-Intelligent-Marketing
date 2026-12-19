import { useEffect, useRef, useState } from "react";
import { getCases, replayCase, type ReplayCase, type ReplayResult } from "../api/caseReplay";
import { CaseAnswers } from "./CaseAnswers";

export function CaseReplay() {
  const [items, setItems] = useState<ReplayCase[] | null>(null);
  const [selection, setSelection] = useState("");
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    getCases(request.signal)
      .then(({ cases }) => { if (!request.signal.aborted) setItems(cases); })
      .catch(() => { if (!request.signal.aborted) setFailed(true); });
    return () => request.abort();
  }, [retry]);

  if (failed) return (
    <p role="alert" className="text-sm text-pine">
      案例暂时无法读取。
      <button type="button" className="underline underline-offset-4" onClick={() => { setFailed(false); setRetry(retry + 1); }}>重试</button>
    </p>
  );
  if (!items?.length) return <p role="status" className="text-sm text-muted">{items ? "暂无公开案例。" : "正在读取案例…"}</p>;
  const current = items.find((item) => item.id === selection) ?? items[0];

  return (
    <section aria-label="公开资料复测" className="max-w-6xl">
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div role="group" aria-label="案例行业" className="flex flex-wrap gap-2">
          {[...new Set(items.map((item) => item.industry))].map((industry) => (
            <button
              key={industry}
              type="button"
              aria-pressed={industry === current.industry}
              onClick={() => {
                if (industry !== current.industry) setSelection(items.find((item) => item.industry === industry)?.id ?? "");
              }}
              className="rounded-full border border-line bg-card px-4 py-2.5 text-sm text-pine aria-pressed:border-pine aria-pressed:bg-pine aria-pressed:text-white"
            >
              {industry}
            </button>
          ))}
        </div>
        <select
          aria-label="选择案例"
          value={current.id}
          onChange={(event) => setSelection(event.target.value)}
          className="min-w-0 max-w-full flex-1 basis-72 truncate rounded-xl border border-line bg-card px-3 py-2.5 text-sm text-ink sm:max-w-md"
        >
          {items.filter((item) => item.industry === current.industry).map((item) => (
            <option value={item.id} key={item.id}>{item.merchant} · {item.title}</option>
          ))}
        </select>
      </div>
      <CaseSession key={current.id} item={current} />
    </section>
  );
}

type Comparison = { before: ReplayResult; after: ReplayResult; restored?: ReplayResult };

function CaseSession({ item }: { item: ReplayCase }) {
  const [comparison, setComparison] = useState<Comparison | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  const edit = item.action === "edit";
  useEffect(() => () => active.current?.abort(), []);

  async function run(undo = false) {
    const request = new AbortController();
    active.current = request;
    setBusy(true);
    setError("");
    try {
      const original = await replayCase(item.id, "original", request.signal);
      if (undo && comparison) {
        setComparison({ ...comparison, restored: original });
      } else {
        const after = await replayCase(item.id, "candidate", request.signal);
        setComparison({ before: original, after });
      }
    } catch {
      if (!request.signal.aborted) setError("本次复测未完成，结果没有更新。请重试。");
    } finally {
      if (!request.signal.aborted) setBusy(false);
    }
  }

  return (
    <article className="jade-glass-report p-4 sm:p-6">
      <div className="flex flex-wrap items-center gap-3 text-sm text-pine">
        <span className="font-semibold">{item.merchant}</span>
        <span className="rounded-full bg-jade px-3 py-1 text-xs">{edit ? "建议改写" : "保留原文"}</span>
      </div>
      <h2 className="mt-3 font-display text-xl leading-relaxed text-ink sm:text-2xl">{item.question}</h2>
      <p className="mt-2 text-sm leading-6 text-pine">{item.reason}</p>

      <div className="mt-5 grid gap-3 md:grid-cols-2">
        <section className="rounded-2xl border border-line bg-white/85 p-4">
          <h3 className="text-xs font-semibold text-pine">原版 · 第三方公开条目的中文摘要</h3>
          <p className="mt-2 text-sm leading-7">{item.original}</p>
        </section>
        <section className="rounded-2xl border border-line bg-jade/70 p-4">
          <h3 className="text-xs font-semibold text-pine">候选副本 · {edit ? "中文改编" : "沿用中文摘要"}</h3>
          <p className="mt-2 text-sm leading-7">{item.candidate}</p>
        </section>
      </div>

      <div className="my-5 flex flex-wrap items-center gap-3">
        <button type="button" disabled={busy} onClick={() => run()}
          className="pressable rounded-full bg-ink px-5 py-3 text-sm font-medium text-white hover:bg-pine disabled:opacity-60">
          {busy ? "正在复测…" : "运行前后复测"}
        </button>
        {edit && comparison && !comparison.restored && (
          <button type="button" disabled={busy} onClick={() => run(true)}
            className="rounded-full border border-pine px-4 py-2.5 text-sm text-pine hover:bg-white disabled:opacity-60">
            撤销副本并复测
          </button>
        )}
        <span className="text-xs leading-5 text-pine">仅切换本地检索文本，不修改或发布网站。</span>
      </div>
      {error && <p role="alert" className="mb-4 text-sm text-[#9a5a4a]">{error}</p>}
      <div aria-live="polite" aria-busy={busy}>
        {comparison && <Results {...comparison} />}
      </div>
      {comparison && <CaseAnswers item={item} />}

      <footer className="border-t border-line pt-4 text-sm leading-6 text-ink">
        <p><strong className="mr-3 text-pine">依据</strong>{item.evidence}</p>
        <p className="mt-1"><strong className="mr-3 text-pine">限制</strong>{item.limitation}</p>
        <p className="mt-3 text-xs leading-6 text-pine">
          {item.source_author} · <a className="underline underline-offset-4" href={item.source_url} target="_blank" rel="noreferrer">{item.source_title}</a>
          {" · "}第三方资料，未经商家确认。分享中文摘要或改编时请保留来源、署名和修改说明，并按{" "}
          <a className="underline underline-offset-4" href={item.license_url} target="_blank" rel="noreferrer">CC BY-SA 4.0</a> 共享。
        </p>
      </footer>
    </article>
  );
}

function Results({ before, after, restored }: Comparison) {
  const matches = restored && restored.page_hash === before.page_hash && restored.rank === before.rank
    && restored.pool_size === before.pool_size && restored.index_hash === before.index_hash;
  return (
    <section aria-label="BM25 对照结果" className="mb-5 rounded-2xl bg-white/85 p-4">
      <h3 className="text-sm font-semibold text-ink">原问题 · BM25 对照结果</h3>
      <div className={`mt-3 grid gap-4 ${restored ? "md:grid-cols-3" : "md:grid-cols-2"}`}>
        <Rank label="原版排名" result={before} />
        <Rank label="候选副本排名" result={after} />
        {restored && <Rank label="撤销后排名" result={restored} />}
      </div>
      {before.pool_size !== after.pool_size && <p className="mt-3 text-sm text-[#9a5a4a]">检索范围发生变化，排名不可直接比较。</p>}
      {restored && <p className="mt-3 text-sm text-pine">{matches
        ? "已切回原版，页面哈希、索引哈希和排名与首次复测一致。"
        : "已重新检索原版，结果与首次复测不一致，请核对页面和检索范围。"}</p>}
    </section>
  );
}

function Rank({ label, result }: { label: string; result: ReplayResult }) {
  return (
    <section aria-label={label} className="min-w-0 border-l-2 border-gold pl-3">
      <h4 className="text-xs text-pine">{label}</h4>
      <p className="mt-1 text-xl font-semibold text-ink">
        {result.rank == null ? "未命中" : `第 ${result.rank} 名`}
        <span className="ml-2 text-xs font-normal text-muted">共 {result.pool_size} 份同业摘要</span>
      </p>
      <p className="mt-1 text-xs leading-5 text-pine">匹配词　{result.matched_terms.join("、") || "无"}</p>
      <details className="mt-2 text-xs leading-5 text-pine">
        <summary className="cursor-pointer">查看排序与页面哈希</summary>
        <ol className="mt-2">
          {result.ranking.map((row) => <li key={row.rank}>{row.rank}. {row.title}</li>)}
        </ol>
        <p className="mt-2">页面哈希</p>
        <code className="block break-all text-muted">{result.page_hash}</code>
        <p className="mt-2">索引哈希</p>
        <code className="block break-all text-muted">{result.index_hash}</code>
      </details>
    </section>
  );
}
