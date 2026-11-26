import { useReducedMotion } from "motion/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { listItems, type KnowledgeGraphPayload, type KnowledgeItem } from "../../api/knowledge";
import { useVisual } from "../VisualProvider";
import { buildGraph, filterGraph, neighbors, wrapLabel } from "./buildGraph";
import { buildMindGraph } from "./buildMind";
import { drawGraph2d, focusCamera, hitNode, type Cam2 } from "./draw2d";
import { mergePositions, relayout, startSim, type SimHandle } from "./forceSim";
import { layoutMind } from "./layoutMind";
import { defaultCam3, focusCam3, type Cam3, type GraphKind, type KgNode, type OrgMode, type VizMode } from "./types";
import type { View3Handle } from "./view3d";

const KIND_LABEL: Record<GraphKind, string> = {
  merchant: "商家",
  job: "任务",
  page: "页面",
  item: "知识",
  conflict: "冲突",
  processing: "处理中",
  manual: "无页面",
  bundle: "聚合",
  category: "分类",
  entity: "实体",
  evidence: "证据",
};

type Props = {
  merchantId: string;
  payload: KnowledgeGraphPayload | null;
  categories: { key: string; title: string }[];
};

export function KnowledgeGraph({ merchantId, payload, categories }: Props) {
  const reduceMotion = useReducedMotion();
  const { fx, webgl } = useVisual();
  const reduced = Boolean(reduceMotion) || !fx;
  const host = useRef<HTMLDivElement>(null);
  const canvas2 = useRef<HTMLCanvasElement>(null);
  const canvas3 = useRef<HTMLCanvasElement>(null);
  const simRef = useRef<SimHandle | null>(null);
  const cam2 = useRef<Cam2>({ x: 0, y: 0, k: 0.92 });
  const cam3 = useRef<Cam3>(defaultCam3());
  const view3 = useRef<View3Handle | null>(null);
  const sync3 = useRef<typeof import("./view3d").syncView3d | null>(null);
  const drag = useRef<{ id: string; dx: number; dy: number } | null>(null);
  const pan = useRef<{ x: number; y: number; cx: number; cy: number; rotating?: boolean; lastX?: number; lastY?: number } | null>(null);
  const downAt = useRef({ x: 0, y: 0 });
  const hoverId = useRef<string | null>(null);
  const focusRef = useRef<Set<string> | null>(null);
  const flow = useRef(0);
  const autoRotate = useRef(false);
  const userTouched3d = useRef(false);
  const nodesRef = useRef<KgNode[]>([]);
  const lookupRef = useRef<Map<string, KgNode>>(new Map());
  const linksRef = useRef<{ id: string; source: string; target: string; relation: "crawl" | "conflict" | "category" | "evidence" }[]>([]);

  const [org, setOrg] = useState<OrgMode>("mind");
  const [viz, setViz] = useState<VizMode>("mind");
  const [auto, setAuto] = useState(false);
  const [hover, setHover] = useState<KgNode | null>(null);
  const [selected, setSelected] = useState<KgNode | null>(null);
  const [focusId, setFocusId] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [minCred, setMinCred] = useState(0);
  const [hiddenKinds, setHiddenKinds] = useState<Set<GraphKind>>(new Set());
  const [expandedPages, setExpandedPages] = useState<Set<string>>(new Set());
  const [expandManual, setExpandManual] = useState(false);
  const [expandedCats, setExpandedCats] = useState<Set<string>>(new Set());
  const [expandedEntities, setExpandedEntities] = useState<Set<string>>(new Set());
  const [itemsByPage, setItemsByPage] = useState<Record<string, KnowledgeItem[]>>({});
  const [orphans, setOrphans] = useState<KnowledgeItem[]>([]);
  const [drawerItem, setDrawerItem] = useState<KnowledgeItem | null>(null);
  const [notice, setNotice] = useState("");
  const [webglOk, setWebglOk] = useState(webgl);

  const expanded = useMemo(
    () => ({ pages: expandedPages, manual: expandManual, categories: expandedCats, entities: expandedEntities }),
    [expandedPages, expandManual, expandedCats, expandedEntities],
  );

  const built = useMemo(() => {
    if (org === "mind") return buildMindGraph(payload, expanded);
    return buildGraph(payload, expanded, itemsByPage, orphans);
  }, [org, payload, expanded, itemsByPage, orphans]);

  const kindsFilter = useMemo(() => {
    const all: GraphKind[] = [
      "merchant",
      "job",
      "page",
      "item",
      "conflict",
      "processing",
      "manual",
      "bundle",
      "category",
      "entity",
      "evidence",
    ];
    return new Set(all.filter((k) => !hiddenKinds.has(k)));
  }, [hiddenKinds]);
  const filtered = useMemo(
    () => filterGraph(built, { kinds: kindsFilter, category, minCredibility: minCred }),
    [built, kindsFilter, category, minCred],
  );

  const effectiveViz: VizMode = viz === "3d" && webglOk ? "3d" : viz === "3d" ? "2d" : viz;
  const useForce = effectiveViz !== "mind";

  useEffect(() => {
    if (viz === "3d" && !webglOk) setNotice("此环境没有可用 WebGL，已回退平面图。");
  }, [viz, webglOk]);

  useEffect(() => {
    autoRotate.current = auto && !reduced && effectiveViz === "3d";
  }, [auto, reduced, effectiveViz]);

  useEffect(() => {
    const prev = simRef.current?.nodes ?? [];
    if (effectiveViz === "mind") {
      layoutMind(filtered.nodes, filtered.links);
      simRef.current?.sim.stop();
      simRef.current = null;
    } else {
      mergePositions(prev, filtered.nodes);
      simRef.current?.sim.stop();
      simRef.current = startSim(filtered.nodes, filtered.links, reduced);
      if (org === "mind") {
        const merchant = filtered.nodes.find((n) => n.kind === "merchant");
        if (merchant) {
          merchant.fx = 0;
          merchant.fy = 0;
        }
      }
    }
    nodesRef.current = filtered.nodes;
    linksRef.current = filtered.links;
    lookupRef.current = new Map(filtered.nodes.map((n) => [n.id, n]));
    return () => {
      simRef.current?.sim.stop();
    };
  }, [filtered, reduced, effectiveViz, org]);

  useEffect(() => {
    if (!focusId) {
      focusRef.current = null;
      return;
    }
    focusRef.current = neighbors(focusId, linksRef.current);
  }, [focusId, filtered]);

  const paint = useCallback(() => {
    const box = host.current;
    const el = effectiveViz === "3d" ? canvas3.current : canvas2.current;
    if (!el || !box) return;
    const w = box.clientWidth;
    const h = box.clientHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (effectiveViz !== "3d") {
      if (el.width !== Math.floor(w * dpr) || el.height !== Math.floor(h * dpr)) {
        el.width = Math.floor(w * dpr);
        el.height = Math.floor(h * dpr);
        el.style.width = `${w}px`;
        el.style.height = `${h}px`;
      }
      const ctx = el.getContext("2d");
      if (!ctx) return;
      drawGraph2d({
        ctx,
        w,
        h,
        dpr,
        cam: cam2.current,
        nodes: nodesRef.current,
        links: linksRef.current,
        lookup: lookupRef.current,
        focus: focusRef.current,
        hover: hoverId.current,
        flow: flow.current,
        fx,
        reduced,
      });
    } else if (view3.current) {
      const renderer = view3.current.renderer;
      renderer.setSize(w, h, false);
      view3.current.camera.aspect = w / Math.max(1, h);
      view3.current.camera.updateProjectionMatrix();
      if (autoRotate.current && !userTouched3d.current) cam3.current.theta += 0.004;
      view3.current.setCam(cam3.current);
      sync3.current?.(view3.current, nodesRef.current, linksRef.current, lookupRef.current, focusRef.current, hoverId.current);
      renderer.render(view3.current.scene, view3.current.camera);
    }
  }, [effectiveViz, fx, reduced]);

  useEffect(() => {
    let raf = 0;
    const loop = () => {
      if (fx && !reduced) flow.current += 0.7;
      paint();
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [paint, fx, reduced]);

  useEffect(() => {
    if (effectiveViz !== "3d") {
      view3.current?.dispose();
      view3.current = null;
      sync3.current = null;
      return;
    }
    const el = canvas3.current;
    if (!el) return;
    let cancelled = false;
    void import("./view3d").then((mod) => {
      if (cancelled || !canvas3.current) return;
      const handle = mod.createView3d(canvas3.current);
      if (!handle) {
        setWebglOk(false);
        setViz("2d");
        return;
      }
      view3.current = handle;
      sync3.current = mod.syncView3d;
    });
    return () => {
      cancelled = true;
      view3.current?.dispose();
      view3.current = null;
      sync3.current = null;
    };
  }, [effectiveViz]);

  useEffect(() => {
    const nodes = [canvas2.current, canvas3.current].filter(Boolean) as HTMLCanvasElement[];
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      event.stopPropagation();
    };
    nodes.forEach((el) => el.addEventListener("wheel", onWheel, { passive: false }));
    return () => nodes.forEach((el) => el.removeEventListener("wheel", onWheel));
  }, [effectiveViz]);

  function resetCam() {
    cam2.current = { x: 0, y: 0, k: 0.92 };
    cam3.current = defaultCam3();
    userTouched3d.current = false;
  }

  function onRelayout() {
    if (effectiveViz === "mind") layoutMind(nodesRef.current, linksRef.current);
    else if (simRef.current) relayout(simRef.current);
  }

  function locate() {
    const q = search.trim().toLowerCase();
    if (!q) return;
    const hit = nodesRef.current.find((n) => `${n.label} ${n.summary}`.toLowerCase().includes(q));
    if (!hit) {
      setNotice("没有匹配的节点。");
      return;
    }
    setFocusId(hit.id);
    setSelected(hit);
    cam2.current = focusCamera(cam2.current, hit, 1.5);
    cam3.current = focusCam3(hit);
    setNotice(`已定位「${wrapLabel(hit.label, 16)}」`);
  }

  function expandAll() {
    const keys = new Set((payload?.categories ?? []).map((c) => c.key));
    setExpandedCats(keys);
    setExpandedEntities(new Set());
    setNotice("已展开到实体层。点实体可看证据。");
  }

  function collapseAll() {
    setExpandedCats(new Set());
    setExpandedEntities(new Set());
    setExpandedPages(new Set());
    setExpandManual(false);
  }

  async function toggleExpand(node: KgNode) {
    if (node.kind === "category") {
      const key = node.id.replace(/^category:/, "");
      const next = new Set(expandedCats);
      if (next.has(key)) {
        next.delete(key);
        setExpandedEntities((cur) => {
          const keep = new Set(cur);
          (payload?.entities ?? []).forEach((entity) => {
            if (entity.category_key === key) keep.delete(entity.id);
          });
          return keep;
        });
      } else next.add(key);
      setExpandedCats(next);
      return;
    }
    if (node.kind === "entity" && node.entityId) {
      const next = new Set(expandedEntities);
      if (next.has(node.entityId)) next.delete(node.entityId);
      else next.add(node.entityId);
      setExpandedEntities(next);
      return;
    }
    if (node.kind === "page" && node.pageId) {
      const next = new Set(expandedPages);
      if (next.has(node.pageId)) {
        next.delete(node.pageId);
        setExpandedPages(next);
        return;
      }
      if (!itemsByPage[node.pageId]) {
        const rows = await listItems(merchantId, { page_id: node.pageId });
        setItemsByPage((cur) => ({ ...cur, [node.pageId!]: rows }));
      }
      next.add(node.pageId);
      setExpandedPages(next);
      return;
    }
    if (node.kind === "manual") {
      if (!expandManual) {
        const rows = await listItems(merchantId, { orphans: true });
        setOrphans(rows);
      }
      setExpandManual((v) => !v);
    }
    if (node.kind === "bundle" && node.pageId) {
      setNotice("该页条目已按上限聚合，避免一次挂上全部知识节点。");
    }
  }

  function openDetail(node: KgNode) {
    setSelected(node);
    setFocusId(node.id);
    if (node.itemId) {
      const fromPages = [...Object.values(itemsByPage).flat(), ...orphans];
      const hit = fromPages.find((item) => item.id === node.itemId);
      if (hit) {
        setDrawerItem(hit);
        return;
      }
      const entity = (payload?.entities ?? []).find((row) => row.id === node.entityId);
      const ev = entity?.evidence.find((row) => row.item_id === node.itemId) ?? entity?.evidence[0];
      if (ev) {
        setDrawerItem({
          id: ev.item_id,
          library_id: payload?.library_id ?? "",
          job_id: payload?.job_id ?? null,
          page_id: null,
          kind: node.category,
          kind_label: entity?.kind_label ?? node.category,
          content: ev.content || ev.snippet,
          source_url: ev.source_url,
          evidence: ev.snippet,
          review_status: "pending",
          trust_status: "extracted",
          version: 1,
          extracted_at: "",
          updated_at: "",
          source_class: "official_site",
          credibility_score: ev.credibility,
          credibility_reasons: [],
          freshness_status: "unknown",
          freshness_days: 0,
          conflict_group_id: null,
          display_label: entity?.label ?? node.label,
          section_title: ev.section_title,
          entity_key: entity?.entity_key,
        });
        return;
      }
    }
    setDrawerItem(null);
  }

  function onPointerDown(event: React.PointerEvent<HTMLCanvasElement>) {
    const el = event.currentTarget;
    const box = host.current;
    if (!el || !box) return;
    el.setPointerCapture(event.pointerId);
    downAt.current = { x: event.clientX, y: event.clientY };
    if (effectiveViz === "3d" && (event.shiftKey || event.button === 1 || event.button === 2)) {
      pan.current = { x: event.clientX, y: event.clientY, cx: cam3.current.target.x, cy: cam3.current.target.z, rotating: false, lastX: event.clientX, lastY: event.clientY };
      autoRotate.current = false;
      setAuto(false);
      userTouched3d.current = true;
      return;
    }
    if (effectiveViz === "3d" && event.button === 0) {
      const id = view3.current?.pick(event.clientX, event.clientY);
      const node = id ? lookupRef.current.get(id) : null;
      pan.current = { x: event.clientX, y: event.clientY, cx: 0, cy: 0, rotating: !id, lastX: event.clientX, lastY: event.clientY };
      if (!id) {
        autoRotate.current = false;
        setAuto(false);
        userTouched3d.current = true;
      } else {
        drag.current = { id: node!.id, dx: 0, dy: 0 };
      }
      return;
    }
    const rect = box.getBoundingClientRect();
    const node = hitNode(nodesRef.current, cam2.current, event.clientX - rect.left, event.clientY - rect.top, box.clientWidth, box.clientHeight);
    if (node) {
      const sim = simRef.current?.sim;
      node.fx = node.x;
      node.fy = node.y;
      drag.current = { id: node.id, dx: 0, dy: 0 };
      sim?.alphaTarget(0.12).restart();
    } else {
      pan.current = { x: event.clientX, y: event.clientY, cx: cam2.current.x, cy: cam2.current.y };
    }
  }

  function onPointerMove(event: React.PointerEvent<HTMLCanvasElement>) {
    const box = host.current;
    if (!box) return;
    const rect = box.getBoundingClientRect();
    if (effectiveViz === "3d" && pan.current && !pan.current.rotating && !drag.current) {
      const dx = event.clientX - pan.current.x;
      const dy = event.clientY - pan.current.y;
      cam3.current.target.x = pan.current.cx - dx * 0.6;
      cam3.current.target.z = pan.current.cy - dy * 0.6;
      return;
    }
    if (effectiveViz === "3d" && pan.current?.rotating) {
      const dx = event.clientX - (pan.current.lastX ?? event.clientX);
      const dy = event.clientY - (pan.current.lastY ?? event.clientY);
      cam3.current.theta -= dx * 0.01;
      cam3.current.phi = Math.min(Math.PI - 0.12, Math.max(0.18, cam3.current.phi - dy * 0.01));
      pan.current.lastX = event.clientX;
      pan.current.lastY = event.clientY;
      autoRotate.current = false;
      setAuto(false);
      userTouched3d.current = true;
      return;
    }
    if (effectiveViz === "3d" && drag.current) return;
    if (drag.current && effectiveViz !== "3d") {
      const cam = cam2.current;
      const wx = (event.clientX - rect.left - box.clientWidth / 2) / cam.k + cam.x;
      const wy = (event.clientY - rect.top - box.clientHeight / 2) / cam.k + cam.y;
      const node = lookupRef.current.get(drag.current.id);
      if (node) {
        node.fx = wx;
        node.fy = wy;
        node.x = wx;
        node.y = wy;
      }
      return;
    }
    if (pan.current && effectiveViz !== "3d") {
      cam2.current.x = pan.current.cx - (event.clientX - pan.current.x) / cam2.current.k;
      cam2.current.y = pan.current.cy - (event.clientY - pan.current.y) / cam2.current.k;
      return;
    }
    if (effectiveViz !== "3d") {
      const node = hitNode(nodesRef.current, cam2.current, event.clientX - rect.left, event.clientY - rect.top, box.clientWidth, box.clientHeight);
      hoverId.current = node?.id ?? null;
      setHover(node);
    } else {
      const id = view3.current?.pick(event.clientX, event.clientY) ?? null;
      hoverId.current = id;
      setHover(id ? lookupRef.current.get(id) ?? null : null);
    }
  }

  function onPointerUp(event: React.PointerEvent<HTMLCanvasElement>) {
    const moved = Math.hypot(event.clientX - downAt.current.x, event.clientY - downAt.current.y);
    const dragged = drag.current;
    const expandable = (kind: GraphKind) => kind === "page" || kind === "manual" || kind === "bundle" || kind === "category" || kind === "entity";
    if (dragged) {
      const node = lookupRef.current.get(dragged.id);
      if (node && useForce && node.kind !== "merchant") {
        node.fx = null;
        node.fy = null;
      }
      simRef.current?.sim.alphaTarget(0);
      if (moved < 6 && node) {
        openDetail(node);
        if (expandable(node.kind)) void toggleExpand(node);
      }
    } else if (moved < 6 && effectiveViz === "3d") {
      const id = view3.current?.pick(event.clientX, event.clientY);
      const node = id ? lookupRef.current.get(id) : null;
      if (node) {
        openDetail(node);
        if (expandable(node.kind)) void toggleExpand(node);
      }
    }
    drag.current = null;
    pan.current = null;
  }

  function onWheel(event: React.WheelEvent<HTMLCanvasElement>) {
    event.preventDefault();
    event.stopPropagation();
    if (effectiveViz === "3d") {
      cam3.current.radius = Math.min(1600, Math.max(140, cam3.current.radius * (event.deltaY > 0 ? 1.08 : 0.92)));
      autoRotate.current = false;
      setAuto(false);
      userTouched3d.current = true;
      return;
    }
    const box = host.current;
    if (!box) return;
    const factor = event.deltaY > 0 ? 0.92 : 1.08;
    cam2.current.k = Math.min(4, Math.max(0.28, cam2.current.k * factor));
  }

  async function enterFullscreen() {
    const el = host.current?.closest(".kg-frame") ?? host.current;
    if (!el) return;
    if (document.fullscreenElement) await document.exitFullscreen();
    else await el.requestFullscreen();
  }

  const counts = filtered.counts;
  const crawlN = filtered.links.filter((l) => l.relation === "crawl").length;
  const categoryN = filtered.links.filter((l) => l.relation === "category").length;
  const evidenceN = filtered.links.filter((l) => l.relation === "evidence").length;
  const conflictN = filtered.links.filter((l) => l.relation === "conflict").length;
  const legendKinds: GraphKind[] =
    org === "mind" ? ["merchant", "category", "entity", "evidence"] : ["merchant", "job", "page", "item", "conflict", "processing", "manual", "bundle"];

  if (!payload) {
    return <p className="text-sm text-muted">没有商家资料，不绘制关系图。</p>;
  }

  return (
    <div className="kg-shell">
      <div className="kg-toolbar">
        <div className="flex flex-wrap gap-1">
          <button type="button" className={chip(org === "mind")} onClick={() => { setOrg("mind"); setViz("mind"); }}>
            知识思维导图
          </button>
          <button type="button" className={chip(org === "crawl")} onClick={() => { setOrg("crawl"); setViz("2d"); }}>
            采集来源
          </button>
        </div>
        <div className="flex flex-wrap gap-1">
          <button type="button" className={chip(effectiveViz === "mind")} disabled={org !== "mind"} onClick={() => setViz("mind")}>
            导图
          </button>
          <button type="button" className={chip(effectiveViz === "2d")} onClick={() => setViz("2d")}>
            平面
          </button>
          <button type="button" className={chip(viz === "3d")} onClick={() => setViz("3d")}>
            立体
          </button>
          <button type="button" className={chip(auto)} disabled={effectiveViz !== "3d" || reduced} onClick={() => { userTouched3d.current = false; setAuto((v) => !v); }}>
            自动旋转
          </button>
          <button type="button" className={chip(false)} onClick={onRelayout}>
            重新布局
          </button>
          <button type="button" className={chip(false)} onClick={resetCam}>
            复位镜头
          </button>
          <button type="button" className={chip(false)} onClick={() => void enterFullscreen()}>
            全屏
          </button>
          {org === "mind" ? (
            <>
              <button type="button" className={chip(false)} onClick={expandAll}>
                全部展开
              </button>
              <button type="button" className={chip(false)} onClick={collapseAll}>
                全部收起
              </button>
            </>
          ) : null}
        </div>
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") locate();
            }}
            placeholder="搜索并定位节点"
            className="min-w-[140px] flex-1 border-b border-line bg-transparent py-1 text-xs outline-none"
          />
          <button type="button" className="text-xs text-pine" onClick={locate}>
            定位
          </button>
          <select value={category} onChange={(e) => setCategory(e.target.value)} className="bg-transparent text-xs text-ink outline-none">
            <option value="">全部分类</option>
            {categories.map((item) => (
              <option key={item.key} value={item.key}>
                {item.title}
              </option>
            ))}
          </select>
          <label className="flex items-center gap-1 text-xs text-muted">
            可信
            <input type="range" min={0} max={90} step={10} value={minCred} onChange={(e) => setMinCred(Number(e.target.value))} />
            {minCred}
          </label>
        </div>
      </div>
      <div className="kg-legend">
        {legendKinds.map((kind) => (
          <button
            key={kind}
            type="button"
            className={`kg-legend-item ${hiddenKinds.has(kind) ? "opacity-40" : ""}`}
            onClick={() =>
              setHiddenKinds((cur) => {
                const next = new Set(cur);
                if (next.has(kind)) next.delete(kind);
                else next.add(kind);
                return next;
              })
            }
          >
            <i className={`kg-dot kg-dot-${kind}`} />
            {KIND_LABEL[kind]} {counts[kind] ?? 0}
          </button>
        ))}
        <span className="text-xs text-pine">分类边 {categoryN}</span>
        <span className="text-xs text-pine">采集边 {crawlN}</span>
        <span className="text-xs text-muted">证据边 {evidenceN}</span>
        <span className="text-xs text-muted">冲突边 {conflictN}</span>
        <span className="text-xs text-muted">语义边 {payload.semantic_edges}（库中无实体关系，不编造）</span>
      </div>
      <div
        ref={host}
        className="kg-stage"
        onPointerLeave={() => {
          hoverId.current = null;
          setHover(null);
        }}
      >
        <canvas
          ref={canvas2}
          className={`kg-canvas ${effectiveViz !== "3d" ? "is-active" : "is-idle"}`}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerLeave={() => {
            hoverId.current = null;
            setHover(null);
          }}
          onWheel={onWheel}
          role="img"
          aria-label={org === "mind" ? "知识思维导图" : "知识采集平面关系"}
        />
        <canvas
          ref={canvas3}
          className={`kg-canvas ${effectiveViz === "3d" ? "is-active" : "is-idle"}`}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerLeave={() => {
            hoverId.current = null;
            setHover(null);
          }}
          onWheel={onWheel}
          role="img"
          aria-label="知识立体关系"
        />
        {hover ? (
          <div className="kg-tip">
            <p className="text-xs text-pine">{KIND_LABEL[hover.kind]} · {hover.status}</p>
            <p className="text-sm text-ink">{wrapLabel(hover.label, 28)}</p>
            <p className="mt-1 text-xs leading-5 text-muted">{wrapLabel(hover.summary, 72)}</p>
          </div>
        ) : null}
      </div>
      {notice ? <p className="mt-2 text-xs text-pine">{notice}</p> : null}
      {selected ? (
        <aside className="kg-drawer" aria-label="节点详情">
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="text-xs text-pine">{KIND_LABEL[selected.kind]}</p>
              <h3 className="mt-1 font-display text-lg text-ink">{selected.label}</h3>
            </div>
            <button type="button" className="text-xs text-muted" onClick={() => { setSelected(null); setDrawerItem(null); setFocusId(null); }}>
              关闭
            </button>
          </div>
          {drawerItem ? (
            <div className="mt-3 space-y-2 text-sm leading-6 text-ink">
              <p>{drawerItem.content}</p>
              <p className="text-xs text-muted">
                {drawerItem.kind_label} · 可信 {drawerItem.credibility_score} · {drawerItem.source_url || "无网址"}
              </p>
              <p className="text-xs text-pine">{drawerItem.evidence}</p>
            </div>
          ) : (
            <p className="mt-3 text-sm leading-6 text-pine">{selected.summary || "没有更多字段。"}</p>
          )}
          {selected.kind === "category" || selected.kind === "entity" || selected.kind === "page" ? (
            <button type="button" className="mt-3 text-xs text-pine" onClick={() => void toggleExpand(selected)}>
              展开或收起子节点
            </button>
          ) : null}
        </aside>
      ) : null}
    </div>
  );
}

function chip(on: boolean) {
  return `rounded-full px-3 py-1 text-xs ${on ? "bg-ink text-white" : "bg-white text-ink"}`;
}
