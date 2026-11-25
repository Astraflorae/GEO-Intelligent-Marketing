import { useReducedMotion } from "motion/react";
import { useEffect, useRef } from "react";
import { init, type ECharts } from "echarts";

type TrendChartProps = {
  dates: string[];
  mention: number[];
  citation: number[];
};

export function TrendChart({ dates, mention, citation }: TrendChartProps) {
  const host = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ECharts | null>(null);
  const reduce = useReducedMotion();

  useEffect(() => {
    if (!host.current) return;
    const chart = chartRef.current ?? init(host.current);
    chartRef.current = chart;
    const duration = reduce ? 0 : 1200;
    chart.setOption({
      animationDuration: duration,
      animationEasing: "cubicOut",
      animationDurationUpdate: duration,
      textStyle: { fontFamily: "Manrope, Noto Sans SC, sans-serif" },
      grid: { left: 40, right: 12, top: 28, bottom: 28 },
      tooltip: { trigger: "axis" },
      legend: {
        right: 0,
        top: 0,
        itemWidth: 12,
        itemHeight: 2,
        textStyle: { color: "#7A877D", fontSize: 12 },
        data: ["Brand Mention", "Citation"],
      },
      xAxis: {
        type: "category",
        data: dates,
        boundaryGap: false,
        axisLine: { lineStyle: { color: "#E3EAE1" } },
        axisTick: { show: false },
        axisLabel: { color: "#7A877D", fontSize: 11 },
      },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { color: "#7A877D", fontSize: 11, formatter: "{value}%" },
        splitLine: { lineStyle: { color: "#EEF3EE" } },
      },
      series: [
        {
          name: "Brand Mention",
          type: "line",
          smooth: 0.35,
          showSymbol: false,
          data: mention,
          lineStyle: { width: 2.4, color: "#557B66" },
          itemStyle: { color: "#557B66" },
          areaStyle: { color: "rgba(141, 175, 152, 0.22)" },
        },
        {
          name: "Citation",
          type: "line",
          smooth: 0.3,
          showSymbol: false,
          data: citation,
          lineStyle: { width: 2, color: "#C6B184" },
          itemStyle: { color: "#C6B184" },
        },
      ],
    });
  }, [citation, dates, mention, reduce]);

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

  return <div ref={host} className="h-[280px] w-full" role="img" aria-label="品牌提及与引用趋势" />;
}
