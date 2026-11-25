import { motion, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";
import { NavLink, useLocation } from "react-router";
import { ease } from "../motion";
import { BrandMark } from "./BrandMark";

const groups = [
  {
    label: "经营",
    items: [
      { to: "/", label: "总览", end: true },
      { to: "/merchants", label: "商家", end: false },
      { to: "/monitors", label: "监测", end: false },
    ],
  },
  {
    label: "洞察",
    items: [
      { to: "/diagnosis", label: "诊断", end: false },
      { to: "/knowledge", label: "知识", end: false },
      { to: "/retrieval", label: "检索", end: false },
      { to: "/qa", label: "问答", end: false },
      { to: "/optimize", label: "优化", end: false },
    ],
  },
  {
    label: "研究",
    items: [{ to: "/analytics", label: "分析", end: false }],
  },
];

type AppShellProps = {
  collapsed: boolean;
  onToggle: () => void;
  children: ReactNode;
};

export function AppShell({ collapsed, onToggle, children }: AppShellProps) {
  const reduce = useReducedMotion();
  const location = useLocation();

  return (
    <div className="flex h-screen bg-canvas text-text">
      <motion.aside
        className="flex h-screen shrink-0 flex-col overflow-hidden bg-ink text-[#e7f0ea]"
        animate={{ width: collapsed ? 76 : 232 }}
        transition={{ duration: reduce ? 0 : 0.38, ease }}
      >
        <div className="flex items-center gap-3 px-4 pt-6 pb-5">
          <BrandMark />
          <motion.div
            className="overflow-hidden"
            animate={{ opacity: collapsed ? 0 : 1, width: collapsed ? 0 : 120 }}
            transition={{ duration: reduce ? 0 : 0.25 }}
          >
            <b className="block text-[15px] tracking-wide">见引</b>
            <span className="block text-[11px] text-[#b7c9be]">GEO Intelligence</span>
          </motion.div>
        </div>
        <nav className="flex-1 overflow-y-auto px-3">
          {groups.map((group) => (
            <div key={group.label} className="mb-4">
              <p className={`px-3 pb-1 text-[10px] tracking-[0.18em] text-[#9fb3a6] ${collapsed ? "sr-only" : ""}`}>{group.label}</p>
              {group.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  title={item.label}
                  className={({ isActive }) => {
                    const active = item.to === "/monitors" ? location.pathname.startsWith("/monitors") : isActive;
                    return `mb-1 flex items-center rounded-full px-3 py-2 text-sm transition-colors duration-200 ${
                      active ? "bg-jade text-ink" : "text-[#d5e4db] hover:bg-white/8"
                    } ${collapsed ? "justify-center" : ""}`;
                  }}
                >
                  {collapsed ? item.label.slice(0, 1) : item.label}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="border-t border-white/10 p-3">
          <button
            type="button"
            onClick={onToggle}
            className="w-full rounded-full px-3 py-2 text-xs text-[#c5d6cb] transition-colors hover:bg-white/8"
          >
            {collapsed ? "展" : "收起导航"}
          </button>
          <p className={`mt-3 px-2 text-[11px] leading-4 text-[#9fb3a6] ${collapsed ? "sr-only" : ""}`}>林可 · 运营</p>
        </div>
      </motion.aside>
      <main className="min-w-0 flex-1 overflow-y-auto px-6 py-7 md:px-10">{children}</main>
    </div>
  );
}
