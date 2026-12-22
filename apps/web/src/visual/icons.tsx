import type { SVGProps } from "react";

type IconProps = SVGProps<SVGSVGElement> & { active?: boolean };

function Seal({ children, active, ...props }: IconProps) {
  return (
    <svg viewBox="0 0 40 40" className={`jianyin-icon ${active ? "is-active" : ""}`} aria-hidden="true" {...props}>
      <defs>
        <linearGradient id="jadeFace" x1="8" y1="4" x2="34" y2="36" gradientUnits="userSpaceOnUse">
          <stop stopColor="#eef4ee" />
          <stop offset="0.5" stopColor="#8daf98" />
          <stop offset="1" stopColor="#304a3c" />
        </linearGradient>
        <filter id="jadeFrost" x="-20%" y="-20%" width="140%" height="140%">
          <feGaussianBlur stdDeviation="0.6" result="b" />
          <feBlend in="SourceGraphic" in2="b" />
        </filter>
      </defs>
      <rect x="3.5" y="3.5" width="33" height="33" rx="10" fill="url(#jadeFace)" opacity="0.92" filter="url(#jadeFrost)" />
      <rect x="3.5" y="3.5" width="33" height="33" rx="10" fill="none" stroke="#c6b184" strokeWidth="1.1" className="icon-stroke" />
      {children}
    </svg>
  );
}

export function IconOverview(props: IconProps) {
  return (
    <Seal {...props}>
      <path d="M8 26c4-8 8-12 12-12s8 4 12 12" fill="none" stroke="#f3efe4" strokeWidth="1.4" className="icon-draw" />
      <circle cx="20" cy="16" r="2.2" fill="#c6b184" />
    </Seal>
  );
}

export function IconMonitor(props: IconProps) {
  return (
    <Seal {...props}>
      <circle cx="20" cy="20" r="8" fill="none" stroke="#f3efe4" strokeWidth="1.4" className="icon-draw" />
      <path d="M20 12v8l5 3" fill="none" stroke="#c6b184" strokeWidth="1.4" strokeLinecap="round" />
    </Seal>
  );
}

export function IconKnowledge(props: IconProps) {
  return (
    <Seal {...props}>
      <circle cx="14" cy="18" r="3" fill="none" stroke="#f3efe4" strokeWidth="1.3" />
      <circle cx="26" cy="16" r="2.4" fill="none" stroke="#c6b184" strokeWidth="1.3" />
      <circle cx="22" cy="26" r="2.6" fill="none" stroke="#f3efe4" strokeWidth="1.3" />
      <path d="M16.6 19.6 24.2 17.2M16 20.4 20.4 24.4M25.2 18.2 23.4 24" stroke="#e7f0ea" strokeWidth="1.1" />
    </Seal>
  );
}

export function IconDiagnosis(props: IconProps) {
  return (
    <Seal {...props}>
      <rect x="12" y="11" width="16" height="18" rx="2" fill="none" stroke="#f3efe4" strokeWidth="1.3" className="icon-draw" />
      <path d="M16 17h8M16 21h6M16 25h4" stroke="#c6b184" strokeWidth="1.2" />
    </Seal>
  );
}

export function IconQa(props: IconProps) {
  return (
    <Seal {...props}>
      <path d="M12 14h16v10H18l-4 4v-4h-2z" fill="none" stroke="#f3efe4" strokeWidth="1.3" className="icon-draw" />
      <circle cx="18" cy="19" r="1" fill="#c6b184" />
      <circle cx="22" cy="19" r="1" fill="#c6b184" />
    </Seal>
  );
}

export function IconAnalytics(props: IconProps) {
  return (
    <Seal {...props}>
      <path d="M12 26h16" stroke="#f3efe4" strokeWidth="1.2" />
      <path d="M14 26V18M20 26V13M26 26V20" stroke="#c6b184" strokeWidth="2.2" strokeLinecap="round" className="icon-draw" />
    </Seal>
  );
}

export function IconMerchant(props: IconProps) {
  return (
    <Seal {...props}>
      <path d="M12 24V16l8-5 8 5v8" fill="none" stroke="#f3efe4" strokeWidth="1.3" className="icon-draw" />
      <path d="M18 24v-5h4v5" stroke="#c6b184" strokeWidth="1.3" />
    </Seal>
  );
}

export function IconArt(props: IconProps) {
  return (
    <Seal {...props}>
      <path d="M11 25c3-7 6-10 9-10s6 3 9 10" fill="none" stroke="#f3efe4" strokeWidth="1.3" />
      <path d="M14 18c4 1 8-2 12 1" fill="none" stroke="#c6b184" strokeWidth="1.2" className="icon-draw" />
    </Seal>
  );
}

export function IconRetrieval(props: IconProps) {
  return (
    <Seal {...props}>
      <circle cx="18" cy="18" r="6" fill="none" stroke="#f3efe4" strokeWidth="1.3" />
      <path d="M22.5 22.5 28 28" stroke="#c6b184" strokeWidth="1.6" strokeLinecap="round" className="icon-draw" />
    </Seal>
  );
}

export function IconOptimize(props: IconProps) {
  return (
    <Seal {...props}>
      <path d="M14 24 20 12 26 24" fill="none" stroke="#f3efe4" strokeWidth="1.3" className="icon-draw" />
      <path d="M16 20h8" stroke="#c6b184" strokeWidth="1.3" />
    </Seal>
  );
}


const navIcons = {
  "/": IconOverview,
  "/merchants": IconMerchant,
  "/monitors": IconMonitor,
  "/monitors/new": IconMonitor,
  "/monitors/history": IconMonitor,
  "/monitors/tasks": IconMonitor,
  "/diagnosis": IconDiagnosis,
  "/knowledge": IconKnowledge,
  "/retrieval": IconRetrieval,
  "/qa": IconQa,
  "/optimize": IconOptimize,
  "/tasks": IconOptimize,
  "/evaluation": IconAnalytics,
  "/analytics": IconAnalytics,
  "/research": IconArt,
  "/art": IconArt,
  "/help": IconQa,
};

export function NavIcon({ path, ...props }: IconProps & { path: string }) {
  const Icon = navIcons[path as keyof typeof navIcons];
  return Icon ? <Icon {...props} /> : null;
}
