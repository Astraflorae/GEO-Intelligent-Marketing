import gsap from "gsap";
import { useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";

export function BrandMark() {
  const ring = useRef<SVGCircleElement>(null);
  const reduce = useReducedMotion();

  useEffect(() => {
    const element = ring.current;
    if (!element) return;
    const length = 2 * Math.PI * 15;
    element.style.strokeDasharray = `${length}`;
    if (reduce) {
      element.style.strokeDashoffset = "0";
      return;
    }
    element.style.strokeDashoffset = `${length}`;
    const tween = gsap.to(element, { strokeDashoffset: 0, duration: 1.15, ease: "power2.out", delay: 0.12 });
    return () => {
      tween.kill();
    };
  }, [reduce]);

  return (
    <svg viewBox="0 0 40 40" className="h-9 w-9 shrink-0" aria-hidden="true">
      <circle ref={ring} cx="20" cy="20" r="15" fill="none" stroke="#C6B184" strokeWidth="1.25" />
      <circle cx="20" cy="20" r="4.5" fill="#8DAF98" />
    </svg>
  );
}
