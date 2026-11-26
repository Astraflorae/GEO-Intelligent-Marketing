import type { KnowledgeConflict, KnowledgeGraphPayload, KnowledgeItem } from "../../api/knowledge";

export type GraphKind =
  | "merchant"
  | "job"
  | "page"
  | "item"
  | "conflict"
  | "processing"
  | "manual"
  | "bundle"
  | "category"
  | "entity"
  | "evidence";

export type GraphRelation = "crawl" | "conflict" | "category" | "evidence";

export type OrgMode = "mind" | "crawl";
export type VizMode = "mind" | "2d" | "3d";

export type KgNode = {
  id: string;
  kind: GraphKind;
  label: string;
  summary: string;
  status: string;
  category: string;
  credibility: number;
  childCount: number;
  pageId?: string;
  itemId?: string;
  entityId?: string;
  sourceUrl?: string;
  r: number;
  x: number;
  y: number;
  z: number;
  vx?: number;
  vy?: number;
  fx?: number | null;
  fy?: number | null;
  index?: number;
};

export type KgLink = {
  id: string;
  source: string;
  target: string;
  relation: GraphRelation;
};

export type GraphFilters = {
  kinds: Set<GraphKind>;
  category: string;
  minCredibility: number;
  query: string;
};

export type ExpandedSets = {
  pages: Set<string>;
  manual: boolean;
  categories: Set<string>;
  entities: Set<string>;
};

export type GraphBuild = {
  nodes: KgNode[];
  links: KgLink[];
  counts: Record<string, number>;
};

export type Cam3 = {
  theta: number;
  phi: number;
  radius: number;
  target: { x: number; y: number; z: number };
};

export function defaultCam3(): Cam3 {
  return { theta: 0.4, phi: 1.05, radius: 520, target: { x: 0, y: 40, z: 0 } };
}

export function focusCam3(node: KgNode): Cam3 {
  return { theta: 0.55, phi: 1.1, radius: 220, target: { x: node.x, y: node.z, z: node.y } };
}

export type Payload = KnowledgeGraphPayload;
export type ItemRow = KnowledgeItem;
export type ConflictRow = KnowledgeConflict;
