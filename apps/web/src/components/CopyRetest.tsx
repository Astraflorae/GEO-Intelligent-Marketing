import { useState } from "react";
import { retest, type Decision, type Material, type Retest } from "../api/copyReview";

const names = { before: "原文", after: "审核后", restored: "撤销后" };

export function CopyRetest({ material, records, busy, setBusy }: {
  material: Material; records: Decision[]; busy: boolean; setBusy: (value: boolean) => void;
}) {
  const [result, setResult] = useState<Retest>();
  const [error, setError] = useState("");
  async function run() {
    if (busy) return;
    setError("");
    setBusy(true);
    try {
      setResult(await retest(material, records));
    } catch (e) {
      setError(e instanceof Error ? e.message : "同题检索失败，请核对原始记录。");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section aria-label="同题检索结果" className="space-y-3 border-y border-line py-3">
      {!result && <>
        <button type="button" disabled={busy} onClick={run}
          className="rounded-full border border-pine px-4 py-2 text-sm text-pine hover:bg-white disabled:opacity-50">
          用同一问题检索各版副本
        </button>
        <p className="text-xs leading-5 text-muted">将原文、证据与复核记录送回当前服务核对。仅在每版副本内检索，不调用外部模型。</p>
      </>}
      {error && <p role="alert" className="text-sm text-[#9a5a4a]">{error}</p>}
      {result && <>
        <h4 className="font-semibold text-pine">{result.method} 本地检索 · 首条片段</h4>
        <p>{result.question}</p>
        <div className={"grid gap-3 " + (result.rows.length === 3 ? "sm:grid-cols-3" : "sm:grid-cols-2")}>
          {result.rows.map(row => (
            <section key={row.stage} aria-label={names[row.stage] + "检索"} className="min-w-0 rounded-xl bg-white/70 p-3">
              <h5 className="font-medium text-pine">{names[row.stage]} · {row.count} 个片段</h5>
              {row.hit ? <>
                <blockquote className="my-2 whitespace-pre-wrap">{row.hit.text}</blockquote>
                <p className="text-xs leading-5 text-muted">
                  第 {row.hit.start + 1}–{row.hit.end} 字 · 得分 {row.hit.score.toFixed(3)}
                  {row.ties > 1 && " · " + row.ties + " 段并列，展示最早一段"}
                </p>
                <p className="mt-2 font-medium text-pine">{row.contains_quote === null ? "无可核对的原句" :
                  row.contains_quote ? "包含完整证据原句" : "未含完整证据原句"}</p>
              </> : <p>未检索到相关片段</p>}
            </section>
          ))}
        </div>
        <p className="text-xs leading-5 text-muted">各版独立分句建索引，重复片段合并计分。先用问题排序，再核对原句。分数只用于版内排序，不能推断平台推荐或回答正确率。保存后可复算检索，真实资料限复核当天。</p>
      </>}
    </section>
  );
}
