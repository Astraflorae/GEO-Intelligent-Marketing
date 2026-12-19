import { useState } from "react";
import { Link } from "react-router";
import { ONBOARDING_STEPS, storeOnboardingDismissed } from "../onboarding";

export function Onboarding({ onClose }: { onClose: () => void }) {
  const [index, setIndex] = useState(0);
  const step = ONBOARDING_STEPS[index];
  const last = index === ONBOARDING_STEPS.length - 1;

  function dismiss() {
    storeOnboardingDismissed();
    onClose();
  }

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#1f3329]/45 p-4" role="dialog" aria-labelledby="onboarding-title">
      <div className="jade-glass-report max-w-lg p-6">
        <p className="text-[11px] tracking-[0.16em] text-muted">
          新手引导 {index + 1}/{ONBOARDING_STEPS.length}
        </p>
        <h2 id="onboarding-title" className="mt-2 font-display text-2xl text-ink">
          {step.title}
        </h2>
        <p className="mt-3 text-sm leading-7 text-muted">{step.body}</p>
        <div className="mt-5 flex flex-wrap gap-2">
          <Link to={step.to} onClick={dismiss} className="rounded-full bg-ink px-4 py-2 text-sm text-white hover:bg-pine">
            打开对应页面
          </Link>
          {last ? null : (
            <button type="button" onClick={() => setIndex((value) => value + 1)} className="rounded-full bg-jade px-4 py-2 text-sm text-ink">
              下一步
            </button>
          )}
          <button type="button" onClick={dismiss} className="rounded-full px-4 py-2 text-sm text-muted">
            跳过
          </button>
        </div>
      </div>
    </div>
  );
}
