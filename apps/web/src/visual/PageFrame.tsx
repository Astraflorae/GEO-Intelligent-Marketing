import type { ReactNode } from "react";
import type { LandscapeTone } from "./prefs";

type PageFrameProps = {
  kicker: string;
  title: string;
  lede?: string;
  actions?: ReactNode;
  children: ReactNode;
  tone?: LandscapeTone;
};

export function PageFrame({ kicker, title, lede, actions, children }: PageFrameProps) {
  return (
    <div className="page-frame relative">
      <header className="mb-5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-display text-[11px] tracking-[0.28em] text-pine">{kicker}</p>
          <h1 className="font-display mt-2 text-3xl tracking-tight text-ink md:text-4xl">{title}</h1>
          {lede ? <p className="mt-3 max-w-2xl text-sm leading-7 text-muted">{lede}</p> : null}
        </div>
        {actions}
      </header>
      {children}
    </div>
  );
}
