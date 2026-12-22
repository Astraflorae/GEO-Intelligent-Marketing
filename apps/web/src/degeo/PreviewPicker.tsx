import { useEffect, useRef, useState } from "react";
import { previewSources, type PreviewChoices, type PreviewSource } from "../api/degeo";
import { errorText } from "./useResource";

const sourceLabels = { manual: "人工录入", official_site: "官网", same_brand_host: "同品牌站点" };

export function SourceStamp({ source }: { source: PreviewSource }) {
  const date = source.version !== null ? source.updated_at : source.collected_at;
  return (
    <div className="text-xs leading-5 text-pine">
      <p>{source.kind} · {sourceLabels[source.source_class]}
        {source.version !== null ? " · 第 " + source.version + " 版 · 更新于 " : " · 采集于 "}
        <time dateTime={date}>{new Date(date).toLocaleString("zh-CN", { hour12: false })}</time>
      </p>
      {source.url && <p className="break-all">{source.url}</p>}
      {source.section && <p className="break-all">{source.section}</p>}
    </div>
  );
}

type Props = {
  merchant: { id: string; name: string };
  layer: PreviewChoices["layer"];
  choose: (record: PreviewSource) => void;
  cancel: () => void;
};

export function PreviewPicker({ merchant, layer, choose, cancel }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [input, setInput] = useState("");
  const [query, setQuery] = useState({ search: "", offset: 0 });
  const [page, setPage] = useState<PreviewChoices>();
  const [error, setError] = useState("");
  const knowledge = layer === "knowledge";
  const title = knowledge ? "选择已确认知识" : "选择已采集网页";

  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    const request = new AbortController();
    previewSources(merchant.id, layer, query.search, query.offset, request.signal)
      .then(next => { if (!request.signal.aborted) setPage(next); })
      .catch(err => { if (!request.signal.aborted) setError(errorText(err)); });
    return () => request.abort();
  }, [merchant.id, layer, query]);

  function find(search: string, offset = 0) {
    setPage(undefined);
    setError("");
    setQuery({ search, offset });
    dialog.current?.scrollTo(0, 0);
  }

  return (
    <dialog ref={dialog} onCancel={cancel} aria-label={title} className="dg-picker">
      <header className="flex items-center justify-between gap-4">
        <h3 className="font-display text-lg font-semibold">{title}</h3>
        <button type="button" className="dg-link" onClick={cancel}>关闭</button>
      </header>
      <p className="mt-2 text-sm">{merchant.name}</p>
      <p className="mt-1 text-xs leading-5 text-pine">
        {knowledge ? "只列出已确认、有效且无冲突的人工或官方资料。" : "只列出有效且能追溯到官网或同品牌站点的段落。"}
        每条最多 1500 字。来源地址已省略参数和片段。
      </p>
      <form className="mt-4 flex gap-2" onSubmit={e => { e.preventDefault(); find(input.trim()); }}>
        <input className="min-w-0 grow" type="search" aria-label="按原文搜索" placeholder="输入原文关键词"
          value={input} maxLength={100} onChange={e => setInput(e.target.value)} />
        <button className="dg-primary" type="submit">搜索</button>
      </form>
      {error ? <p role="alert" className="mt-3">{error}</p> : !page ? (
        <p role="status" className="mt-3">正在核对可用资料…</p>
      ) : page.items.length === 0 ? (
        <p role="status" className="mt-4 rounded-xl bg-jade/40 p-4">
          {query.search || query.offset ? "未找到匹配的资料，请调整关键词再试。"
            : knowledge ? "暂无可用知识。请先在知识库核对来源、处理冲突并确认条目。"
              : "暂无可用段落。可以关掉此窗口，手动填写有权使用的网页摘录。"}
        </p>
      ) : (
        <ul className="mt-3 space-y-2">
          {page.items.map(item => (
            <li key={item.id}>
              <button type="button" className="w-full rounded-xl border border-line p-3 text-left hover:bg-jade/40"
                onClick={() => choose(item)}>
                <p className="mb-2 whitespace-pre-wrap break-words leading-6">{item.content}</p>
                <SourceStamp source={item} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {page && (page.next_offset !== null || query.offset > 0) && (
        <div className="mt-4 flex items-center justify-between">
          <button type="button" className="dg-link" disabled={!query.offset}
            onClick={() => find(query.search, Math.max(0, query.offset - 8))}>上一页</button>
          <span>第 {Math.floor(query.offset / 8) + 1} 页</span>
          <button type="button" className="dg-link" disabled={page.next_offset === null}
            onClick={() => find(query.search, page.next_offset ?? 0)}>下一页</button>
        </div>
      )}
    </dialog>
  );
}
