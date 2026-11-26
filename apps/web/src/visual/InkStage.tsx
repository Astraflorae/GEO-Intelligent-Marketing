import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";
import { useLocation } from "react-router";
import { inkEase } from "../motion";
import { useVisual } from "./VisualProvider";

export function InkStage({ children }: { children: ReactNode }) {
  const location = useLocation();
  const reduceMotion = useReducedMotion();
  const { fx } = useVisual();
  const reduce = Boolean(reduceMotion) || !fx;

  return (
    <AnimatePresence mode="wait">
      <motion.div
        key={location.pathname}
        className="ink-stage relative"
        initial={reduce ? { opacity: 0 } : { opacity: 0, clipPath: "circle(8% at 12% 18%)", filter: "contrast(1.15) saturate(0.85)" }}
        animate={{ opacity: 1, clipPath: "circle(140% at 40% 30%)", filter: "contrast(1) saturate(1)" }}
        exit={reduce ? { opacity: 0 } : { opacity: 0, clipPath: "circle(12% at 80% 70%)" }}
        transition={{ duration: reduce ? 0.2 : 0.72, ease: inkEase }}
      >
        {children}
      </motion.div>
    </AnimatePresence>
  );
}
