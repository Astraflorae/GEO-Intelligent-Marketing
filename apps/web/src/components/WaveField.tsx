import { useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";

export function WaveField() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const reduce = useReducedMotion();

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const context = canvas.getContext("2d");
    if (!context) return;
    let frame = 0;
    let sized = "";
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
      context.clearRect(0, 0, width, height);
      context.lineWidth = 1;
      [0.28, 0.46, 0.66].forEach((band, index) => {
        context.beginPath();
        context.strokeStyle = index === 1 ? "rgba(198, 177, 132, 0.45)" : "rgba(85, 123, 102, 0.28)";
        for (let x = 0; x <= width; x += 4) {
          const y = height * band + Math.sin(x * 0.012 + time * 0.0006 + index) * (8 + index * 3);
          if (x === 0) context.moveTo(x, y);
          else context.lineTo(x, y);
        }
        context.stroke();
      });
      if (!reduce) frame = requestAnimationFrame(draw);
    };
    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, [reduce]);

  return <canvas ref={canvasRef} className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden="true" />;
}
