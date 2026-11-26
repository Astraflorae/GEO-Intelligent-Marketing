import type { KgLink, KgNode } from "./types";

type Tree = { node: KgNode; children: Tree[] };

export function layoutMind(nodes: KgNode[], links: KgLink[]) {
  if (!nodes.length) return nodes;
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const children = new Map<string, string[]>();
  links.forEach((link) => {
    const list = children.get(link.source) ?? [];
    list.push(link.target);
    children.set(link.source, list);
  });
  const childIds = new Set(links.map((l) => l.target));
  const roots = nodes.filter((n) => !childIds.has(n.id));
  const root = roots.find((n) => n.kind === "merchant") ?? roots[0];

  function build(id: string, seen: Set<string>): Tree | null {
    const node = byId.get(id);
    if (!node || seen.has(id)) return null;
    seen.add(id);
    const kids = (children.get(id) ?? []).map((cid) => build(cid, seen)).filter(Boolean) as Tree[];
    return { node, children: kids };
  }

  const tree = build(root.id, new Set());
  if (!tree) return nodes;

  function leafWeight(t: Tree): number {
    if (!t.children.length) return 1;
    return t.children.reduce((s, c) => s + leafWeight(c), 0);
  }

  const spread = Math.max(Math.PI * 1.35, Math.min(Math.PI * 1.85, leafWeight(tree) * 0.22));
  place(tree, 0, 0, -spread / 2, spread / 2, 0);
  return nodes;
}

function place(tree: Tree, x: number, y: number, a0: number, a1: number, depth: number) {
  tree.node.x = x;
  tree.node.y = y;
  tree.node.fx = x;
  tree.node.fy = y;
  if (!tree.children.length) return;
  const weights = tree.children.map((c) => Math.max(1, subtree(c)));
  const total = weights.reduce((s, w) => s + w, 0);
  let cursor = a0;
  const radius = 118 + depth * 86 + Math.min(40, tree.children.length * 4);
  tree.children.forEach((child, i) => {
    const span = ((a1 - a0) * weights[i]) / total;
    const mid = cursor + span / 2;
    const nx = x + Math.cos(mid) * radius;
    const ny = y + Math.sin(mid) * radius;
    place(child, nx, ny, cursor, cursor + span, depth + 1);
    cursor += span;
  });
}

function subtree(t: Tree): number {
  if (!t.children.length) return 1.2;
  return t.children.reduce((s, c) => s + subtree(c), 0.35);
}
