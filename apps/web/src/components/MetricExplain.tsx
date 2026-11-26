import { useState } from "react";
import type { MonitorMetrics } from "../api/monitoring";

export function MetricExplain({ metrics }: { metrics?: MonitorMetrics | null }) {
  const [open, setOpen] = useState(false);
  const weights = metrics?.weights;
  return (
    <div className="mt-3">
      <button type="button" onClick={() => setOpen((value) => !value)} className="pressable text-xs text-pine">
        {open ? "收起指标说明" : "指标说明"}
      </button>
      {open ? (
        <div className="mt-3 space-y-2 text-xs leading-6 text-muted">
          <p>分母 valid_n 只计 status=succeeded。失败、取消、未完成不记成「未推荐」。</p>
          <p>提及：品牌出现。推荐：该句有明确推荐语。首位推荐：在明确被推荐的品牌中排第一，不是首次提及位置。负向单独计数。</p>
          <p>约束：首位推荐率 ≤ 推荐率 ≤ 提及率，同一 valid_n。</p>
          <p>可见性不计「目标零曝光却因竞品推荐=0 送分」。检索来源 ≠ 角标引用。联网与离线分开展示。</p>
          {weights ? (
            <p>
              权重：提及 {weights.mention} · 推荐 {weights.recommend} · 首位推荐 {weights.first_recommend ?? weights.first_place} · 官方引用{" "}
              {weights.official_cite} · 竞品空隙 {weights.competitor_gap}
            </p>
          ) : (
            <p>权重：提及 0.25 · 推荐 0.30 · 首位推荐 0.20 · 官方引用 0.15 · 竞品空隙 0.10（仅目标有提及时）。</p>
          )}
          {metrics?.scoring_version ? <p>算法版本 {metrics.scoring_version}</p> : null}
          {metrics?.scope?.label ? (
            <p>
              范围：{metrics.scope.label}
              {metrics.scope.merchant_id ? ` · 商家 ${metrics.scope.merchant_id.slice(0, 8)}` : " · 全部商家"}
              {metrics.scope.batch_id ? ` · 批次 ${metrics.scope.batch_id.slice(0, 8)}` : ""} · valid_n={metrics.valid_n}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
