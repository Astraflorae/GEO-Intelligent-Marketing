import { useState } from "react";
import { TrendChart } from "../components/TrendChart";
import { buildHome, scopes, type ScopeId } from "../data/home";

const prompts = [
  { text: "附近值得去的齿科", mention: 34, citation: 9 },
  { text: "儿童涂氟怎么选", mention: 28, citation: 6 },
  { text: "周末蛋糕店推荐", mention: 41, citation: 15 },
  { text: "杭州花店哪家新鲜", mention: 22, citation: 8 },
];

export function AnalyticsPage() {
  const [scope, setScope] = useState<ScopeId>("all");
  const model = buildHome(scope, "quarter");

  function exportCsv() {
    const header = "问题,提及率,引用率";
    const body = prompts.map((item) => `${item.text},${item.mention}%,${item.citation}%`).join("\n");
    const blob = new Blob([`\uFEFF${header}\n${body}\n`], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "jianyin-analytics.csv";
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">ANALYTICS</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">数据分析</h1>
          <p className="mt-2 text-sm text-muted">本季示意切面。切换商家会重绘趋势，不会改写已经导出的文件。</p>
        </div>
        <button type="button" onClick={exportCsv} className="rounded-full border border-ink px-4 py-2 text-sm">导出问题表</button>
      </div>
      <div className="mt-6 flex gap-4 text-sm">
        {scopes.map((item) => (
          <button key={item.id} type="button" onClick={() => setScope(item.id)} className={`border-b pb-1 ${scope === item.id ? "border-gold text-ink" : "border-transparent text-muted"}`}>
            {item.label}
          </button>
        ))}
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-[1.4fr_0.6fr]">
        <article className="rounded-[28px] bg-card p-4">
          <h2 className="px-2 text-sm font-semibold">季度趋势</h2>
          <TrendChart dates={model.dates} mention={model.mentionSeries} citation={model.citationSeries} />
        </article>
        <article className="flex flex-col justify-end gap-4 pb-6">
          {model.rivals.map((item) => (
            <div key={item.name}>
              <div className="mb-1 flex justify-between text-sm"><span>{item.name}</span><span>{item.value}%</span></div>
              <div className="h-8 bg-jade" style={{ width: `${Math.min(item.value, 100)}%` }} />
            </div>
          ))}
        </article>
      </div>
      <table className="mt-8 w-full text-sm">
        <thead>
          <tr className="border-b border-ink text-left text-xs tracking-[0.12em] text-muted">
            <th className="py-2 font-medium">PROMPT</th>
            <th className="py-2 font-medium">MENTION</th>
            <th className="py-2 font-medium">CITATION</th>
          </tr>
        </thead>
        <tbody>
          {prompts.map((item) => (
            <tr key={item.text} className="border-b border-line transition-colors hover:bg-jade/60">
              <td className="py-3">{item.text}</td>
              <td>{item.mention}%</td>
              <td>{item.citation}%</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
