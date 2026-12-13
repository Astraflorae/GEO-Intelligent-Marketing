import { useEffect, useState } from "react";
import { Link } from "react-router";
import { listReports } from "../api/diagnosis";
import { getLibrary } from "../api/knowledge";
import { listDegeoJobs, listDegeoTasks } from "../api/degeo";
import { getOverview, listQuestions, type MonitorMetrics } from "../api/monitoring";
import { hasComparableBatches } from "../monitor/display";

type Step = {
  key: string;
  title: string;
  to: string;
  status: "done" | "running" | "missing";
  detail: string;
};

function badge(status: Step["status"]) {
  if (status === "done") return "已完成";
  if (status === "running") return "进行中";
  return "待完成";
}

function chipClass(status: Step["status"]) {
  if (status === "done") return "bg-jade text-ink";
  if (status === "running") return "bg-ink text-white";
  return "border border-line text-muted";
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
      const comparable = hasComparableBatches(overview?.batches ?? []);
      const built: Step[] = [
        { key: "merchant", title: "完善商家资料", to: "/merchants", status: "done", detail: "当前商家已选定，可在顶栏切换。" },
        {
          key: "diagnosis",
          title: "官网技术诊断",
          to: "/diagnosis",
          status: diagRunning ? "running" : diagDone ? "done" : "missing",
          detail: diagDone
            ? `最近技术分 ${reports.find((item) => item.status === "completed")?.score ?? "—"}，不等于推荐率。`
            : "还没有完成的诊断。打开网站诊断，填入官网后开始。",
        },
        {
          key: "knowledge",
          title: "采集官网知识",
          to: "/knowledge",
          status: crawlRunning ? "running" : knowledgeCount > 0 ? "done" : "missing",
          detail: knowledgeCount > 0 ? `已有 ${knowledgeCount} 条摘录，可继续审核或重新采集。` : "还没有官网摘录。打开知识库开始采集。",
        },
        {
          key: "questions",
          title: "准备监测问题",
          to: "/monitors/new",
          status: questions.length > 0 ? "done" : "missing",
          detail: questions.length > 0 ? `已有 ${questions.length} 条监测问题，可增改后运行监测。` : "还没有监测问题。按消费者口吻添加问句。",
        },
        {
          key: "monitor",
          title: "运行品牌监测",
          to: "/monitors",
          status: batchRunning ? "running" : validN > 0 ? "done" : "missing",
          detail: validN > 0 ? `已有 ${validN} 条成功联网回答。失败或未开通的平台不计入推荐率。` : "还没有成功的联网监测，不会显示 0% 推荐。",
        },
        {
          key: "analyze",
          title: "生成优化分析",
          to: "/optimize",
          status: jobs.length > 0 ? "done" : "missing",
          detail: jobs.length > 0 ? `已有 ${jobs.length} 份分析。打开后可生成任务。` : "还没有优化分析。对照已有监测与知识库生成。",
        },
        {
          key: "tasks",
          title: "处理优化任务",
          to: "/tasks",
          status: tasks.length > 0 && pendingTasks === 0 ? "done" : tasks.length > 0 ? "running" : "missing",
          detail: tasks.length > 0 ? `${pendingTasks} 条待处理。勾选完成不代表曝光已提升。` : "还没有任务单。先完成优化分析。",
        },
        {
          key: "evaluate",
          title: "查看历史对比",
          to: "/evaluation",
          status: comparable ? "done" : "missing",
          detail: comparable
            ? "已有不同日期的成功批次，可在效果评估里对照历史口径。"
            : "需要至少两个不同日期、且有成功样本的监测批次才能对比。",
        },
      ];
      setSteps(built);
      setNext(built.find((item) => item.status === "missing" || item.status === "running") || null);
    });
    return () => {
      alive = false;
    };
  }, [merchantId]);

  if (!merchantId) {
    return <p className="text-sm text-muted">在顶栏选择一家商家后，这里会给出下一步操作。全部商家只用于对比累计监测。</p>;
  }

  return (
    <div>
      {next ? (
        <p className="text-sm text-ink">
          下一步：{next.title}。{next.detail}
          <Link to={next.to} className="ml-2 text-pine underline">
            去处理
          </Link>
        </p>
      ) : (
        <p className="text-sm text-ink">当前步骤已齐。可继续运行监测或查看历史对比。</p>
      )}
      <ol className="mt-3 flex flex-wrap gap-2">
        {steps.map((item, index) => (
          <li key={item.key}>
            <Link to={item.to} className={`inline-flex rounded-full px-3 py-1 text-xs ${chipClass(item.status)}`} title={item.detail}>
              {index + 1}. {item.title} · {badge(item.status)}
            </Link>
          </li>
        ))}
      </ol>
    </div>
  );
}
