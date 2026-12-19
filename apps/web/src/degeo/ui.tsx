import { useState, type ReactNode } from "react";
import type { DegeoSource } from "../api/degeo";
import { layerName, plain } from "./copy";

export function Alert({ children, retry }: { children: ReactNode; retry?: () => void }) {
  return (
    <div role="alert" className="dg-alert">
      {children}
      {retry && <button className="ml-3 underline" type="button" onClick={retry}>重新加载</button>}
    </div>
  );
}

export function SourceLink({ text }: { text?: string | null }) {
  if (!text?.trim()) return <>待定位</>;
  if (!/^https?:\/\//i.test(text.trim()) || !URL.canParse(text)) return <span>{text}</span>;
  return <a href={text} className="text-pine underline underline-offset-2" target="_blank" rel="noopener noreferrer">{text}</a>;
}

export function Sources({ sources }: { sources: DegeoSource[] }) {
  if (!sources.length) return <p className="text-muted">没有保存可展示的原文，不能据此判断官网缺失。</p>;
  return (
    <ol className="space-y-3">
      {sources.map((source, index) => {
        const reasons = source.reject_reasons?.length ? source.reject_reasons : source.reject ?? [];
        const rejected = reasons.length > 0 || source.role === "rejected" || source.sufficient === false;
        const supported = source.sufficient || source.supports_claim || source.role === "supports";
        return (
          <li key={index} className="rounded-2xl border border-line bg-card p-4">
            <p className={rejected ? "text-[#8c4529]" : "text-pine"}>
              {layerName(source.layer || "")} · {plain(source.kind) || "摘录"} · {rejected ? "未采纳为充分证据" : supported ? "支持该判断" : "未记录采纳情况"}
            </p>
            <blockquote className="my-2 whitespace-pre-wrap text-ink">{source.excerpt || "未保存原文"}</blockquote>
            {source.url && <SourceLink text={source.url} />}
            {(source.duplicate || source.corroborated_only) && <p className="text-pine">同源或仅供佐证，不作为另一份独立证据。</p>}
            {rejected && <p className="mt-1 text-[#8c4529]">排除原因：{plain(reasons.join("；") || source.note) || "证据不足，未记录具体原因"}</p>}
          </li>
        );
      })}
    </ol>
  );
}

export function JsonDetails({ title, value }: { title: string; value: unknown }) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={event => setOpen(event.currentTarget.open)} className="dg-disclosure">
      <summary>{title}</summary>
      {open && <pre tabIndex={0} className="mt-3 max-h-[32rem] overflow-auto rounded-xl bg-ink p-4 text-xs leading-6 text-white">{JSON.stringify(value, null, 2) ?? "未记录"}</pre>}
    </details>
  );
}
