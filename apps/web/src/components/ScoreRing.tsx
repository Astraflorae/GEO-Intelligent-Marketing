import { motion, useReducedMotion } from "motion/react";
import { ease } from "../motion";
import { CountUp } from "./CountUp";

export function ScoreRing({ score }: { score: number }) {
  const reduce = useReducedMotion();
  const radius = 52;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference * (1 - score / 100);

  return (
    <div className="relative h-36 w-36 shrink-0">
      <svg viewBox="0 0 140 140" className="h-full w-full" aria-hidden="true">
        <circle cx="70" cy="70" r={radius} fill="none" stroke="#ffffff" strokeWidth="8" />
        <motion.circle
          cx="70"
          cy="70"
          r={radius}
          fill="none"
          stroke="#C6B184"
          strokeWidth="8"
          strokeLinecap="round"
          strokeDasharray={circumference}
          initial={{ strokeDashoffset: reduce ? offset : circumference }}
          animate={{ strokeDashoffset: offset }}
          transition={{ duration: reduce ? 0 : 1.05, ease, delay: 0.15 }}
          transform="rotate(-90 70 70)"
        />
      </svg>
      <div className="absolute inset-0 grid place-items-center">
        <div className="text-center">
          <div className="text-3xl font-semibold tracking-tight text-ink">
            <CountUp value={score} />
          </div>
          <div className="text-[10px] tracking-[0.16em] text-pine">SCORE</div>
        </div>
      </div>
    </div>
  );
}
