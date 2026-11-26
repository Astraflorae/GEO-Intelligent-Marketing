import * as THREE from "three";
import type { Cam3, KgLink, KgNode } from "./types";

export type View3Handle = {
  renderer: THREE.WebGLRenderer;
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
  nodeMeshes: Map<string, THREE.Mesh>;
  edgeLines: THREE.Line[];
  dispose: () => void;
  setCam: (cam: Cam3) => void;
  pick: (x: number, y: number) => string | null;
};

const COLOR: Record<string, number> = {
  merchant: 0xc6b184,
  job: 0x6f927c,
  page: 0xd5e4d8,
  item: 0xfff6e8,
  conflict: 0xc9897c,
  processing: 0xc6b184,
  manual: 0x8daf98,
  bundle: 0xb7c4b8,
  category: 0x8daf98,
  entity: 0xfff6e8,
  evidence: 0xd5e4d8,
};

function hash(id: string) {
  let h = 0;
  for (let i = 0; i < id.length; i += 1) h = (h * 33 + id.charCodeAt(i)) | 0;
  return h;
}

export function createView3d(canvas: HTMLCanvasElement): View3Handle | null {
  let renderer: THREE.WebGLRenderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "default" });
  } catch {
    return null;
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(46, 1, 1, 4000);
  const hemi = new THREE.HemisphereLight(0xf3eee2, 0x3f5f4d, 1.05);
  scene.add(hemi);
  const key = new THREE.DirectionalLight(0xfff6e4, 0.55);
  key.position.set(120, 180, 90);
  scene.add(key);
  const nodeMeshes = new Map<string, THREE.Mesh>();
  const edgeLines: THREE.Line[] = [];
  const ray = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const geoCache = new Map<number, THREE.SphereGeometry>();

  const handle: View3Handle = {
    renderer,
    scene,
    camera,
    nodeMeshes,
    edgeLines,
    setCam(cam: Cam3) {
      const { theta, phi, radius, target } = cam;
      camera.position.set(
        target.x + radius * Math.sin(phi) * Math.cos(theta),
        target.y + radius * Math.cos(phi),
        target.z + radius * Math.sin(phi) * Math.sin(theta),
      );
      camera.lookAt(target.x, target.y, target.z);
    },
    pick(x: number, y: number) {
      const rect = canvas.getBoundingClientRect();
      pointer.x = ((x - rect.left) / rect.width) * 2 - 1;
      pointer.y = -((y - rect.top) / rect.height) * 2 + 1;
      ray.setFromCamera(pointer, camera);
      const hits = ray.intersectObjects([...nodeMeshes.values()]);
      const first = hits[0];
      if (!first) return null;
      const found = [...nodeMeshes.entries()].find(([, mesh]) => mesh === first.object);
      return found ? found[0] : null;
    },
    dispose() {
      edgeLines.forEach((line) => {
        scene.remove(line);
        line.geometry.dispose();
        (line.material as THREE.Material).dispose();
      });
      nodeMeshes.forEach((mesh) => {
        scene.remove(mesh);
        (mesh.material as THREE.Material).dispose();
      });
      nodeMeshes.clear();
      geoCache.forEach((g) => g.dispose());
      geoCache.clear();
      renderer.dispose();
      renderer.forceContextLoss();
    },
  };
  return handle;
}

export function syncView3d(
  handle: View3Handle,
  nodes: KgNode[],
  links: KgLink[],
  lookup: Map<string, KgNode>,
  focus: Set<string> | null,
  hover: string | null,
) {
  const { scene, nodeMeshes, edgeLines } = handle;
  const live = new Set(nodes.map((n) => n.id));
  nodeMeshes.forEach((mesh, id) => {
    if (!live.has(id)) {
      scene.remove(mesh);
      (mesh.material as THREE.Material).dispose();
      nodeMeshes.delete(id);
    }
  });
  nodes.forEach((node) => {
    let mesh = nodeMeshes.get(node.id);
    if (!mesh) {
      const mat = new THREE.MeshStandardMaterial({
        color: COLOR[node.kind] ?? 0xd5e4d8,
        roughness: 0.38,
        metalness: 0.08,
        transparent: true,
        opacity: 0.92,
      });
      mesh = new THREE.Mesh(new THREE.SphereGeometry(node.r, 18, 14), mat);
      nodeMeshes.set(node.id, mesh);
      scene.add(mesh);
    }
    mesh.position.set(node.x, node.z, node.y);
    const dim = Boolean(focus && !focus.has(node.id));
    const mat = mesh.material as THREE.MeshStandardMaterial;
    mat.opacity = dim ? 0.18 : hover === node.id ? 1 : 0.92;
    mat.color.setHex(node.status === "failed" ? 0x9a5a4a : COLOR[node.kind] ?? 0xd5e4d8);
  });

  edgeLines.forEach((line) => {
    scene.remove(line);
    line.geometry.dispose();
    (line.material as THREE.Material).dispose();
  });
  edgeLines.length = 0;
  links.forEach((link) => {
    const a = lookup.get(typeof link.source === "string" ? link.source : (link.source as KgNode).id);
    const b = lookup.get(typeof link.target === "string" ? link.target : (link.target as KgNode).id);
    if (!a || !b) return;
    const dim = focus && !focus.has(a.id) && !focus.has(b.id);
    const mx = (a.x + b.x) / 2;
    const my = (a.y + b.y) / 2;
    const mz = (a.z + b.z) / 2;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const len = Math.hypot(dx, dy) || 1;
    const sign = hash(link.id) & 1 ? 1 : -1;
    const ox = (-dy / len) * Math.min(36, len * 0.2) * sign;
    const curve = new THREE.QuadraticBezierCurve3(
      new THREE.Vector3(a.x, a.z, a.y),
      new THREE.Vector3(mx + ox, mz + 18, my),
      new THREE.Vector3(b.x, b.z, b.y),
    );
    const pts = curve.getPoints(14);
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = new THREE.LineBasicMaterial({
      color: link.relation === "conflict" ? 0x9a5a4a : 0x3f5f4d,
      transparent: true,
      opacity: dim ? 0.08 : 0.42,
    });
    const line = new THREE.Line(geo, mat);
    scene.add(line);
    edgeLines.push(line);
  });
}

