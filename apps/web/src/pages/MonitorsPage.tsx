import gsap from "gsap";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { ease } from "../motion";
import { MonitorTasks } from "./MonitorTasks";

const platforms = ["示意模型 A", "示意模型 B", "示意模型 C"];
const mentions = [
  { brand: "澄明口腔", note: "被提及，位次第 2" },
  { brand: "青梧口腔", note: "竞品被提及，位次第 1" },
  { brand: "官网", note: "未被引用" },
];
const citations = [
  "qingwu.example/children",
  "health-guide.example/fluoride",
  "chengming.example 未出现",
];

export function MonitorsPage() {
  const reduce = useReducedMotion();
  const beam = useRef<HTMLDivElement>(null);
  const timelineRef = useRef<gsap.core.Timeline | null>(null);

  useEffect(() => {
    return () => {
      timelineRef.current?.kill();
    };
  }, []);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState(0);
  const [active, setActive] = useState(-1);
  const [shownMentions, setShownMentions] = useState(0);
  const [shownCitations, setShownCitations] = useState(0);

  function start() {
    if (running) return;
    setRunning(true);
    setProgress(0);
    setActive(-1);
    setShownMentions(0);
    setShownCitations(0);
    if (reduce) {
      setProgress(100);
      setActive(platforms.length - 1);
      setShownMentions(mentions.length);
      setShownCitations(citations.length);
      setRunning(false);
      return;
    }
    timelineRef.current?.kill();
    const proxy = { value: 0 };
    const timeline = gsap.timeline({ onComplete: () => setRunning(false) });
    timelineRef.current = timeline;
    timeline.to(proxy, {
      value: 100,
      duration: 3.2,
      ease: "power1.inOut",
      onUpdate: () => setProgress(Math.round(proxy.value)),
    });
    platforms.forEach((_, index) => {
      timeline.call(() => setActive(index), [], 0.35 + index * 0.7);
    });
    mentions.forEach((_, index) => {
      timeline.call(() => setShownMentions(index + 1), [], 1.5 + index * 0.35);
    });
    citations.forEach((_, index) => {
      timeline.call(() => setShownCitations(index + 1), [], 2.3 + index * 0.22);
    });
    if (beam.current) {
      timeline.fromTo(beam.current, { left: "0%" }, { left: "100%", duration: 3.2, ease: "power1.inOut" }, 0);
    }
  }

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">MONITOR</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">监测扫描</h1>
          <p className="mt-2 max-w-xl text-sm text-muted">这是一次模拟扫描。结果会标明示意，不代表真实模型回答。</p>
        </div>
        <button type="button" disabled={running} onClick={start} className="rounded-full bg-ink px-5 py-2.5 text-sm text-white transition-colors hover:bg-pine disabled:opacity-50">
          {running ? "扫描中" : "开始扫描"}
        </button>
      </div>

      <section className="relative mt-8 overflow-hidden rounded-[28px] bg-ink px-6 py-8 text-[#e7f0ea]">
        <div ref={beam} className="pointer-events-none absolute top-0 bottom-0 w-px bg-gold" />
        <div className="flex items-end justify-between">
          <p className="text-sm">儿童齿科对比 · 澄明口腔</p>
          <p className="text-3xl font-semibold text-gold">{progress}%</p>
        </div>
        <div className="mt-6 grid gap-3 md:grid-cols-3">
          {platforms.map((name, index) => {
            const state = active < index ? "等待" : active === index && running ? "扫描中" : active >= index ? "已返回" : "等待";
            return (
              <div key={name} className={`rounded-2xl border px-4 py-4 transition-colors ${active >= index ? "border-gold/70 bg-white/5" : "border-white/10"}`}>
                <p className="text-sm">{name}</p>
                <p className="mt-2 text-xs text-[#b7c9be]">{state}</p>
              </div>
            );
          })}
        </div>
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section>
          <h2 className="text-sm font-semibold text-ink">品牌提及</h2>
          <ul className="mt-3">
            <AnimatePresence>
              {mentions.slice(0, shownMentions).map((item) => (
                <motion.li key={item.brand} initial={reduce ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35, ease }} className="flex justify-between border-t border-line py-3 text-sm">
                  <span>{item.brand}</span>
                  <span className="text-muted">{item.note}</span>
                </motion.li>
              ))}
            </AnimatePresence>
            {shownMentions === 0 ? <li className="py-6 text-sm text-muted">扫描开始后，提及会逐条出现。</li> : null}
          </ul>
        </section>
        <section className="rounded-[28px] bg-jade p-5">
          <h2 className="text-sm font-semibold text-ink">引用来源</h2>
          <ol className="mt-4 space-y-3">
            {citations.slice(0, shownCitations).map((item, index) => (
              <motion.li key={item} initial={reduce ? false : { opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }} className="text-sm">
                <span className="mr-3 text-gold">0{index + 1}</span>
                {item}
              </motion.li>
            ))}
          </ol>
        </section>
      </div>
      <div className="mt-12 border-t border-line pt-10">
        <MonitorTasks />
      </div>
    </div>
  );
}
