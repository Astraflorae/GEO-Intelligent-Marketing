import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, type ReactNode } from "react";
import { ease } from "../motion";

type DrawerProps = {
  open: boolean;
  title: string;
  kicker?: string;
  onClose: () => void;
  children: ReactNode;
};

export function Drawer({ open, title, kicker, onClose, children }: DrawerProps) {
  const reduce = useReducedMotion();

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, open]);

  return (
    <AnimatePresence>
      {open ? (
        <div className="fixed inset-0 z-30">
          <motion.button
            type="button"
            aria-label="关闭详情"
            className="absolute inset-0 bg-ink/30"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-labelledby="drawer-title"
            className="absolute top-0 right-0 flex h-full w-full max-w-[440px] flex-col bg-[#f3efe4]/92 backdrop-blur-xl"
            initial={reduce ? false : { x: 48, opacity: 0, clipPath: "inset(0 0 0 40%)" }}
            animate={{ x: 0, opacity: 1, clipPath: "inset(0 0 0 0)" }}
            exit={reduce ? { opacity: 0 } : { x: 28, opacity: 0, clipPath: "inset(0 0 0 30%)" }}
            transition={{ duration: 0.38, ease }}
          >
            <header className="border-b border-line px-6 py-5">
              {kicker ? <p className="text-[11px] tracking-[0.18em] text-pine">{kicker}</p> : null}
              <div className="mt-2 flex items-start justify-between gap-4">
                <h2 id="drawer-title" className="text-xl font-semibold tracking-tight text-ink">
                  {title}
                </h2>
                <button type="button" onClick={onClose} className="text-sm text-muted hover:text-ink">
                  关闭
                </button>
              </div>
            </header>
            <div className="flex-1 overflow-auto px-6 py-5 text-sm leading-7 text-text">{children}</div>
          </motion.aside>
        </div>
      ) : null}
    </AnimatePresence>
  );
}
