import { motion, useMotionValue, useReducedMotion, useSpring, useTransform } from "motion/react";
import { useRef, type PointerEvent, type ReactNode } from "react";
import { useVisual } from "./VisualProvider";

type MagnetCardProps = {
  children: ReactNode;
  className?: string;
  delay?: number;
};

export function MagnetCard({ children, className = "", delay = 0 }: MagnetCardProps) {
  const reduceMotion = useReducedMotion();
  const { fx } = useVisual();
  const reduce = Boolean(reduceMotion) || !fx;
  const ref = useRef<HTMLElement>(null);
  const mx = useMotionValue(0);
  const my = useMotionValue(0);
  const sx = useSpring(mx, { stiffness: 140, damping: 18 });
  const sy = useSpring(my, { stiffness: 140, damping: 18 });
  const rotateX = useTransform(sy, [-24, 24], [6, -6]);
  const rotateY = useTransform(sx, [-24, 24], [-8, 8]);

  function onMove(event: PointerEvent) {
    if (reduce || !ref.current) return;
    const box = ref.current.getBoundingClientRect();
    mx.set(event.clientX - (box.left + box.width / 2));
    my.set(event.clientY - (box.top + box.height / 2));
  }

  return (
    <motion.article
      ref={ref}
      className={`jade-glass ${className}`}
      style={reduce ? undefined : { rotateX, rotateY, transformPerspective: 900 }}
      initial={reduce ? false : { opacity: 0, y: 28, filter: "blur(6px)" }}
      animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
      transition={{ duration: reduce ? 0 : 0.7, delay: reduce ? 0 : delay, ease: [0.16, 1, 0.3, 1] }}
      onPointerMove={onMove}
      onPointerLeave={() => {
        mx.set(0);
        my.set(0);
      }}
    >
      {children}
    </motion.article>
  );
}
