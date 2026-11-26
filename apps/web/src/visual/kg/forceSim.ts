import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type Simulation,
} from "d3-force";
import type { KgLink, KgNode } from "./types";

export type SimHandle = {
  sim: Simulation<KgNode, KgLink>;
  nodes: KgNode[];
  links: (KgLink & { source: KgNode | string; target: KgNode | string })[];
};

export function mergePositions(prev: KgNode[], next: KgNode[]) {
  const map = new Map(prev.map((n) => [n.id, n]));
  next.forEach((node) => {
    const old = map.get(node.id);
    if (old) {
      node.x = old.x;
      node.y = old.y;
      node.vx = old.vx;
      node.vy = old.vy;
    }
  });
  return next;
}

export function startSim(nodes: KgNode[], links: KgLink[], reduced: boolean): SimHandle {
  const simLinks = links.map((l) => ({ ...l }));
  const sim = forceSimulation(nodes)
    .force(
      "link",
      forceLink<KgNode, KgLink>(simLinks)
        .id((d) => d.id)
        .distance((d) => (d.relation === "conflict" ? 70 : d.relation === "category" ? 120 : 92))
        .strength(0.55),
    )
    .force("charge", forceManyBody().strength(reduced ? -140 : -220))
    .force(
      "collide",
      forceCollide<KgNode>().radius((d) => d.r + (d.kind === "category" || d.kind === "merchant" ? 28 : 18)).iterations(2),
    )
    .force("x", forceX(0).strength(0.03))
    .force("y", forceY(0).strength(0.03))
    .alpha(0.85)
    .alphaDecay(reduced ? 0.08 : 0.028);
  return { sim, nodes, links: simLinks };
}

export function relayout(handle: SimHandle) {
  handle.sim.alpha(0.9).restart();
}
