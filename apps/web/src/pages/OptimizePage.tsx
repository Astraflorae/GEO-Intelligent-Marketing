import gsap from "gsap";
import { motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { ease } from "../motion";
import { useStore } from "../store";

const steps = ["读取诊断证据", "对照监测引用", "起草可引用段落", "交给人工审核"];
const before = "我们提供专业齿科服务，欢迎到店咨询。价格面议。";
const after = "澄明口腔位于杭州市西湖区。儿童涂氟参考价 180 元/次，含检查。最终以面诊为准。";

export function OptimizePage() {
  const reduce = useReducedMotion();
  const { addRecord, records } = useStore();
  const timelineRef = useRef<gsap.core.Timeline | null>(null);
  const [step, setStep] = useState(-1);

  useEffect(() => {
    return () => {
      timelineRef.current?.kill();
    };
  }, []);
  const [running, setRunning] = useState(false);
  const [saved, setSaved] = useState(false);

  function run() {
    if (running) return;
    setRunning(true);
    setSaved(false);
    setStep(-1);
    if (reduce) {
      setStep(steps.length - 1);
      setRunning(false);
      return;
    }
    timelineRef.current?.kill();
    const timeline = gsap.timeline({ onComplete: () => setRunning(false) });
    timelineRef.current = timeline;
    steps.forEach((_, index) => {
      timeline.call(() => setStep(index), [], 0.35 + index * 0.55);
    });
  }

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">OPTIMIZE</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">智能优化</h1>
          <p className="mt-2 text-sm text-muted">未接入监测重写引擎。下方文案是界面示意，不是商家监测数据。</p>
        </div>
        <button type="button" disabled={running} onClick={run} className="rounded-full bg-ink px-4 py-2 text-sm text-white hover:bg-pine disabled:opacity-50">
          生成建议稿
        </button>
      </div>
      <div className="mt-8 grid gap-8 lg:grid-cols-[220px_1fr]">
        <ol className="space-y-4">
          {steps.map((label, index) => (
            <li key={label} className="flex gap-3 text-sm">
              <span className={`mt-1 h-2 w-2 shrink-0 rounded-full ${index <= step ? "bg-pine" : "bg-line"}`} />
              <span className={index === step ? "text-ink" : "text-muted"}>{label}</span>
            </li>
          ))}
        </ol>
        <div>
          <div className="grid gap-px overflow-hidden rounded-[28px] bg-line md:grid-cols-2">
            <div className="bg-card p-6">
              <p className="text-[11px] tracking-[0.16em] text-muted">当前</p>
              <p className="mt-4 text-sm leading-7">{before}</p>
            </div>
            <motion.div className="bg-jade p-6" animate={{ opacity: step >= 2 ? 1 : 0.35 }} transition={{ duration: 0.4, ease }}>
              <p className="text-[11px] tracking-[0.16em] text-pine">建议稿 · 模拟生成</p>
              <p className="mt-4 text-sm leading-7">{step >= 2 ? after : "等待起草完成。"}</p>
            </motion.div>
          </div>
          <div className="mt-5 flex items-center gap-3">
            <button
              type="button"
              disabled={step < steps.length - 1 || saved}
              onClick={() => {
                addRecord({ merchant: "澄明口腔", title: "儿童涂氟价格说明" });
                setSaved(true);
              }}
              className="rounded-full border border-ink px-4 py-2 text-sm text-ink disabled:opacity-40"
            >
              通过并保存
            </button>
            {saved ? <Seal /> : null}
          </div>
          <ul className="mt-8">
            {records.map((record) => (
              <li key={record.id} className="flex justify-between border-t border-line py-3 text-sm">
                <span>{record.merchant} · {record.title}</span>
                <span className="text-muted">{record.at}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}

function Seal() {
  const reduce = useReducedMotion();
  return (
    <motion.span initial={reduce ? false : { scale: 0.8, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} className="text-sm text-pine">
      已记入优化记录
    </motion.span>
  );
}
