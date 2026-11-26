import type { ExpandedSets, GraphBuild, GraphKind, KgLink, KgNode, Payload } from "./types";

const RADIUS: Record<GraphKind, number> = {
  merchant: 24,
  job: 10,
  page: 10,
  item: 7,
  conflict: 8,
  processing: 8,
  manual: 10,
  bundle: 8,
  category: 15,
  entity: 10,
  evidence: 6,
};

function ellipsize(text: string, n: number) {
  const t = text.replace(/\s+/g, " ").trim();
  return t.length <= n ? t : `${t.slice(0, n - 1)}…`;
}

function disambiguate(labels: { id: string; label: string }[]) {
  const counts = new Map<string, number>();
  labels.forEach((row) => counts.set(row.label, (counts.get(row.label) ?? 0) + 1));
  const seen = new Map<string, number>();
  return labels.map((row) => {
    if ((counts.get(row.label) ?? 0) <= 1) return row.label;
    const n = (seen.get(row.label) ?? 0) + 1;
    seen.set(row.label, n);
    return `${row.label} · ${n}`;
  });
}

export function buildMindGraph(payload: Payload | null, expanded: ExpandedSets): GraphBuild {
  const nodes: KgNode[] = [];
  const links: KgLink[] = [];
  const counts: Record<string, number> = {};
  const push = (node: Omit<KgNode, "x" | "y" | "vx" | "vy"> & { x?: number; y?: number }) => {
    counts[node.kind] = (counts[node.kind] ?? 0) + 1;
    nodes.push({ x: 0, y: 0, ...node });
  };
  const link = (source: string, target: string, relation: KgLink["relation"] = "category") => {
    links.push({ id: `${relation}:${source}->${target}`, source, target, relation });
  };
  if (!payload) return { nodes, links, counts };

  const merchantId = `merchant:${payload.merchant_id}`;
  const categories = payload.categories ?? [];
  const entities = payload.entities ?? [];
  push({
    id: merchantId,
    kind: "merchant",
    label: payload.merchant_name || "商家",
    summary: payload.site || "",
    status: "ok",
    category: "merchant",
    credibility: 100,
    childCount: categories.length,
    r: RADIUS.merchant,
    z: 0,
    fx: 0,
    fy: 0,
  });

  const catLabels = disambiguate(categories.map((c) => ({ id: c.key, label: c.title || c.key })));
  categories.forEach((cat, i) => {
    const id = `category:${cat.key}`;
    push({
      id,
      kind: "category",
      label: catLabels[i],
      summary: `${cat.count} 条真实知识`,
      status: "ok",
      category: cat.kind || cat.key,
      credibility: 100,
      childCount: cat.count,
      r: RADIUS.category,
      z: 24,
    });
    link(merchantId, id, "category");
    if (!expanded.categories.has(cat.key)) return;
    const owned = entities.filter((entity) => entity.category_key === cat.key);
    const entLabels = disambiguate(owned.map((entity) => ({ id: entity.id, label: entity.label })));
    owned.forEach((entity, ei) => {
      const eid = `entity:${entity.id}`;
      push({
        id: eid,
        kind: "entity",
        label: entLabels[ei],
        summary: `${entity.kind_label} · ${entity.count} 处证据`,
        status: "ok",
        category: entity.kind,
        credibility: entity.credibility,
        childCount: entity.evidence.length,
        entityId: entity.id,
        itemId: entity.evidence[0]?.item_id,
        r: RADIUS.entity,
        z: 56,
      });
      link(id, eid, "category");
      if (!expanded.entities.has(entity.id)) return;
      entity.evidence.forEach((ev, idx) => {
        const vid = `evidence:${entity.id}:${ev.item_id || idx}`;
        const path = (() => {
          try {
            return new URL(ev.source_url).pathname || ev.source_url;
          } catch {
            return ev.source_url || "未知页面";
          }
        })();
        push({
          id: vid,
          kind: "evidence",
          label: ellipsize(ev.section_title || path || "证据", 20),
          summary: `${ev.content || ev.snippet}\n可信 ${ev.credibility} · ${ev.source_url || "无网址"}`,
          status: "ok",
          category: entity.kind,
          credibility: ev.credibility,
          childCount: 0,
          itemId: ev.item_id,
          entityId: entity.id,
          sourceUrl: ev.source_url,
          r: RADIUS.evidence,
          z: 88,
        });
        link(eid, vid, "evidence");
      });
    });
  });

  return { nodes, links, counts };
}
