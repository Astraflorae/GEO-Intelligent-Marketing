export function EmptyState({ title, body }: { title: string; body: string }) {
  return (
    <article className="lift rounded-[28px] bg-jade p-8">
      <p className="text-sm text-pine">{title}</p>
      <p className="mt-2 text-sm leading-6 text-muted">{body}</p>
    </article>
  );
}

export function Skeleton({ className = "h-24" }: { className?: string }) {
  return <div className={`skeleton rounded-[24px] bg-jade ${className}`} />;
}

export function Toast({ text }: { text: string }) {
  if (!text) return null;
  return (
    <p className="toast-in mt-4 rounded-full bg-ink px-4 py-2 text-xs text-[#e7f0ea]" role="status">
      {text}
    </p>
  );
}

export function pct(value: number | null | undefined) {
  if (value == null) return "待检测";
  return `${(value * 100).toFixed(1)}%`;
}
