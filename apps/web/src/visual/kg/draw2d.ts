import type { KgLink, KgNode } from "./types";
import { wrapLabel } from "./buildGraph";

export type Cam2 = { x: number; y: number; k: number };

const FILL: Record<string, [string, string]> = {
  merchant: ["#c6b184", "#efe8d8"],
  job: ["#6f927c", "#d5e4d8"],
  page: ["#d5e4d8", "#fffaf0"],
  item: ["#fffaf0", "#d5e4d8"],
  conflict: ["#e8d4cc", "#efe8d8"],
  processing: ["#efe8d8", "#c6b184"],
  manual: ["#d5e4d8", "#fffaf0"],
  bundle: ["#e4ddd0", "#efe8d8"],
  category: ["#8daf98", "#d5e4d8"],
  entity: ["#fffaf0", "#efe8d8"],
  evidence: ["#d5e4d8", "#fffaf0"],
};

const STROKE: Record<string, string> = {
  merchant: "#8a7348",
  job: "#3f5f4d",
  page: "#3f5f4d",
  item: "#6f927c",
  conflict: "#9a5a4a",
  processing: "#8a7348",
  manual: "#3f5f4d",
  bundle: "#6d7b72",
  category: "#3f5f4d",
  entity: "#6f927c",
  evidence: "#8a7348",
};

function hash(id: string) {
  let h = 0;
  for (let i = 0; i < id.length; i += 1) h = (h * 33 + id.charCodeAt(i)) | 0;
  return h;
}

export function hitNode(nodes: KgNode[], cam: Cam2, sx: number, sy: number, w: number, h: number) {
  const wx = (sx - w / 2) / cam.k + cam.x;
  const wy = (sy - h / 2) / cam.k + cam.y;
  let best: KgNode | undefined;
  let bestD = Infinity;
  for (const node of nodes) {
    const dx = node.x - wx;
    const dy = node.y - wy;
    const d = Math.hypot(dx, dy);
    if (d <= node.r + 22 && d < bestD) {
      best = node;
      bestD = d;
    }
  }
  return best ?? null;
}

export function drawGraph2d(opts: {
  ctx: CanvasRenderingContext2D;
  w: number;
  h: number;
  dpr: number;
  cam: Cam2;
  nodes: KgNode[];
  links: KgLink[];
  lookup: Map<string, KgNode>;
  focus: Set<string> | null;
  hover: string | null;
  flow: number;
  fx: boolean;
  reduced: boolean;
}) {
  const { ctx, w, h, dpr, cam, nodes, links, lookup, focus, hover, flow, fx, reduced } = opts;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "rgba(239, 232, 216, 0.35)";
  ctx.fillRect(0, 0, w, h);

  ctx.save();
  ctx.translate(w / 2, h / 2);
  ctx.scale(cam.k, cam.k);
  ctx.translate(-cam.x, -cam.y);

  links.forEach((link) => {
    const a = lookup.get(typeof link.source === "string" ? link.source : (link.source as KgNode).id);
    const b = lookup.get(typeof link.target === "string" ? link.target : (link.target as KgNode).id);
    if (!a || !b) return;
    const sid = a.id;
    const tid = b.id;
    const dim = focus && !focus.has(sid) && !focus.has(tid);
    const mx = (a.x + b.x) / 2;
    const my = (a.y + b.y) / 2;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const len = Math.hypot(dx, dy) || 1;
    const sign = hash(link.id) & 1 ? 1 : -1;
    const ox = (-dy / len) * Math.min(42, len * 0.22) * sign;
    const oy = (dx / len) * Math.min(42, len * 0.22) * sign;
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.quadraticCurveTo(mx + ox, my + oy, b.x, b.y);
    const relColor =
      link.relation === "conflict"
        ? "rgba(154, 90, 74, 0.55)"
        : link.relation === "evidence"
          ? "rgba(138, 115, 72, 0.4)"
          : link.relation === "category"
            ? "rgba(63, 95, 77, 0.5)"
            : "rgba(63, 95, 77, 0.42)";
    ctx.strokeStyle = dim ? "rgba(111, 146, 124, 0.12)" : relColor;
    ctx.lineWidth = dim ? 1 : 1.6;
    ctx.lineCap = "round";
    if (fx && !reduced && !dim) {
      ctx.setLineDash([7, 9]);
      ctx.lineDashOffset = -flow * (link.relation === "conflict" ? 0.6 : 1);
    } else {
      ctx.setLineDash([]);
    }
    ctx.stroke();
    ctx.setLineDash([]);
  });

  const showItemLabel = cam.k > 1.15 || nodes.filter((n) => n.kind === "item").length < 40;

  nodes.forEach((node) => {
    const dim = Boolean(focus && !focus.has(node.id));
    const active = hover === node.id || Boolean(focus?.has(node.id) && focus.size <= 12);
    const [c0, c1] = FILL[node.kind] ?? FILL.page;
    const g = ctx.createRadialGradient(node.x - node.r * 0.35, node.y - node.r * 0.4, 1, node.x, node.y, node.r * 1.35);
    g.addColorStop(0, c1);
    g.addColorStop(1, c0);
    ctx.beginPath();
    ctx.arc(node.x, node.y, node.r, 0, Math.PI * 2);
    ctx.fillStyle = dim ? "rgba(213, 228, 216, 0.28)" : g;
    ctx.fill();
    ctx.strokeStyle = dim ? "rgba(48, 74, 60, 0.18)" : STROKE[node.kind] ?? "#304a3c";
    ctx.lineWidth = active ? 2.2 : node.status === "failed" ? 2 : 1.25;
    ctx.stroke();
    if (node.status === "processing") {
      ctx.beginPath();
      ctx.arc(node.x, node.y, node.r + 4, -0.4, 1.2);
      ctx.strokeStyle = "rgba(198, 177, 132, 0.85)";
      ctx.lineWidth = 1.2;
      ctx.stroke();
    }
    if (node.status === "failed") {
      ctx.beginPath();
      ctx.moveTo(node.x + node.r * 0.55, node.y - node.r * 0.55);
      ctx.lineTo(node.x + node.r * 0.15, node.y - node.r * 0.15);
      ctx.strokeStyle = "#9a5a4a";
      ctx.lineWidth = 1.4;
      ctx.stroke();
    }
    const hideLabel = ((node.kind === "item" || node.kind === "evidence") && !showItemLabel && !active) || dim || cam.k < 0.55;
    if (!hideLabel) {
      ctx.font = `${node.kind === "merchant" ? 13 : node.kind === "category" ? 11 : 10}px Manrope, "Noto Sans SC", sans-serif`;
      ctx.fillStyle = dim ? "rgba(31, 51, 41, 0.28)" : "#1f3329";
      ctx.textBaseline = "top";
      const max = node.kind === "merchant" ? 16 : node.kind === "category" ? 14 : 12;
      const lines = wrapLines(node.label, max, node.kind === "evidence" ? 2 : 3);
      const ox = node.x + node.r + 7;
      const oy = node.y - (lines.length * 12) / 2;
      lines.forEach((line, i) => ctx.fillText(line, ox, oy + i * 13));
    }
  });

  ctx.restore();
}

export function focusCamera(_cam: Cam2, node: KgNode, k = 1.6): Cam2 {
  return { x: node.x, y: node.y, k };
}

function wrapLines(text: string, max: number, rows: number) {
  const t = text.replace(/\s+/g, " ").trim();
  const parts: string[] = [];
  let rest = t;
  while (rest && parts.length < rows) {
    if (rest.length <= max) {
      parts.push(rest);
      rest = "";
      break;
    }
    parts.push(rest.slice(0, max));
    rest = rest.slice(max);
  }
  if (rest && parts.length) parts[parts.length - 1] = wrapLabel(parts[parts.length - 1], max);
  return parts;
}
