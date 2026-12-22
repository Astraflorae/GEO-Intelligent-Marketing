import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import type { Merchant } from "../api/merchants";
import { createTask, deleteTask, listPlatforms, listTasks, updateTask, type MonitoringPlatform, type MonitoringTask } from "../api/monitoring";
import { useMerchant } from "../store";
import { Drawer } from "../components/Drawer";
import { ease } from "../motion";

type Status = "loading" | "ready" | "error";

const STATUS_LABEL: Record<string, string> = { configured: "已配置" };

function formatTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}

export function MonitorTasks() {
  const { merchantId } = useMerchant();
  return <MerchantTasks key={merchantId} />;
}

function MerchantTasks() {
  const reduce = useReducedMotion();
  const { merchantId, merchants } = useMerchant();
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [result, setResult] = useState<{ scope: string; tasks: MonitoringTask[]; status: Status }>();
  const [platforms, setPlatforms] = useState<MonitoringPlatform[]>([]);
  const [selected, setSelected] = useState("");
  const [version, setVersion] = useState(0);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<MonitoringTask | null>(null);
  const [draftKey, setDraftKey] = useState(0);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const scope = JSON.stringify([merchantId, query, statusFilter, version]);
  const status = result?.scope === scope ? result.status : "loading";
  const tasks = result?.scope === scope ? result.tasks : [];

  useEffect(() => {
    let alive = true;
    listPlatforms()
      .then((platformRows) => {
        if (!alive) return;
        setPlatforms(platformRows);
      })
      .catch(() => {
        if (alive) setError("平台名单读取失败。");
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    let alive = true;
    const handle = window.setTimeout(() => {
      listTasks({ q: query.trim(), merchantId, status: statusFilter })
        .then((rows) => {
          if (!alive) return;
          const matches = rows.filter((row) => !merchantId || row.merchant_id === merchantId);
          setResult({ scope, tasks: matches, status: "ready" });
          setSelected((current) => (matches.some((item) => item.id === current) ? current : matches[0]?.id ?? ""));
          setConfirming("");
        })
        .catch(() => {
          if (!alive) return;
          setResult({ scope, tasks: [], status: "error" });
        });
    }, query.trim() ? 280 : 0);
    return () => {
      alive = false;
      window.clearTimeout(handle);
    };
  }, [merchantId, query, statusFilter, scope]);

  const current = tasks.find((item) => item.id === selected) ?? null;

  function openCreate() {
    setConfirming("");
    setEditing(null);
    setDraftKey((value) => value + 1);
    setError("");
    setNotice("");
    setOpen(true);
  }

  function openEdit(task: MonitoringTask) {
    setConfirming("");
    setDraftKey((value) => value + 1);
    setEditing(task);
    setError("");
    setNotice("");
    setOpen(true);
  }

  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">TASKS</p>
          <h2 className="mt-2 text-3xl font-semibold text-ink">监测任务</h2>
          <p className="mt-2 max-w-xl text-sm text-muted">这里只保存任务配置。保存成功不代表已经向 AI 平台发起监测。</p>
        </div>
        <button type="button" disabled={submitting} onClick={openCreate} className="rounded-full bg-ink px-4 py-2 text-sm text-white transition-colors hover:bg-pine">
          新建任务
        </button>
      </div>
      {notice ? (
        <p className="mt-4 text-sm text-pine" role="status">
          {notice}
        </p>
      ) : null}
      <div className="mt-8 grid gap-8 lg:grid-cols-[320px_1fr]">
        <div>
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索任务、商家或问题" className="w-full border-b border-line bg-transparent py-2 text-sm outline-none focus:border-pine" />
          <div className="mt-3 flex flex-wrap gap-2">
            {["", "configured"].map((item) => (
              <button key={item || "all"} type="button" onClick={() => setStatusFilter(item)} className={`rounded-full px-3 py-1 text-xs ${statusFilter === item ? "bg-jade text-ink" : "text-muted"}`}>
                {item ? STATUS_LABEL[item] : "全部状态"}
              </button>
            ))}
          </div>
          {status === "error" ? (
            <div className="py-6">
              <p className="text-sm text-[#9a5a4a]">监测任务读取失败。</p>
              <button type="button" onClick={() => setVersion((value) => value + 1)} className="mt-2 text-sm text-pine">
                重试
              </button>
            </div>
          ) : (
            <ul className="mt-4">
              {status === "loading" ? <li className="py-6 text-sm text-muted">正在读取监测任务</li> : null}
              <AnimatePresence key={scope} initial={false}>
                {status === "ready"
                  ? tasks.map((item) => (
                      <motion.li key={item.id} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                        <button
                          type="button"
                          onClick={() => {
                            setSelected(item.id);
                            setConfirming("");
                            setError("");
                          }}
                          className={`flex w-full items-baseline justify-between gap-3 border-t border-line py-3 text-left ${current?.id === item.id ? "text-ink" : "text-muted"}`}
                        >
                          <span>{item.task_name}</span>
                          <span className="shrink-0 text-xs">{item.merchant_name}</span>
                        </button>
                      </motion.li>
                    ))
                  : null}
              </AnimatePresence>
              {status === "ready" && tasks.length === 0 ? <li className="py-6 text-sm text-muted">没有匹配的监测任务。</li> : null}
            </ul>
          )}
        </div>
        <AnimatePresence key={current?.id ?? status} mode="wait">
          {current ? (
            <motion.article key={current.id} initial={reduce ? false : { opacity: 0, x: 16 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.35, ease }} className="min-h-[420px] rounded-[28px] bg-jade p-8">
              <p className="text-[11px] tracking-[0.18em] text-pine">{STATUS_LABEL[current.status] ?? current.status} · 配置</p>
              <h3 className="mt-3 text-3xl font-semibold text-ink">{current.task_name}</h3>
              <p className="mt-2 text-sm text-muted">
                {current.merchant_name} · {formatTime(current.created_at)}
              </p>
              {current.description ? <p className="mt-6 text-sm leading-7">{current.description}</p> : null}
              <div className="mt-8 grid gap-6 sm:grid-cols-2">
                <div>
                  <p className="text-xs text-muted">监测问题</p>
                  <ol className="mt-2 space-y-2 text-sm">
                    {current.prompts.map((item, index) => (
                      <li key={item}>
                        0{index + 1} {item}
                      </li>
                    ))}
                  </ol>
                </div>
                <div>
                  <p className="text-xs text-muted">目标平台</p>
                  <p className="mt-2 text-sm">{current.platforms.join("、")}</p>
                  <p className="mt-2 text-xs text-pine">保存配置不等于已经开始监测。请到「新建监测」向导开跑。</p>
                </div>
              </div>
              <div className="mt-10 flex flex-wrap items-center gap-4">
                <button type="button" disabled={submitting} onClick={() => openEdit(current)} className="rounded-full border border-ink px-4 py-2 text-sm text-ink">
                  修改
                </button>
                {confirming === current.id ? (
                  <button
                    type="button"
                    onClick={() => {
                      setSubmitting(true);
                      deleteTask(current.id)
                        .then(() => {
                          setNotice("已删除监测任务。关联的问题和平台配置已一并移除。");
                          setConfirming("");
                          setSelected((id) => id === current.id ? "" : id);
                          setVersion((value) => value + 1);
                        })
                        .catch((reason: unknown) => {
                          setError(`任务「${current.task_name}」删除失败。${reason instanceof Error ? reason.message : ""}`);
                        })
                        .finally(() => setSubmitting(false));
                    }}
                    disabled={submitting}
                    className="text-sm text-[#9a5a4a] disabled:opacity-50"
                  >
                    确认删除
                  </button>
                ) : (
                  <button type="button" disabled={submitting} onClick={() => setConfirming(current.id)} className="text-sm text-muted">
                    删除
                  </button>
                )}
              </div>
            </motion.article>
          ) : (
            <motion.article key={status} initial={reduce ? false : { opacity: 0 }} animate={{ opacity: 1 }} className="min-h-[420px] rounded-[28px] bg-jade p-8">
              <p className="text-sm text-pine">{status === "error" ? "监测任务读取失败。" : status === "loading" ? "正在读取监测任务" : "没有匹配的监测任务。"}</p>
            </motion.article>
          )}
        </AnimatePresence>
      </div>
      {error && !open ? <p role="alert" className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}
      <TaskDrawer
        key={draftKey}
        open={open}
        task={editing}
        merchants={merchants}
        currentMerchantId={merchantId}
        platforms={platforms}
        submitting={submitting}
        error={error}
        onClose={() => setOpen(false)}
        onSubmit={(draft) => {
          setSubmitting(true);
          setError("");
          const action = editing ? updateTask(editing.id, draft) : createTask(draft);
          action
            .then((saved) => {
              setOpen(false);
              setNotice(editing ? "已更新监测任务。尚未执行 AI 监测。" : "已保存监测任务。尚未执行 AI 监测。");
              setSelected((id) => id === selected ? saved.id : id);
              setVersion((value) => value + 1);
            })
            .catch((reason: unknown) => {
              setError(`任务「${draft.task_name}」保存失败。${reason instanceof Error ? reason.message : ""}`);
            })
            .finally(() => setSubmitting(false));
        }}
      />
    </section>
  );
}

function TaskDrawer({
  open,
  task,
  merchants,
  currentMerchantId,
  platforms,
  submitting,
  error,
  onClose,
  onSubmit,
}: {
  open: boolean;
  task: MonitoringTask | null;
  merchants: Merchant[];
  currentMerchantId: string;
  platforms: MonitoringPlatform[];
  submitting: boolean;
  error: string;
  onClose: () => void;
  onSubmit: (draft: { merchant_id: string; task_name: string; description: string; prompts: string[]; platforms: string[] }) => void;
}) {
  const [merchantChoice, setMerchant] = useState(task?.merchant_id ?? "");
  const merchant = merchantChoice || currentMerchantId || merchants[0]?.id || "";
  const validMerchant = merchants.some((item) => item.id === merchant);
  const [name, setName] = useState(task?.task_name ?? "");
  const [description, setDescription] = useState(task?.description ?? "");
  const [prompts, setPrompts] = useState<string[]>(task && task.prompts.length ? [...task.prompts] : [""]);
  const [chosen, setChosen] = useState<string[]>(task?.platforms ? [...task.platforms] : []);
  const [localError, setLocalError] = useState("");

  function togglePlatform(platform: string) {
    setChosen((current) => (current.includes(platform) ? current.filter((item) => item !== platform) : [...current, platform]));
  }

  return (
    <Drawer open={open} title={task ? "修改监测任务" : "新建监测任务"} kicker="配置" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          const nextPrompts = prompts.map((item) => item.trim()).filter(Boolean);
          if (!validMerchant || !name.trim() || nextPrompts.length === 0 || chosen.length === 0) {
            setLocalError("请选择商家，并填写任务名称、至少一个问题和一个平台。");
            return;
          }
          setLocalError("");
          onSubmit({ merchant_id: merchant, task_name: name.trim(), description: description.trim(), prompts: nextPrompts, platforms: chosen });
        }}
      >
        <label className="block text-xs text-muted">
          商家
          <select value={merchant} onChange={(event) => setMerchant(event.target.value)} className="mt-1 w-full border-b border-line bg-transparent py-2 text-sm text-ink outline-none">
            {!validMerchant ? <option value={merchant} disabled>{merchants.length ? "请重新选择商家" : "暂无商家"}</option> : null}
            {merchants.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-xs text-muted">
          任务名称
          <input value={name} onChange={(event) => setName(event.target.value)} className="mt-1 w-full border-b border-line bg-transparent py-2 text-sm text-ink outline-none" />
        </label>
        <label className="block text-xs text-muted">
          说明
          <input value={description} onChange={(event) => setDescription(event.target.value)} placeholder="可选" className="mt-1 w-full border-b border-line bg-transparent py-2 text-sm text-ink outline-none" />
        </label>
        <div>
          <p className="text-xs text-muted">监测问题</p>
          {prompts.map((item, index) => (
            <div key={index} className="mt-2 flex items-center gap-3">
              <input
                value={item}
                onChange={(event) => setPrompts((current) => current.map((prompt, promptIndex) => (promptIndex === index ? event.target.value : prompt)))}
                className="w-full border-b border-line bg-transparent py-2 text-sm text-ink outline-none"
              />
              {prompts.length > 1 ? (
                <button type="button" onClick={() => setPrompts((current) => current.filter((_, promptIndex) => promptIndex !== index))} className="text-xs text-muted">
                  移除
                </button>
              ) : null}
            </div>
          ))}
          <button type="button" onClick={() => setPrompts((current) => [...current, ""])} className="mt-2 text-xs text-pine">
            添加问题
          </button>
        </div>
        <div>
          <p className="text-xs text-muted">目标平台</p>
          <div className="mt-2 flex flex-wrap gap-2">
            {platforms.map((item) => (
              <button key={item.id} type="button" onClick={() => togglePlatform(item.id)} className={`rounded-full px-3 py-1 text-xs ${chosen.includes(item.id) ? "bg-jade text-ink" : "text-muted"}`}>
                {item.name}
              </button>
            ))}
          </div>
        </div>
        {localError || error ? <p className="text-sm text-[#9a5a4a]">{localError || error}</p> : null}
        <button type="submit" disabled={submitting} className="rounded-full bg-ink px-4 py-2 text-sm text-white disabled:opacity-50">
          {submitting ? "保存中" : "保存配置"}
        </button>
      </form>
    </Drawer>
  );
}
