import { useMemo } from "react";
import type { CrawlJob, KnowledgeConflict, KnowledgeItem } from "../api/knowledge";

type Node = { id: string; label: string; x: number; y: number; kind: "job" | "page" | "item" | "conflict" };
type Edge = { from: string; to: string };

type CrawlGraphProps = {
  job: CrawlJob | null;
  items: KnowledgeItem[];
  conflicts: KnowledgeConflict[];
};

export function CrawlGraph({ job, items, conflicts }: CrawlGraphProps) {
  const graph = useMemo(() => {
    const nodes: Node[] = [];
    const edges: Edge[] = [];
    if (!job) return { nodes, edges };
    nodes.push({ id: `job:${job.id}`, label: job.requested_url || "采集任务", x: 160, y: 36, kind: "job" });
    job.pages.forEach((page, index) => {
      const id = `page:${page.id}`;
      const col = index % 4;
      const row = Math.floor(index / 4);
      nodes.push({
        id,
        label: page.title || page.url,
        x: 48 + col * 150,
        y: 110 + row * 70,
        kind: "page",
      });
      edges.push({ from: `job:${job.id}`, to: id });
    });
    items.forEach((item, index) => {
      if (!item.page_id) return;
      const pageId = `page:${item.page_id}`;
      if (!nodes.some((node) => node.id === pageId)) return;
      const id = `item:${item.id}`;
      nodes.push({
        id,
        label: item.display_label || item.kind_label,
        x: 48 + (index % 4) * 150,
        y: 250 + Math.floor(index / 4) * 54,
        kind: "item",
      });
      edges.push({ from: pageId, to: id });
    });
    conflicts.forEach((conflict, index) => {
      const real = conflict.item_ids.filter((itemId) => nodes.some((node) => node.id === `item:${itemId}`));
      if (real.length < 2) return;
      const id = `conflict:${conflict.id}`;
      nodes.push({ id, label: conflict.kind_label, x: 520, y: 70 + index * 48, kind: "conflict" });
      real.forEach((itemId) => edges.push({ from: `item:${itemId}`, to: id }));
    });
    return { nodes, edges };
  }, [conflicts, items, job]);

  if (!job) {
    return <p className="text-sm text-muted">没有采集任务，不绘制关系图。</p>;
  }
  if (graph.nodes.length <= 1 && job.pages.length === 0) {
    return <p className="text-sm text-muted">这次采集还没有页面记录，因此没有可连的节点。</p>;
  }

  const height = Math.max(220, ...graph.nodes.map((node) => node.y + 40));
  const lookup = Object.fromEntries(graph.nodes.map((node) => [node.id, node]));

  return (
    <svg viewBox={`0 0 640 ${height}`} className="h-auto w-full" role="img" aria-label="知识采集真实关系">
      {graph.edges.map((edge) => {
        const a = lookup[edge.from];
        const b = lookup[edge.to];
        if (!a || !b) return null;
        return <line key={`${edge.from}-${edge.to}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className="crawl-link" />;
      })}
      {graph.nodes.map((node) => (
        <g key={node.id} transform={`translate(${node.x},${node.y})`}>
          <circle r={node.kind === "job" ? 10 : 7} className={`crawl-node crawl-${node.kind}`} />
          <text x="14" y="4" className="fill-ink text-[10px]">
            {node.label.slice(0, 16)}
          </text>
        </g>
      ))}
    </svg>
  );
}
