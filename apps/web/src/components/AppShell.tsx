import { motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router";
import { clearOnboardingDismissed, readOnboardingDismissed } from "../onboarding";
import { useMerchant } from "../store";
import { navIcons } from "../visual/icons";
import { Landscape } from "../visual/Landscape";
import type { LandscapeTone } from "../visual/prefs";
import { useVisual } from "../visual/VisualProvider";
import { BrandMark } from "./BrandMark";
import { MerchantSelect } from "./MerchantSelect";
import { Onboarding } from "./Onboarding";

const groups = [
  {
    label: "经营总览",
    items: [{ to: "/", label: "经营总览", end: true }],
  },
  {
    label: "品牌监测",
    items: [
      { to: "/monitors", label: "监测总览", end: true },
      { to: "/monitors/new", label: "新建监测", end: false },
      { to: "/monitors/history", label: "历史监测", end: false },
      { to: "/monitors/tasks", label: "监测任务", end: false },
    ],
  },
  {
    label: "智能诊断",
    items: [
      { to: "/diagnosis", label: "网站诊断", end: false },
      { to: "/optimize", label: "智能分析", end: false },
    ],
  },
  {
    label: "官网优化",
    items: [{ to: "/tasks", label: "优化任务", end: false }],
  },
  {
    label: "效果评估",
    items: [{ to: "/evaluation", label: "效果评估", end: false }],
  },
  {
    label: "数据中心",
    items: [
      { to: "/merchants", label: "商家", end: false },
      { to: "/knowledge", label: "知识库", end: false },
      { to: "/retrieval", label: "检索", end: false },
      { to: "/qa", label: "问答", end: false },
    ],
  },
  {
    label: "科研中心",
    items: [
      { to: "/research", label: "研究模式", end: false },
      { to: "/analytics", label: "数据分析", end: false },
      { to: "/art", label: "画坊", end: false },
    ],
  },
];

type AppShellProps = {
  collapsed: boolean;
  onToggle: () => void;
  children: ReactNode;
  tone: LandscapeTone;
};

const mobileQuery = "(max-width: 899px)";

export function AppShell({ collapsed: desktopCollapsed, onToggle, children, tone }: AppShellProps) {
  const reduce = useReducedMotion();
  const location = useLocation();
  const { fx, setFx } = useVisual();
  const { merchant, merchantId } = useMerchant();
  const [guide, setGuide] = useState(() => !readOnboardingDismissed());
  const [mobile, setMobile] = useState(() => window.matchMedia(mobileQuery).matches);
  const [menuOpen, setMenuOpen] = useState(false);
  const drawer = useRef<HTMLDialogElement>(null);
  const main = useRef<HTMLElement>(null);
  const collapsed = !mobile && desktopCollapsed;

  useEffect(() => {
    const media = window.matchMedia(mobileQuery);
    const resize = () => {
      drawer.current?.close();
      setMenuOpen(false);
      setMobile(media.matches);
    };
    media.addEventListener("change", resize);
    return () => media.removeEventListener("change", resize);
  }, []);

  useEffect(() => {
    drawer.current?.close();
    main.current?.scrollTo(0, 0);
  }, [location.pathname]);

  const navigation = (
      <motion.aside
        className="nav-glass relative z-[2] flex h-screen shrink-0 flex-col overflow-visible text-[#e7f0ea]"
        animate={{ width: mobile ? "100%" : collapsed ? 84 : 248 }}
        transition={{ duration: reduce ? 0 : 0.38, ease: [0.22, 1, 0.36, 1] }}
      >
        <div className="flex items-center gap-3 px-4 pt-6 pb-5">
          <BrandMark />
          <motion.div
            className="overflow-hidden"
            animate={{ opacity: collapsed ? 0 : 1, width: collapsed ? 0 : 140 }}
            transition={{ duration: reduce ? 0 : 0.25 }}
          >
            <b className="font-display block text-[18px] tracking-wide">见引</b>
            <span className="block text-[11px] text-[#b7c9be]">GEO Intelligence</span>
          </motion.div>
          {mobile ? (
            <button type="button" className="menu-button ml-auto hover:bg-white/10"
                    aria-label="关闭主菜单" onClick={() => drawer.current?.close()}>
              <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M6 6l12 12M18 6L6 18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
              </svg>
            </button>
          ) : null}
        </div>
        <nav aria-label="主导航" className={`min-h-0 flex-1 px-3 ${collapsed ? "overflow-visible" : "overflow-y-auto"}`}>
          {groups.map((group) => (
            <div key={group.label} className="mb-4">
              {group.items.length > 1 || group.items[0]?.label !== group.label ? (
                <p className={`px-3 pb-1 text-[10px] tracking-[0.18em] text-[#9fb3a6] ${collapsed ? "sr-only" : ""}`}>{group.label}</p>
              ) : null}
              {group.items.map((item) => {
                const Icon = navIcons[item.to as keyof typeof navIcons];
                return (
                  <NavLink
                    key={item.to}
                    to={{ pathname: item.to, search: location.search }}
                    end={item.end}
                    onClick={() => drawer.current?.close()}
                    title={item.label}
                    aria-label={item.label}
                    className={({ isActive }) =>
                      `nav-item group relative mb-0.5 flex items-center gap-3 rounded-[14px] px-2 py-1 text-sm ${
                        isActive ? "bg-white/12 text-[#f3efe4]" : "text-[#d5e4db] hover:bg-white/8"
                      } ${collapsed ? "justify-center" : ""}`
                    }
                  >
                    {({ isActive }) => (
                      <>
                        {Icon ? <Icon width={32} height={32} active={isActive} /> : null}
                        {collapsed ? (
                          <span className="pointer-events-none absolute left-[calc(100%+8px)] z-20 hidden whitespace-nowrap rounded-md bg-[#1c2a22] px-2 py-1 text-xs text-[#f3efe4] shadow-lg group-hover:block">
                            {item.label}
                          </span>
                        ) : (
                          item.label
                        )}
                      </>
                    )}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="border-t border-white/10 p-3">
          {!mobile && <button
            type="button"
            onClick={onToggle}
            title={collapsed ? "展开导航" : "收起导航"}
            aria-label={collapsed ? "展开导航" : "收起导航"}
            className="group relative flex w-full items-center justify-center gap-2 rounded-full px-3 py-2 text-xs text-[#c5d6cb] hover:bg-white/8"
          >
            <span aria-hidden="true">{collapsed ? "»" : "«"}</span>
            {collapsed ? (
              <span className="pointer-events-none absolute left-[calc(100%+8px)] z-20 hidden whitespace-nowrap rounded-md bg-[#1c2a22] px-2 py-1 text-xs text-[#f3efe4] shadow-lg group-hover:block">
                展开导航
              </span>
            ) : (
              "收起导航"
            )}
          </button>}
          <button
            type="button"
            onClick={() => setFx(!fx)}
            title={fx ? "关闭高级动效" : "打开高级动效"}
            aria-label={fx ? "关闭高级动效" : "打开高级动效"}
            className={`group relative mt-2 flex w-full items-center justify-center gap-2 rounded-full px-3 py-2 text-xs ${fx ? "text-[#c6b184]" : "text-[#9fb3a6]"} hover:bg-white/8`}
          >
            <span aria-hidden="true">{fx ? "✦" : "○"}</span>
            {collapsed ? (
              <span className="pointer-events-none absolute left-[calc(100%+8px)] z-20 hidden whitespace-nowrap rounded-md bg-[#1c2a22] px-2 py-1 text-xs text-[#f3efe4] shadow-lg group-hover:block">
                {fx ? "关闭高级动效" : "打开高级动效"}
              </span>
            ) : fx ? (
              "关闭高级动效"
            ) : (
              "打开高级动效"
            )}
          </button>
          <p className={`mt-3 px-2 text-[11px] leading-4 text-[#9fb3a6] ${collapsed ? "sr-only" : ""}`}>林可 · 运营</p>
        </div>
      </motion.aside>
  );

  return (
    <div className={`relative flex h-dvh text-text ${mobile ? "compact-shell" : ""} ${fx ? "" : "fx-off"}`}>
      <Landscape tone={tone} />
      {mobile ? (
        <dialog
          id="mobile-menu"
          aria-label="主菜单"
          ref={drawer}
          className="navigation-drawer"
          onClose={() => setMenuOpen(false)}
          onClick={(event) => {
            if (event.target === event.currentTarget) event.currentTarget.close();
          }}
        >
          {navigation}
        </dialog>
      ) : navigation}
      <div className="relative z-[1] flex min-w-0 flex-1 flex-col">
        <header className="merchant-bar flex flex-wrap items-center gap-3 px-5 py-3 md:px-10">
          {mobile ? (
            <button
              type="button"
              aria-label="打开主菜单"
              aria-controls="mobile-menu"
              aria-expanded={menuOpen}
              aria-haspopup="dialog"
              className="menu-button bg-jade text-ink"
              onClick={() => {
                drawer.current?.showModal();
                drawer.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: "nearest" });
                setMenuOpen(true);
              }}
            >
              <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true">
                <path d="M4 6h16M4 12h16M4 18h16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
              </svg>
            </button>
          ) : null}
          <MerchantSelect />
          <div className="merchant-site min-w-0 flex-1">
            <p className="truncate text-xs text-muted">
              {merchant ? merchant.site || "未填写官网" : merchantId ? "正在读取官网" : "对比全部商家的累计监测。诊断与知识库请先选一家。"}
            </p>
          </div>
          <Link to="/help" className="rounded-full bg-jade px-3 py-1 text-xs text-ink">
            帮助
          </Link>
          <button
            type="button"
            onClick={() => {
              clearOnboardingDismissed();
              setGuide(true);
            }}
            className="rounded-full px-3 py-1 text-xs text-pine"
          >
            新手引导
          </button>
        </header>
        <main ref={main} className="min-h-0 min-w-0 flex-1 overflow-y-auto px-5 py-6 md:px-10">{children}</main>
      </div>
      {guide ? <Onboarding onClose={() => setGuide(false)} /> : null}
    </div>
  );
}
