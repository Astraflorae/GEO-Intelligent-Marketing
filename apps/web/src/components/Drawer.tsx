import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useId, type ReactNode } from "react";
import { ease } from "../motion";

type DrawerProps = {
  open: boolean;
  title: string;
  kicker?: string;
  onClose: () => void;
  children: ReactNode;
};

// The browser's top layer escapes transformed page containers and keeps the
// underlying page inert until AnimatePresence finishes the exit animation.
function mountDrawer(dialog: HTMLDialogElement | null) {
  if (!dialog) return;
  dialog.showModal();
  dialog.querySelector<HTMLButtonElement>("header button")?.focus({ preventScroll: true });
  return () => dialog.close();
}

export function Drawer({ open, title, kicker, onClose, children }: DrawerProps) {
  const reduce = useReducedMotion();
  const titleId = useId();

  return (
    <AnimatePresence>
      {open ? (
        <dialog
          ref={mountDrawer}
          aria-labelledby={titleId}
          aria-modal="true"
          onCancel={(event) => {
            event.preventDefault();
            onClose();
          }}
          className="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-hidden overscroll-none bg-transparent p-0 text-inherit backdrop:bg-transparent"
        >
          <motion.button
            type="button"
            tabIndex={-1}
            aria-label="关闭详情"
            className="absolute inset-0 bg-ink/30"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          />
          <motion.aside
            className="absolute top-0 right-0 flex h-full w-full max-w-[440px] flex-col bg-[#f3efe4]/92 backdrop-blur-xl"
            initial={reduce ? false : { x: 48, opacity: 0, clipPath: "inset(0 0 0 40%)" }}
            animate={{ x: 0, opacity: 1, clipPath: "inset(0 0 0 0)" }}
            exit={reduce ? { opacity: 0 } : { x: 28, opacity: 0, clipPath: "inset(0 0 0 30%)" }}
            transition={{ duration: 0.38, ease }}
          >
            <header className="shrink-0 border-b border-line px-6 py-5">
              {kicker ? <p className="text-[11px] tracking-[0.18em] text-pine">{kicker}</p> : null}
              <div className="mt-2 flex items-start justify-between gap-4">
                <h2 id={titleId} className="text-xl font-semibold tracking-tight text-ink">
                  {title}
                </h2>
                <button type="button" onClick={onClose} className="text-sm text-muted hover:text-ink">
                  关闭
                </button>
              </div>
            </header>
            <div className="min-h-0 flex-1 overflow-auto overscroll-contain px-6 py-5 text-sm leading-7 text-text">{children}</div>
          </motion.aside>
        </dialog>
      ) : null}
    </AnimatePresence>
  );
}
