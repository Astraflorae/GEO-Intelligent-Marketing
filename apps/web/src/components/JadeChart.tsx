import { useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";
import type { EChartsOption } from "echarts";
import { init, use as registerCharts, type ECharts } from "echarts/core";
import { BarChart, FunnelChart, LineChart, PieChart } from "echarts/charts";
import { GridComponent, LegendComponent, TooltipComponent } from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";

registerCharts([CanvasRenderer, BarChart, FunnelChart, LineChart, PieChart, GridComponent, LegendComponent, TooltipComponent]);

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
        backgroundColor: "#fffdf8",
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

  return (
    <div className="w-full overflow-hidden rounded-xl" style={{ height, backgroundColor: "#fffdf8" }}>
      <div ref={host} className="h-full w-full" style={{ backgroundColor: "#fffdf8" }} role="img" aria-label={label} />
    </div>
  );
}
