import gsap from "gsap";
import { useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";

export function BrandMark() {
  const ring = useRef<SVGCircleElement>(null);
  const mountain = useRef<SVGPathElement>(null);
  const reduce = useReducedMotion();

  useEffect(() => {
    const element = ring.current;
    const ridge = mountain.current;
    if (!element || !ridge) return;
    const length = 2 * Math.PI * 15;
    const pathLen = ridge.getTotalLength();
    element.style.strokeDasharray = `${length}`;
    ridge.style.strokeDasharray = `${pathLen}`;
    if (reduce) {
      element.style.strokeDashoffset = "0";
      ridge.style.strokeDashoffset = "0";
      return;
    }
    element.style.strokeDashoffset = `${length}`;
    ridge.style.strokeDashoffset = `${pathLen}`;
    const tween = gsap.timeline();
    tween.to(element, { strokeDashoffset: 0, duration: 1.15, ease: "power2.out" }, 0.08);
    tween.to(ridge, { strokeDashoffset: 0, duration: 1.05, ease: "power2.inOut" }, 0.2);
    return () => {
      tween.kill();
    };
  }, [reduce]);

  return (
    <svg viewBox="0 0 40 40" className="h-9 w-9 shrink-0" aria-hidden="true">
      <circle ref={ring} cx="20" cy="20" r="15" fill="rgba(143,175,152,0.35)" stroke="#C6B184" strokeWidth="1.25" />
      <path ref={mountain} d="M8 26c3.5-7 7-11 12-11s8.5 4 12 11" fill="none" stroke="#E7F0EA" strokeWidth="1.4" />
      <circle cx="20" cy="15" r="2.2" fill="#C6B184" />
    </svg>
  );
}
