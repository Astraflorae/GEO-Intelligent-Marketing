import { motion } from "motion/react";
import { CountUp } from "../components/CountUp";
import { ScoreRing } from "../components/ScoreRing";
import { MagnetCard } from "./MagnetCard";
import {
  IconAnalytics,
  IconArt,
  IconDiagnosis,
  IconKnowledge,
  IconMerchant,
  IconMonitor,
  IconOptimize,
  IconOverview,
  IconQa,
  IconRetrieval,
} from "./icons";
import { DataFlow } from "./DataFlow";
import { Landscape } from "./Landscape";
import { useVisual } from "./VisualProvider";

const icons = [
  ["总览", IconOverview],
  ["监测", IconMonitor],
  ["知识", IconKnowledge],
  ["诊断", IconDiagnosis],
  ["问答", IconQa],
  ["分析", IconAnalytics],
  ["商家", IconMerchant],
  ["检索", IconRetrieval],
  ["优化", IconOptimize],
  ["画坊", IconArt],
] as const;

export function ArtPlayground() {
  const { fx, setFx, webgl } = useVisual();

  return (
    <div className="relative min-h-[calc(100vh-2rem)] overflow-hidden rounded-[32px]">
      <Landscape tone="immersive" />
      <div className="relative z-[1] px-4 py-8 md:px-10">
        <p className="font-display text-[11px] tracking-[0.32em] text-pine">见引 · 画坊</p>
        <h1 className="font-display mt-3 max-w-2xl text-5xl leading-[1.1] text-ink">青绿山水上的经营界面</h1>
        <p className="mt-4 max-w-xl text-sm leading-7 text-ink/80">
          程序绘制的宣纸、水墨与山脊，不是风景照片。玉石图标、磁吸卡片、墨晕换页会铺到产品页。WebGL 雾光在不支持时自动退回画布。
        </p>
        <div className="mt-6 flex flex-wrap gap-3">
          <button type="button" className="pressable rounded-full bg-ink px-4 py-2 text-xs text-[#e7f0ea]" onClick={() => setFx(!fx)}>
            {fx ? "关闭高级动效" : "打开高级动效"}
          </button>
          <span className="rounded-full border border-ink/20 px-3 py-2 text-xs text-muted">{webgl ? "WebGL 可用" : "WebGL 回退画布"}</span>
        </div>

        <section className="mt-10 grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {icons.map(([label, Icon], index) => (
            <MagnetCard key={label} delay={index * 0.06} className="p-5">
              <Icon width={40} height={40} />
              <p className="font-display mt-4 text-lg text-ink">{label}</p>
              <p className="mt-1 text-xs text-muted">玉石浮雕图标，描金描边。</p>
            </MagnetCard>
          ))}
        </section>

        <section className="mt-8 grid gap-4 lg:grid-cols-3">
          <MagnetCard delay={0.1} className="p-6 lg:col-span-2">
            <p className="text-xs tracking-[0.2em] text-pine">COUNT / RING</p>
            <div className="mt-4 flex items-end justify-between">
              <p className="font-display text-7xl text-ink">
                <CountUp value={81.9} digits={1} />
              </p>
              <ScoreRing score={82} />
            </div>
            <DataFlow progress={64} label="示意进度条，产品页接入真实 progress" />
          </MagnetCard>
          <MagnetCard delay={0.18} className="p-6">
            <p className="text-xs tracking-[0.2em] text-pine">MOTION</p>
            <motion.div
              className="mt-6 h-24 rounded-[24px] bg-ink/80"
              animate={fx ? { backgroundPosition: ["0% 50%", "100% 50%"] } : undefined}
              transition={{ duration: 8, repeat: Infinity, ease: "linear" }}
              style={{ backgroundImage: "linear-gradient(90deg,#304a3c,#557b66,#c6b184,#304a3c)", backgroundSize: "200%" }}
            />
            <p className="mt-3 text-xs leading-6 text-muted">数字流仅作画坊示意。监测页使用批次真实进度。</p>
          </MagnetCard>
        </section>
      </div>
    </div>
  );
}
