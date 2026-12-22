import { useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";

type CountUpProps = {
  value: number;
  digits?: number;
  suffix?: string;
};

export function CountUp({ value, digits = 0, suffix = "" }: CountUpProps) {
  const reduce = useReducedMotion();
  const [shown, setShown] = useState(reduce ? value : 0);
  const fromRef = useRef(reduce ? value : 0);

  useEffect(() => {
    if (reduce) {
      fromRef.current = value;
      return;
    }
    const from = fromRef.current;
    const start = performance.now();
    const duration = 820;
    let frame = 0;
    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - (1 - progress) ** 3;
      fromRef.current = from + (value - from) * eased;
      setShown(fromRef.current);
      if (progress < 1) {
        frame = requestAnimationFrame(tick);
      }
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [reduce, value]);

  const display = reduce ? value : shown;
  const text = digits > 0 ? display.toFixed(digits) : String(Math.round(display));
  return (
    <span>
      {text}
      {suffix}
    </span>
  );
}
