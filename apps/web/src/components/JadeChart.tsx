import { useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";
import { init, type ECharts, type EChartsOption } from "echarts";

type JadeChartProps = {
  option: EChartsOption;
  height?: number;
  label: string;
};

export function JadeChart({ option, height = 260, label }: JadeChartProps) {
  const host = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ECharts | null>(null);
  const reduce = useReducedMotion();

  useEffect(() => {
    if (!host.current) return;
    const chart = chartRef.current ?? init(host.current);
    chartRef.current = chart;
    const duration = reduce ? 0 : 900;
    chart.setOption(
      {
        animationDuration: duration,
        animationEasing: "cubicOut",
        textStyle: { fontFamily: "Manrope, Noto Sans SC, sans-serif" },
        ...option,
      },
      true,
    );
  }, [option, reduce]);

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    const observer = new ResizeObserver(() => {
      requestAnimationFrame(() => chartRef.current?.resize());
    });
    observer.observe(element);
    return () => {
      observer.disconnect();
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, []);

  return <div ref={host} className="w-full" style={{ height }} role="img" aria-label={label} />;
}
