type DataFlowProps = {
  progress: number;
  label: string;
};

export function DataFlow({ progress, label }: DataFlowProps) {
  const value = Math.max(0, Math.min(100, progress));
  return (
    <div className="data-flow" aria-label={label}>
      <div className="data-flow-track">
        <div className="data-flow-fill" style={{ width: `${value}%` }} />
        <span className="data-flow-pulse" style={{ left: `${value}%` }} />
      </div>
      <p className="mt-2 text-[11px] tracking-[0.16em] text-pine">
        {label} · {value}%
      </p>
    </div>
  );
}
