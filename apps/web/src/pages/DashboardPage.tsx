import { motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { CountUp } from "../components/CountUp";
import { Drawer } from "../components/Drawer";
import { ScoreRing } from "../components/ScoreRing";
import { TrendChart } from "../components/TrendChart";
import { WaveField } from "../components/WaveField";
import { merchantCount } from "../api/merchants";
import { buildHome, ranges, scopes, type HomeModel, type RangeId, type ScopeId } from "../data/home";
import { ease, rise } from "../motion";

export function DashboardPage() {
  const reduce = useReducedMotion();
  const [directory, setDirectory] = useState<"loading" | "error" | number>("loading");
  const [scope, setScope] = useState<ScopeId>("all");
  const [range, setRange] = useState<RangeId>("30d");
  const [loading, setLoading] = useState(true);
  const [model, setModel] = useState<HomeModel>(() => buildHome("all", "30d"));
  const [openId, setOpenId] = useState<string | null>(null);
  const timer = useRef<number | null>(null);
  const seal = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let alive = true;
    merchantCount()
      .then((result) => {
        if (alive) setDirectory(result.total);
      })
      .catch(() => {
        if (alive) setDirectory("error");
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const initial = window.setTimeout(() => setLoading(false), reduce ? 0 : 460);
    return () => {
      window.clearTimeout(initial);
      if (timer.current) window.clearTimeout(timer.current);
    };
  }, [reduce]);

  useEffect(() => {
    const main = document.querySelector("main");
    const node = seal.current;
    if (!main || !node || reduce) return;
    const onScroll = () => {
      node.style.transform = `translateY(${main.scrollTop * 0.05}px)`;
    };
    main.addEventListener("scroll", onScroll, { passive: true });
    return () => main.removeEventListener("scroll", onScroll);
  }, [reduce]);

  function apply(nextScope: ScopeId, nextRange: RangeId) {
    setScope(nextScope);
    setRange(nextRange);
    setLoading(true);
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {
      setModel(buildHome(nextScope, nextRange));
      setLoading(false);
    }, reduce ? 0 : 280);
  }

  const suggestion = model.suggestions.find((item) => item.id === openId) ?? null;

  return (
    <div>
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">GEO INTELLIGENCE</p>
          <h1 className="mt-2 text-4xl font-semibold tracking-tight text-ink">经营总览</h1>
          <p className="mt-2 max-w-xl text-sm leading-6 text-muted">
            {(directory === "loading" ? "正在读取商家目录。" : directory === "error" ? "商家目录暂时无法读取。" : `在管 ${directory} 家商家。`) + "以下为示意数据，用来呈现可见性、提及、引用与诊断的关系。"}
          </p>
        </div>
        <div className="flex flex-wrap gap-6 text-sm">
          <Chooser label="商家" value={scope} options={scopes} onChange={(value) => apply(value, range)} />
          <Chooser label="周期" value={range} options={ranges} onChange={(value) => apply(scope, value)} />
        </div>
      </div>

      {loading ? (
        <div className="space-y-5" aria-busy="true">
          <div className="h-72 animate-pulse rounded-[28px] bg-jade" />
          <div className="h-80 animate-pulse rounded-[28px] bg-white" />
        </div>
      ) : (
        <motion.div key={`${scope}-${range}`} initial="hidden" animate="show" variants={{ show: { transition: { staggerChildren: reduce ? 0 : 0.09 } } }} className="space-y-5">
          <motion.section variants={rise} className="grid items-center gap-6 lg:grid-cols-[1.15fr_0.85fr]">
            <div className="pr-2">
              <p className="text-xs tracking-[0.18em] text-muted">VISIBILITY</p>
              <div className="mt-3 flex items-end gap-3">
                <p className="text-7xl leading-none font-semibold tracking-tight text-ink">
                  <CountUp value={model.visibility} digits={1} />
                </p>
                <span className="mb-2 text-2xl text-pine">%</span>
              </div>
              <p className={`mt-3 text-sm ${model.delta >= 0 ? "text-pine" : "text-[#9a5a4a]"}`}>
                较上期 {model.delta >= 0 ? "+" : ""}
                {model.delta.toFixed(1)}
              </p>
              <div className="mt-8 grid max-w-lg grid-cols-2 gap-8 border-t border-line pt-5">
                <Metric label="Brand Mention" value={model.mention} />
                <Metric label="Citation" value={model.citation} />
              </div>
            </div>
            <div ref={seal} className="relative h-[300px] overflow-hidden rounded-[28px] bg-jade">
              <WaveField />
              <div className="absolute inset-0 grid place-items-center">
                <Seal value={model.score} />
              </div>
              <p className="absolute bottom-4 left-5 text-[11px] tracking-[0.16em] text-pine">示意 · 诊断玉璧</p>
            </div>
          </motion.section>

          <div className="grid gap-5 lg:grid-cols-12">
            <motion.article variants={rise} className="lift rounded-[28px] bg-card p-5 lg:col-span-7">
              <h2 className="text-sm font-semibold text-ink">Brand Mention 趋势</h2>
              <p className="mt-1 text-xs text-muted">青绿为提及，金色为引用。示意序列。</p>
              <TrendChart dates={model.dates} mention={model.mentionSeries} citation={model.citationSeries} />
            </motion.article>
            <motion.article variants={rise} className="rounded-[28px] border border-line bg-card/40 p-5 lg:col-span-5">
              <h2 className="text-sm font-semibold text-ink">Competitor Intelligence</h2>
              <ul className="mt-6 space-y-5">
                {model.rivals.map((rival) => {
                  const peak = Math.max(...model.rivals.map((item) => item.value), 1);
                  const width = `${Math.round((rival.value / peak) * 100)}%`;
                  return (
                    <li key={rival.name}>
                      <div className="mb-2 flex justify-between text-sm">
                        <span>{rival.name}</span>
                        <span className="text-muted">{rival.value}%</span>
                      </div>
                      <div className="h-1.5 overflow-hidden rounded-full bg-jade">
                        <motion.div
                          className={`h-full rounded-full ${rival.self ? "bg-pine" : "bg-primary"}`}
                          initial={{ width: reduce ? width : 0 }}
                          animate={{ width }}
                          transition={{ duration: reduce ? 0 : 0.8, ease }}
                        />
                      </div>
                    </li>
                  );
                })}
              </ul>
            </motion.article>

            <motion.article variants={rise} className="border-t border-gold/80 pt-4 lg:col-span-4">
              <h2 className="text-sm font-semibold text-ink">Citation Performance</h2>
              <ul className="mt-4 space-y-3">
                {model.models.map((item, index) => (
                  <li key={item.name} className="flex items-baseline justify-between border-b border-line pb-3">
                    <span className="text-sm text-muted">0{index + 1} {item.name}</span>
                    <span className="text-lg font-semibold text-ink">{item.citation}%</span>
                  </li>
                ))}
              </ul>
            </motion.article>

            <motion.article variants={rise} className="rounded-[28px] bg-jade p-5 lg:col-span-4">
              <h2 className="text-sm font-semibold text-ink">GEO 诊断</h2>
              <div className="mt-3 flex items-center gap-2">
                <ScoreRing score={model.score} />
                <ul className="min-w-0 flex-1 space-y-2">
                  {model.findings.map((item) => (
                    <li key={item.name} className="text-xs">
                      <div className="mb-1 flex justify-between text-muted">
                        <span>{item.name}</span>
                        <span>{item.score}</span>
                      </div>
                      <div className="h-1 overflow-hidden rounded-full bg-white">
                        <motion.div className="h-full bg-pine" initial={{ width: 0 }} animate={{ width: `${item.score}%` }} transition={{ duration: reduce ? 0 : 0.7, ease }} />
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            </motion.article>

            <motion.article variants={rise} className="lift rounded-[28px] bg-card p-5 lg:col-span-4">
              <h2 className="text-sm font-semibold text-ink">最近监测</h2>
              <ol className="mt-4 space-y-4 border-l border-gold pl-4">
                {model.tasks.map((task) => (
                  <li key={task.id}>
                    <p className="text-sm text-ink">{task.name}</p>
                    <p className="text-xs text-muted">{task.merchant} · {task.state}</p>
                    <div className="mt-2 h-1 overflow-hidden rounded-full bg-jade">
                      <motion.div className="h-full bg-gold" initial={{ width: 0 }} animate={{ width: `${task.progress}%` }} transition={{ duration: reduce ? 0 : 0.75, ease }} />
                    </div>
                  </li>
                ))}
                {model.tasks.length === 0 ? <li className="text-sm text-muted">这个范围暂无示意任务。</li> : null}
              </ol>
            </motion.article>
          </div>

          <motion.section variants={rise}>
            <h2 className="text-sm font-semibold text-ink">待处理优化</h2>
            <ul className="mt-3">
              {model.suggestions.map((item, index) => (
                <li key={item.id} className="border-t border-line">
                  <button type="button" onClick={() => setOpenId(item.id)} className="flex w-full items-baseline gap-4 py-4 text-left transition-colors hover:bg-white/70">
                    <span className="w-8 text-sm text-gold">0{index + 1}</span>
                    <span className="flex-1">
                      <b className="block font-semibold text-ink">{item.title}</b>
                      <span className="text-xs text-muted">{item.merchant}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </motion.section>
        </motion.div>
      )}

      <Drawer open={suggestion !== null} title={suggestion?.title ?? ""} kicker="示意建议" onClose={() => setOpenId(null)}>
        <p>{suggestion?.detail}</p>
      </Drawer>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: number }) {
  return (
    <div>
      <p className="text-[11px] tracking-[0.14em] text-muted">{label}</p>
      <p className="mt-1 text-3xl font-semibold text-ink">
        <CountUp value={value} digits={1} suffix="%" />
      </p>
    </div>
  );
}

function Seal({ value }: { value: number }) {
  const reduce = useReducedMotion();
  const radius = 78;
  const circumference = 2 * Math.PI * radius;
  return (
    <div className="relative h-52 w-52">
      <svg viewBox="0 0 200 200" className="h-full w-full">
        <motion.circle
          cx="100"
          cy="100"
          r={radius}
          fill="none"
          stroke="#C6B184"
          strokeWidth="1.2"
          strokeDasharray={circumference}
          initial={{ strokeDashoffset: reduce ? 0 : circumference }}
          animate={{ strokeDashoffset: 0 }}
          transition={{ duration: reduce ? 0 : 1.3, ease }}
        />
        <circle cx="100" cy="100" r="58" fill="none" stroke="#557B66" strokeWidth="0.6" />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center">
        <div>
          <div className="text-4xl font-semibold text-ink">
            <CountUp value={value} />
          </div>
          <div className="text-[10px] tracking-[0.2em] text-pine">诊断</div>
        </div>
      </div>
    </div>
  );
}

function Chooser<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { id: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <div>
      <p className="mb-2 text-[10px] tracking-[0.16em] text-muted">{label}</p>
      <div className="flex gap-3">
        {options.map((option) => (
          <button
            key={option.id}
            type="button"
            onClick={() => onChange(option.id)}
            className={`border-b pb-1 text-sm transition-colors ${option.id === value ? "border-gold text-ink" : "border-transparent text-muted hover:text-ink"}`}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  );
}
