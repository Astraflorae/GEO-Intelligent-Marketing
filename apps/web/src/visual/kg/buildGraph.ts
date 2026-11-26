import type { ExpandedSets, GraphBuild, GraphKind, KgLink, KgNode, Payload } from "./types";
import type { KnowledgeItem } from "../../api/knowledge";

const ITEM_CAP = 24;

const RADIUS: Record<GraphKind, number> = {
  merchant: 22,
  job: 16,
  page: 12,
  item: 7,
  conflict: 10,
  processing: 11,
  manual: 12,
  bundle: 10,
  category: 14,
  entity: 9,
  evidence: 6,
};

function ellipsize(text: string, n: number) {
  const t = text.replace(/\s+/g, " ").trim();
  return t.length <= n ? t : `${t.slice(0, n - 1)}…`;
}

function zFor(kind: GraphKind, salt: string) {
  let h = 0;
  for (let i = 0; i < salt.length; i += 1) h = (h * 31 + salt.charCodeAt(i)) | 0;
  const lift: Record<GraphKind, number> = {
    merchant: 0,
    job: 18,
    page: 46,
    processing: 40,
    manual: 42,
    item: 88,
    bundle: 72,
    conflict: 110,
    category: 36,
    entity: 70,
    evidence: 96,
  };
  return lift[kind] + (h % 17);
}

export function buildGraph(
  payload: Payload | null,
  expanded: ExpandedSets,
  itemsByPage: Record<string, KnowledgeItem[]>,
  orphanItems: KnowledgeItem[],
): GraphBuild {
  const nodes: KgNode[] = [];
  const links: KgLink[] = [];
  const counts: Record<string, number> = {};
  const push = (node: Omit<KgNode, "x" | "y" | "vx" | "vy"> & { x?: number; y?: number }) => {
    counts[node.kind] = (counts[node.kind] ?? 0) + 1;
    nodes.push({ x: 0, y: 0, ...node });
  };
  const link = (source: string, target: string, relation: KgLink["relation"] = "crawl") => {
    links.push({ id: `${relation}:${source}->${target}`, source, target, relation });
  };

  if (!payload) return { nodes, links, counts };

  const merchantId = `merchant:${payload.merchant_id}`;
  push({
    id: merchantId,
    kind: "merchant",
    label: payload.merchant_name || "商家",
    summary: payload.site || "",
    status: "ok",
    category: "merchant",
    credibility: 100,
    childCount: payload.pages.length,
    r: RADIUS.merchant,
    z: 0,
    fx: 0,
    fy: 0,
  });

  if (payload.job_id) {
    const jobId = `job:${payload.job_id}`;
    const jobStatus = payload.job_status || "unknown";
    push({
      id: jobId,
      kind: "job",
      label: jobStatus === "running" ? "采集进行中" : jobStatus === "failed" ? "采集失败" : jobStatus === "cancelled" ? "采集已停" : "采集任务",
      summary: payload.requested_url || payload.job_step,
      status: jobStatus,
      category: "job",
      credibility: 100,
      childCount: payload.pages.length,
      r: RADIUS.job,
      z: zFor("job", jobId),
    });
    link(merchantId, jobId);
    const parent = jobId;

    payload.pages.forEach((page) => {
      const id = `page:${page.id}`;
      push({
        id,
        kind: "page",
        label: page.display_title || page.title || page.url,
        summary: page.status === "failed" ? page.error_message || "失败" : page.summary || page.url,
        status: page.status,
        category: "page",
        credibility: page.status === "ok" ? 80 : 20,
        childCount: page.item_count,
        pageId: page.id,
        r: RADIUS.page,
        z: zFor("page", id),
      });
      link(parent, id);
      if (expanded.pages.has(page.id)) {
        const rows = itemsByPage[page.id] ?? [];
        const shown = rows.slice(0, ITEM_CAP);
        shown.forEach((item) => {
          const itemId = `item:${item.id}`;
          push({
            id: itemId,
            kind: "item",
            label: ellipsize(item.content || item.section_title || item.kind_label, 22),
            summary: item.content,
            status: item.review_status,
            category: item.kind,
            credibility: item.credibility_score,
            childCount: 0,
            pageId: page.id,
            itemId: item.id,
            r: RADIUS.item,
            z: zFor("item", itemId),
          });
          link(id, itemId);
        });
        const rest = page.item_count - shown.length;
        if (rest > 0) {
          const bundleId = `bundle:${page.id}`;
          push({
            id: bundleId,
            kind: "bundle",
            label: `其余 ${rest} 条`,
            summary: "按页聚合，未展开全部条目以免节点过密。",
            status: "ok",
            category: "bundle",
            credibility: 0,
            childCount: rest,
            pageId: page.id,
            r: RADIUS.bundle,
            z: zFor("bundle", bundleId),
          });
          link(id, bundleId);
        }
      }
    });

    if (payload.processing && payload.current_url) {
      const id = `processing:${payload.job_id}`;
      push({
        id,
        kind: "processing",
        label: "正在处理",
        summary: `${payload.current_stage || "http"} · ${payload.current_url}`,
        status: "processing",
        category: "page",
        credibility: 0,
        childCount: 0,
        r: RADIUS.processing,
        z: zFor("processing", id),
      });
      link(parent, id);
    }
  }

  if (payload.orphan_count > 0 || payload.manual_count > 0) {
    const id = "manual:cluster";
    push({
      id,
      kind: "manual",
      label: "无页面来源",
      summary: `手工或无 page_id 条目 ${payload.orphan_count} 条`,
      status: "ok",
      category: "manual",
      credibility: 70,
      childCount: payload.orphan_count,
      r: RADIUS.manual,
      z: zFor("manual", id),
    });
    link(merchantId, id);
    if (expanded.manual) {
      const shown = orphanItems.slice(0, ITEM_CAP);
      shown.forEach((item) => {
        const itemId = `item:${item.id}`;
        push({
          id: itemId,
          kind: "item",
          label: ellipsize(item.content || item.section_title || item.kind_label, 22),
          summary: item.content,
          status: item.review_status,
          category: item.kind,
          credibility: item.credibility_score,
          childCount: 0,
          itemId: item.id,
          r: RADIUS.item,
          z: zFor("item", itemId),
        });
        link(id, itemId);
      });
    }
  }

  const visibleItems = new Set(nodes.filter((n) => n.kind === "item").map((n) => n.itemId).filter(Boolean) as string[]);
  payload.conflicts.forEach((conflict) => {
    const real = conflict.item_ids.filter((itemId) => visibleItems.has(itemId));
    const pageHits = new Set<string>();
    if (real.length < 2) {
      payload.pages.forEach((page) => {
        const rows = itemsByPage[page.id] ?? [];
        if (rows.some((item) => conflict.item_ids.includes(item.id))) pageHits.add(page.id);
      });
      if (!expanded.pages.size) {
        // collapsed: attach conflict to pages that own those items when we know item_count only — skip unless expanded evidence exists
      }
    }
    if (real.length < 2 && pageHits.size < 1) return;
    const id = `conflict:${conflict.id}`;
    push({
      id,
      kind: "conflict",
      label: conflict.kind_label,
      summary: conflict.normalized_values.join(" / "),
      status: "conflict",
      category: conflict.kind,
      credibility: 10,
      childCount: conflict.item_ids.length,
      r: RADIUS.conflict,
      z: zFor("conflict", id),
    });
    real.forEach((itemId) => link(`item:${itemId}`, id, "conflict"));
    pageHits.forEach((pageId) => {
      if (real.length < 2) link(`page:${pageId}`, id, "conflict");
    });
  });

  return { nodes, links, counts };
}

export function filterGraph(
  built: GraphBuild,
  opts: { kinds: Set<string>; category: string; minCredibility: number },
): GraphBuild {
  const nodes = built.nodes.filter((node) => {
    if (opts.kinds.size && !opts.kinds.has(node.kind)) return false;
    if (
      opts.category &&
      (node.kind === "item" || node.kind === "entity" || node.kind === "evidence" || node.kind === "category") &&
      node.category !== opts.category
    ) {
      return false;
    }
    if ((node.kind === "item" || node.kind === "entity" || node.kind === "evidence") && node.credibility < opts.minCredibility) return false;
    return true;
  });
  const ids = new Set(nodes.map((n) => n.id));
  const links = built.links.filter((link) => ids.has(link.source) && ids.has(link.target));
  const counts: Record<string, number> = {};
  nodes.forEach((n) => {
    counts[n.kind] = (counts[n.kind] ?? 0) + 1;
  });
  return { nodes, links, counts };
}

export function neighbors(id: string, links: KgLink[]) {
  const set = new Set<string>([id]);
  links.forEach((link) => {
    if (link.source === id) set.add(link.target);
    if (link.target === id) set.add(link.source);
  });
  return set;
}

export function wrapLabel(text: string, max = 18) {
  return ellipsize(text, max);
}
