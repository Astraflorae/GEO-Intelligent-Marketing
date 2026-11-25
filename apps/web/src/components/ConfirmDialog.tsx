import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useState, type ReactNode } from "react";
import { ease } from "../motion";

export type ConfirmDialogProps = {
  open: boolean;
  title: string;
  body: ReactNode;
  deleted?: string[];
  kept?: string[];
  phrase?: string;
  danger?: boolean;
  secondConfirm?: boolean;
  confirmLabel?: string;
  busy?: boolean;
  error?: string;
  onCancel: () => void;
  onConfirm: () => void;
};

export function ConfirmDialog({
  open,
  title,
  body,
  deleted,
  kept,
  phrase,
  danger,
  secondConfirm,
  confirmLabel = "确认",
  busy,
  error,
  onCancel,
  onConfirm,
}: ConfirmDialogProps) {
  const reduce = useReducedMotion();
  const [typed, setTyped] = useState("");
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (!open) {
      setTyped("");
      setStep(0);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onCancel, open]);

  const phraseOk = !phrase || typed === phrase;
  const needsSecond = Boolean(secondConfirm) && step === 0;

  return (
    <AnimatePresence>
      {open ? (
        <div className="fixed inset-0 z-40 flex items-center justify-center p-4">
          <motion.button
            type="button"
            aria-label="关闭确认"
            className="absolute inset-0 bg-ink/35"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={() => !busy && onCancel()}
          />
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-labelledby="confirm-title"
            className="relative w-full max-w-[440px] rounded-[28px] bg-card p-6 shadow-[0_24px_80px_rgba(20,40,36,0.18)]"
            initial={reduce ? false : { opacity: 0, y: 18, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={reduce ? { opacity: 0 } : { opacity: 0, y: 10 }}
            transition={{ duration: 0.38, ease }}
          >
            <p className="text-[11px] tracking-[0.18em] text-pine">{danger ? "DANGER" : "CONFIRM"}</p>
            <h2 id="confirm-title" className="mt-2 text-xl font-semibold text-ink">
              {title}
            </h2>
            <div className="mt-3 text-sm leading-6 text-muted">{body}</div>
            {needsSecond ? <p className="mt-3 text-sm text-ink">这是危险操作。请再确认一次后才会真正删除。</p> : null}
            {deleted && deleted.length > 0 ? (
              <div className="mt-4 rounded-2xl bg-jade/70 px-4 py-3">
                <p className="text-xs text-pine">将会删除</p>
                <ul className="mt-1 text-sm leading-6 text-ink">
                  {deleted.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            {kept && kept.length > 0 ? (
              <div className="mt-3 rounded-2xl bg-white px-4 py-3">
                <p className="text-xs text-muted">将会保留</p>
                <ul className="mt-1 text-sm leading-6 text-ink">
                  {kept.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            ) : null}
            {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : null}
            {phrase && !needsSecond ? (
              <label className="mt-4 block text-xs text-muted">
                请输入「{phrase}」
                <input
                  value={typed}
                  onChange={(event) => setTyped(event.target.value)}
                  className="mt-1 w-full rounded-xl border border-line bg-white px-3 py-2 text-sm text-ink outline-none focus:border-pine"
                  autoComplete="off"
                />
              </label>
            ) : null}
            <div className="mt-6 flex flex-wrap justify-end gap-2">
              <button type="button" disabled={busy} onClick={onCancel} className="rounded-full px-4 py-2 text-sm text-muted disabled:opacity-50">
                取消
              </button>
              {needsSecond ? (
                <button type="button" disabled={busy} onClick={() => setStep(1)} className={`rounded-full px-4 py-2 text-sm text-white ${danger ? "bg-[#9a5a4a]" : "bg-ink"}`}>
                  我了解风险，继续
                </button>
              ) : (
                <button type="button" disabled={busy || !phraseOk} onClick={onConfirm} className={`rounded-full px-4 py-2 text-sm text-white disabled:opacity-50 ${danger ? "bg-[#9a5a4a]" : "bg-ink"}`}>
                  {busy ? "处理中" : confirmLabel}
                </button>
              )}
            </div>
          </motion.div>
        </div>
      ) : null}
    </AnimatePresence>
  );
}
