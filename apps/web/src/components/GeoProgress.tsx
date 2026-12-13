import { useEffect, useState } from "react";
import { Link } from "react-router";
import { listReports } from "../api/diagnosis";
import { getLibrary } from "../api/knowledge";
import { listDegeoJobs, listDegeoTasks } from "../api/degeo";
import { getOverview, listQuestions, type MonitorMetrics } from "../api/monitoring";

type Step = {
  key: string;
  title: string;
  to: string;
  status: "done" | "running" | "missing" | "later";
  detail: string;
};

function badge(status: Step["status"]) {
  if (status === "done") return "已完成";
  if (status === "running") return "进行中";
  if (status === "later") return "后续版本";
  return "待完成";
}

export function GeoProgress({ merchantId }: { merchantId: string }) {
  const [steps, setSteps] = useState<Step[]>([]);
  const [next, setNext] = useState<Step | null>(null);

  useEffect(() => {
    if (!merchantId) {
      setSteps([]);
      setNext(null);
      return;
    }
    let alive = true;
    const expected = merchantId;
    Promise.allSettled([
      listReports(merchantId),
      getLibrary(merchantId),
      listQuestions({ merchantId }),
      getOverview(merchantId),
      listDegeoJobs(merchantId),
      listDegeoTasks(merchantId),
    ]).then((results) => {
      if (!alive || expected !== merchantId) return;
      const reports = results[0].status === "fulfilled" ? results[0].value : [];
      const library = results[1].status === "fulfilled" ? results[1].value : null;
      const questions = results[2].status === "fulfilled" ? results[2].value : [];
      const overview = results[3].status === "fulfilled" ? results[3].value : null;
      const jobs = results[4].status === "fulfilled" ? results[4].value : [];
      const tasks = results[5].status === "fulfilled" ? results[5].value : [];
      const metrics: MonitorMetrics | null = overview?.historical?.metrics ?? overview?.metrics ?? null;
      const diagDone = reports.some((item) => item.status === "completed");
      const diagRunning = reports.some((item) => item.status === "running");
      const knowledgeCount = Object.values(library?.counts ?? {}).reduce((sum, n) => sum + n, 0);
      const crawlRunning = library?.latest_job?.status === "running";
      const validN = metrics?.valid_n ?? 0;
      const batchRunning = overview?.batches?.some((item) => item.status === "running" || item.status === "queued") ?? false;
      const pendingTasks = tasks.filter((item) => item.status !== "done" && item.status !== "skipped").length;
      const built: Step[] = [
        { key: "merchant", title: "完善商家基础信息", to: "/merchants", status: "done", detail: "已选当前商家。" },
        {
          key: "diagnosis",
          title: "官网技术诊断",
          to: "/diagnosis",
          status: diagRunning ? "running" : diagDone ? "done" : "missing",
          detail: diagDone ? `最近技术分 ${reports.find((item) => item.status === "completed")?.score ?? "—"}，不等于推荐率。` : "还没有完成的诊断报告。",
        },
        {
          key: "knowledge",
          title: "采集并确认商家知识",
          to: "/knowledge",
          status: crawlRunning ? "running" : knowledgeCount > 0 ? "done" : "missing",
          detail: knowledgeCount > 0 ? `已采集条目 ${knowledgeCount}，这是已爬子集。` : "还没有官网摘录。",
        },
        {
          key: "questions",
          title: "建立消费者监测问题",
          to: "/monitors",
          status: questions.length > 0 ? "done" : "missing",
          detail:
            questions.length > 0
              ? `已有 ${questions.length} 条历史问题。题库增强因额度暂停，未交付新生成流程。`
              : "没有已存问题。监测题库增强未交付，请用现有监测任务查看配置。",
        },
        {
          key: "monitor",
          title: "运行 AI 品牌监测",
          to: "/monitors/history",
          status: batchRunning ? "running" : validN > 0 ? "done" : "missing",
          detail: validN > 0 ? `联网 succeeded valid_n=${validN}。未配置不是未被推荐。` : "没有 succeeded 联网样本，不展示 0% 推荐。",
        },
        {
          key: "analyze",
          title: "生成智能优化分析",
          to: "/optimize",
          status: jobs.length > 0 ? "done" : "missing",
          detail: jobs.length > 0 ? `已有 ${jobs.length} 次分析记录。` : "还没有 DE-GEO 分析。",
        },
        {
          key: "tasks",
          title: "处理优化任务",
          to: "/tasks",
          status: tasks.length > 0 && pendingTasks === 0 ? "done" : tasks.length > 0 ? "running" : "missing",
          detail: tasks.length > 0 ? `${pendingTasks} 条待处理。已处理 ≠ GEO 已提升。` : "还没有任务单。",
        },
        {
          key: "v9",
          title: "实施官网优化及效果验证",
          to: "/evaluation",
          status: "later",
          detail: "V9 页面复刻与优化前后对照未开始。当前效果评估只比较已存监测历史。",
        },
      ];
      setSteps(built);
      setNext(built.find((item) => item.status === "missing" || item.status === "running") || built.find((item) => item.status === "later") || null);
    });
    return () => {
      alive = false;
    };
  }, [merchantId]);

  if (!merchantId) {
    return <p className="text-sm text-muted">选择一家商家后，这里按真实数据状态显示 GEO 进度。全部商家总览不混合待办。</p>;
  }

  return (
    <div>
      {next ? (
        <p className="text-sm text-ink">
          下一步：{next.title}。
          <Link to={next.to} className="ml-2 text-pine underline">
            去处理
          </Link>
        </p>
      ) : null}
      <ol className="mt-4 space-y-3">
        {steps.map((item, index) => (
          <li key={item.key} className="flex flex-wrap items-baseline justify-between gap-2 border-t border-line pt-3 text-sm">
            <div>
              <p className="text-ink">
                {index + 1}. {item.title}
                <span className="ml-2 text-xs text-muted">{badge(item.status)}</span>
              </p>
              <p className="mt-1 text-xs leading-6 text-muted">{item.detail}</p>
            </div>
            <Link to={item.to} className="text-xs text-pine">
              打开
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}
