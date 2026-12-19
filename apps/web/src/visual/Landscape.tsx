import { useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";
import { MistGL } from "./MistGL";
import type { LandscapeTone } from "./prefs";
import { useVisual } from "./VisualProvider";

type LandscapeProps = {
  tone: LandscapeTone;
};

function ridge(context: CanvasRenderingContext2D, width: number, height: number, base: number, amp: number, seed: number, fill: string) {
  context.beginPath();
  context.moveTo(0, height);
  context.lineTo(0, height * base);
  for (let x = 0; x <= width; x += 8) {
    const n = Math.sin(x * 0.006 + seed) * amp + Math.sin(x * 0.018 + seed * 1.7) * amp * 0.35;
    const peak = Math.abs(Math.sin(x * 0.004 + seed * 0.5)) * amp * 0.8;
    context.lineTo(x, height * base - n - peak);
  }
  context.lineTo(width, height);
  context.closePath();
  context.fillStyle = fill;
  context.fill();
}

function pine(context: CanvasRenderingContext2D, x: number, y: number, scale: number, color: string) {
  context.fillStyle = color;
  context.beginPath();
  context.moveTo(x, y - 38 * scale);
  context.lineTo(x + 12 * scale, y - 12 * scale);
  context.lineTo(x + 4 * scale, y - 12 * scale);
  context.lineTo(x + 16 * scale, y + 6 * scale);
  context.lineTo(x + 5 * scale, y + 6 * scale);
  context.lineTo(x + 10 * scale, y + 22 * scale);
  context.lineTo(x - 10 * scale, y + 22 * scale);
  context.lineTo(x - 5 * scale, y + 6 * scale);
  context.lineTo(x - 16 * scale, y + 6 * scale);
  context.lineTo(x - 4 * scale, y - 12 * scale);
  context.lineTo(x - 12 * scale, y - 12 * scale);
  context.closePath();
  context.fill();
}

function bloom(context: CanvasRenderingContext2D, x: number, y: number, r: number, a: number) {
  const g = context.createRadialGradient(x, y, 0, x, y, r);
  g.addColorStop(0, `rgba(48, 74, 60, ${a})`);
  g.addColorStop(0.45, `rgba(85, 123, 102, ${a * 0.35})`);
  g.addColorStop(1, "rgba(48, 74, 60, 0)");
  context.fillStyle = g;
  context.beginPath();
  context.arc(x, y, r, 0, Math.PI * 2);
  context.fill();
}

export function Landscape({ tone }: LandscapeProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const reduceMotion = useReducedMotion();
  const { fx, webgl } = useVisual();
  const reduce = Boolean(reduceMotion) || !fx;
  const mouse = useRef({ x: 0.5, y: 0.4 });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || tone === "still") return;
    const context = canvas.getContext("2d");
    if (!context) return;
    let frame = 0;
    let sized = "";
    const immersive = tone === "immersive";
    const particles = Array.from({ length: immersive ? 36 : 16 }, (_, i) => ({
      x: (i * 97) % 1000 / 1000,
      y: (i * 53) % 1000 / 1000,
      s: 0.4 + (i % 5) * 0.12,
      k: i % 2 === 0,
    }));
    const onMove = (event: PointerEvent) => {
      mouse.current = { x: event.clientX / window.innerWidth, y: event.clientY / window.innerHeight };
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    const draw = (time: number) => {
      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      const next = `${width}x${height}x${ratio}`;
      if (next !== sized) {
        sized = next;
        canvas.width = Math.max(1, Math.floor(width * ratio));
        canvas.height = Math.max(1, Math.floor(height * ratio));
      }
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      const t = reduce ? 0 : time * 0.00018;
      const px = (mouse.current.x - 0.5) * (immersive ? 28 : 10);
      const py = (mouse.current.y - 0.5) * (immersive ? 16 : 6);
      context.clearRect(0, 0, width, height);

      const paper = context.createLinearGradient(0, 0, 0, height);
      paper.addColorStop(0, immersive ? "#dfe8df" : "#f3efe4");
      paper.addColorStop(0.45, "#e7efe6");
      paper.addColorStop(1, "#d5e0d4");
      context.fillStyle = paper;
      context.fillRect(0, 0, width, height);

      context.globalAlpha = 0.09;
      for (let i = 0; i < 180; i += 1) {
        const gx = ((i * 67) % width) + Math.sin(i) * 8;
        const gy = ((i * 41) % height) + Math.cos(i * 0.7) * 8;
        context.fillStyle = i % 3 === 0 ? "#c6b184" : "#304a3c";
        context.fillRect(gx, gy, 1.2, 1.2);
      }
      context.globalAlpha = 1;

      const light = context.createRadialGradient(
        width * mouse.current.x,
        height * mouse.current.y * 0.7,
        20,
        width * mouse.current.x,
        height * mouse.current.y * 0.7,
        width * 0.55,
      );
      light.addColorStop(0, "rgba(232, 236, 214, 0.28)");
      light.addColorStop(1, "rgba(232, 236, 214, 0)");
      context.fillStyle = light;
      context.fillRect(0, 0, width, height);

      context.save();
      context.translate(px * 0.25, py * 0.2);
      ridge(context, width, height, 0.52, 42, 1.1 + t, "rgba(125, 158, 138, 0.35)");
      context.restore();
      context.save();
      context.translate(px * 0.5, py * 0.35);
      ridge(context, width, height, 0.62, 58, 2.4 + t * 0.7, "rgba(85, 123, 102, 0.42)");
      context.restore();
      context.save();
      context.translate(px * 0.85, py * 0.5);
      ridge(context, width, height, 0.74, 74, 0.6 - t * 0.4, "rgba(48, 74, 60, 0.55)");
      pine(context, width * 0.12 + px, height * 0.78 + py * 0.2, immersive ? 1.4 : 0.9, "rgba(32, 52, 42, 0.72)");
      pine(context, width * 0.2 + px * 0.8, height * 0.82 + py * 0.15, immersive ? 1.1 : 0.7, "rgba(32, 52, 42, 0.55)");
      pine(context, width * 0.86 - px, height * 0.8, 1.05, "rgba(32, 52, 42, 0.6)");
      context.restore();

      const inkT = reduce ? 1 : 0.55 + 0.45 * Math.sin(t * 4);
      bloom(context, width * 0.18 + px, height * 0.3 + py, 140, 0.08 * inkT);
      bloom(context, width * 0.78 - px, height * 0.22, 180, 0.07);
      if (immersive) bloom(context, width * 0.5, height * 0.7, 220, 0.05);

      context.strokeStyle = "rgba(198, 177, 132, 0.22)";
      context.lineWidth = 1;
      context.beginPath();
      for (let x = 0; x <= width; x += 6) {
        const y = height * 0.86 + Math.sin(x * 0.01 + t * 8) * 7;
        if (x === 0) context.moveTo(x, y);
        else context.lineTo(x, y);
      }
      context.stroke();

      particles.forEach((p, i) => {
        const x = ((p.x + t * p.s * 0.08) % 1) * width;
        const y = ((p.y + Math.sin(t * 3 + i) * 0.02) % 1) * height;
        context.fillStyle = p.k ? "rgba(198, 177, 132, 0.45)" : "rgba(85, 123, 102, 0.35)";
        context.fillRect(x, y, p.k ? 7 : 2, 1);
      });

      if (!reduce) frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onMove);
    };
  }, [reduce, tone]);

  if (tone === "still") return <div className="paper-grain pointer-events-none absolute inset-0" aria-hidden="true" />;

  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
      {webgl && fx ? <MistGL tone={tone} enabled={fx} reduce={reduce} /> : null}
      <canvas ref={canvasRef} className="absolute inset-0 h-full w-full" />
      <div className="paper-grain absolute inset-0" />
      <div className={`absolute inset-0 ${tone === "light" ? "bg-[#f3efe4]/82" : "bg-[#efe8d8]/32"}`} />
    </div>
  );
}
