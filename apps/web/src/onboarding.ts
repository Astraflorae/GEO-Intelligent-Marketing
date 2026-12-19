export const ONBOARDING_STORAGE_KEY = "jianyin-onboarding-dismissed";

export const ONBOARDING_STEPS = [
  { to: "/merchants", title: "完善商家资料", body: "先在顶栏选当前商家，核对名称与官网。全部商家只用于总览，不混合诊断。" },
  { to: "/diagnosis", title: "官网技术诊断", body: "这是网站技术分，不等于推荐率。报告必须属于当前商家。" },
  { to: "/knowledge", title: "采集官网知识", body: "采集有上限。未采到的路径不能写成整站不存在。" },
  { to: "/monitors", title: "配置品牌监测", body: "添加消费者会问的句子，确认平台后运行监测。失败或未开通不计入推荐率。" },
  { to: "/optimize", title: "智能优化分析", body: "对照已有监测和已采集内容找证据缺口，不会改官网。" },
  { to: "/tasks", title: "处理优化任务", body: "已处理只表示勾选完成，不是曝光已被证明提升。" },
  { to: "/evaluation", title: "查看可比较历史", body: "效果评估比较已有监测口径，不是改站前后对照。" },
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
