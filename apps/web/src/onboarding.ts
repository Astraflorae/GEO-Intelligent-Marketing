export const ONBOARDING_STORAGE_KEY = "jianyin-onboarding-dismissed";

export const ONBOARDING_STEPS = [
  { to: "/merchants", title: "完善商家资料", body: "先选当前商家，核对名称与官网。全部商家只用于总览，不混合诊断。" },
  { to: "/diagnosis", title: "官网技术诊断", body: "这是 V4 技术分，不等于推荐率。报告必须属于当前商家。" },
  { to: "/knowledge", title: "采集官网知识", body: "采集有上限。未爬到的路径不能写成整站不存在。" },
  { to: "/monitors", title: "配置品牌监测", body: "用已有监测任务查看历史。题库增强因额度暂停，本轮未交付。" },
  { to: "/optimize", title: "智能优化分析", body: "对已存监测和已采集子集做双层证据分析，不会改官网。" },
  { to: "/tasks", title: "处理优化任务", body: "已处理只表示勾选完成，不是曝光已被证明提升。" },
  { to: "/evaluation", title: "查看可比较历史", body: "效果评估比较已存监测口径，不是优化前后对照。" },
];

export function readOnboardingDismissed(): boolean {
  try {
    return window.localStorage.getItem(ONBOARDING_STORAGE_KEY) === "1";
  } catch {
    return true;
  }
}

export function storeOnboardingDismissed(): void {
  try {
    window.localStorage.setItem(ONBOARDING_STORAGE_KEY, "1");
  } catch {
    /* ignore */
  }
}

export function clearOnboardingDismissed(): void {
  try {
    window.localStorage.removeItem(ONBOARDING_STORAGE_KEY);
  } catch {
    /* ignore */
  }
}
