import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import {
  batchDeleteMerchants,
  clearAllMerchants,
  createMerchant,
  getMerchantRelations,
  listMerchants,
  merchantImpact,
  splitCompetitors,
  updateMerchant,
  type Merchant,
  type MerchantImpact,
  type MerchantRelations,
} from "../api/merchants";
import { clearLibrary } from "../api/knowledge";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Drawer } from "../components/Drawer";
import { ease } from "../motion";
import { useMerchant } from "../store";

type Status = "loading" | "ready" | "error";
type DialogKind = "clear-knowledge" | "delete-one" | "delete-batch" | "clear-all" | null;

export function MerchantsPage() {
  const reduce = useReducedMotion();
  const { merchantId: globalMerchantId, setMerchantId } = useMerchant();
  const [query, setQuery] = useState("");
  const [industry, setIndustry] = useState("");
  const [directory, setDirectory] = useState<{ key: string; rows: Merchant[]; status: Status }>();
  const [selected, setSelected] = useState<{ id: string; owner: string }>();
  const [checked, setChecked] = useState<string[]>([]);
  const [version, setVersion] = useState(0);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Merchant | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [details, setDetails] = useState<{ scope: string; data: MerchantRelations }>();
  const [confirmation, setConfirmation] = useState<{
    kind: DialogKind; target: Merchant | null; ids: string[]; impact?: MerchantImpact;
  } | null>(null);
  const request = useRef(0);
  const dialog = confirmation?.kind;
  const target = confirmation?.target;
  const impact = confirmation?.impact;
  const [busy, setBusy] = useState(false);
  const [dialogError, setDialogError] = useState("");
  const key = JSON.stringify([query.trim(), industry, version]);
  const merchants = directory?.key === key ? directory.rows : [];
  const status = directory?.key === key ? directory.status : "loading";
  const preferred = selected?.owner === globalMerchantId ? selected.id : globalMerchantId;
  const current = merchants.find((item) => item.id === preferred) ?? merchants[0] ?? null;
  const id = current?.id;
  const scope = JSON.stringify([key, id, globalMerchantId]);
  const relations = details?.scope === scope ? details.data : null;

  useEffect(() => {
    let alive = true;
    listMerchants({ q: query.trim(), industry })
      .then((rows) => {
        if (!alive) return;
        setDirectory({ key, rows, status: "ready" });
        setChecked((ids) => ids.filter((value) => rows.some((item) => item.id === value)));
      })
      .catch(() => {
        if (alive) setDirectory({ key, rows: [], status: "error" });
      });
    return () => { alive = false; };
  }, [industry, query, key]);

  useEffect(() => {
    if (!id) return;
    let alive = true;
    getMerchantRelations(id)
      .then((data) => {
        if (alive && data.merchant_id === id) setDetails({ scope, data });
      })
      .catch(() => { if (alive) setDetails(undefined); });
    return () => { alive = false; };
  }, [id, scope]);

  useEffect(() => () => { request.current++; }, [scope, checked, open]);

  function toggle(id: string) {
    setChecked((currentIds) => (currentIds.includes(id) ? currentIds.filter((item) => item !== id) : [...currentIds, id]));
  }

  function openDelete(kind: DialogKind, ids: string[]) {
    setNotice("");
    setDialogError("");
    if (kind !== "clear-all" && !ids.length) return;
    const token = ++request.current;
    const snapshot = [...ids];
    merchantImpact(snapshot)
      .then((row) => {
        if (request.current !== token) return;
        if (kind !== "clear-all" && row.merchant_count !== snapshot.length) {
          throw new Error("商家列表已变化，请重新选择。");
        }
        setConfirmation({ kind, target: current, ids: snapshot, impact: row });
      })
      .catch((reason: unknown) => {
        if (request.current === token) setNotice(reason instanceof Error ? reason.message : "无法读取删除影响。");
      });
  }

  function finish(message: string, options?: { clearSelection?: boolean; clearChecked?: boolean }) {
    setConfirmation(null);
    setDialogError("");
    setNotice(message);
    if (options?.clearChecked !== false) setChecked([]);
    if (options?.clearSelection) setSelected(undefined);
    setVersion((value) => value + 1);
  }

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">MERCHANTS</p>
          <h1 className="font-display merchant-seal mt-2 text-4xl text-ink">商家目录</h1>
        </div>
        <button
          type="button"
          onClick={() => {
            setNotice("");
            setError("");
            setEditing(null);
            setOpen(true);
          }}
          className="rounded-full bg-ink px-4 py-2 text-sm text-white transition-colors hover:bg-pine"
        >
          新增商家
        </button>
      </div>
      {notice ? (
        <p className={`mt-4 text-sm ${notice.includes("没有") || notice.includes("失败") || notice.includes("拦住") ? "text-[#9a5a4a]" : "text-pine"}`} role="status">
          {notice}
        </p>
      ) : null}
      <div className="mt-4 flex flex-wrap gap-2">
        <button type="button" disabled={status !== "ready"} onClick={() => setChecked(merchants.map((item) => item.id))} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">
          全选当前列表
        </button>
        <button type="button" disabled={status !== "ready" || checked.length === 0} onClick={() => openDelete("delete-batch", checked)} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">
          删除所选 {checked.length ? `(${checked.length})` : ""}
        </button>
        <button type="button" onClick={() => openDelete("clear-all", [])} className="rounded-full px-3 py-1 text-xs text-[#9a5a4a]">
          清空全部商家
        </button>
      </div>
      <div className="mt-8 grid gap-8 lg:grid-cols-[320px_1fr]">
        <div>
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索名称或网址" className="w-full border-b border-line bg-transparent py-2 text-sm outline-none focus:border-pine" />
          <div className="mt-3 flex flex-wrap gap-2">
            {["", "餐饮", "医疗", "零售", "本地服务"].map((item) => (
              <button key={item || "all"} type="button" onClick={() => setIndustry(item)} className={`rounded-full px-3 py-1 text-xs ${industry === item ? "bg-jade text-ink" : "text-muted"}`}>
                {item || "全部"}
              </button>
            ))}
          </div>
          {status === "error" ? (
            <div className="py-6">
              <p className="text-sm text-[#9a5a4a]">商家目录读取失败。</p>
              <button type="button" onClick={() => setVersion((value) => value + 1)} className="mt-2 text-sm text-pine">
                重试
              </button>
            </div>
          ) : (
            <ul className="mt-4">
              {status === "loading" ? <li className="py-6 text-sm text-muted">正在读取商家目录</li> : null}
              <AnimatePresence initial={false}>
                {status === "ready"
                  ? merchants.map((item) => (
                      <motion.li key={item.id} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="flex items-center gap-2 border-t border-line">
                        <input type="checkbox" checked={checked.includes(item.id)} aria-label={`选择 ${item.name}`} onChange={() => toggle(item.id)} />
                        <button type="button" onClick={() => { setSelected(undefined); setMerchantId(item.id); }} className={`flex w-full items-baseline justify-between py-3 text-left ${current?.id === item.id ? "text-ink" : "text-muted"}`}>
                          <span>{item.name}</span>
                          <span className="text-xs">{item.city}</span>
                        </button>
                      </motion.li>
                    ))
                  : null}
              </AnimatePresence>
              {status === "ready" && merchants.length === 0 ? <li className="py-6 text-sm text-muted">没有匹配的商家。</li> : null}
            </ul>
          )}
        </div>
        <div>
          {current ? (
            <motion.article key={current.id} initial={reduce ? false : { opacity: 0, x: 16 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.35, ease }} className="min-h-[420px] rounded-[28px] bg-jade p-8">
              <p className="text-[11px] tracking-[0.18em] text-pine">{current.industry}</p>
              <h2 className="mt-3 text-3xl font-semibold text-ink">{current.name}</h2>
              <dl className="mt-8 grid gap-6 sm:grid-cols-2">
                <div className="min-w-0"><dt className="text-xs text-muted">官网</dt><dd className="mt-1 break-all">{current.site}</dd></div>
                <div><dt className="text-xs text-muted">城市</dt><dd className="mt-1">{current.city}</dd></div>
                <div className="sm:col-span-2"><dt className="text-xs text-muted">主要竞品</dt><dd className="mt-1">{current.competitors.length ? current.competitors.join("、") : "尚未填写"}</dd></div>
              </dl>
              <p className="mt-10 max-w-md text-sm leading-6 text-pine">商家资料保存在数据库中。监测任务只保存配置，尚未执行 AI 监测。网站诊断会真实请求官网，得到的是技术评分，不是 AI 推荐率。知识库只保存官网摘录和手工录入。</p>
              <div className="mt-6 flex flex-wrap gap-2">
                <Link to={`/knowledge?merchant_id=${current.id}&merchant=${current.id}`} className="inline-flex rounded-full bg-ink px-4 py-2 text-sm text-white">打开知识库</Link>
                <button type="button" onClick={() => { setEditing(current); setOpen(true); setError(""); }} className="rounded-full bg-white px-4 py-2 text-sm text-ink">修改商家</button>
              </div>
              {relations && relations.merchant_id === current.id ? (
                <div className="mt-8 border-t border-line/70 pt-6">
                  <h3 className="text-sm font-semibold text-ink">关联数据</h3>
                  <p className="mt-2 text-sm leading-6 text-pine">知识条目 {relations.knowledge_items} 条，机器可信 {relations.trusted_items ?? 0} 条，需关注 {relations.attention_items ?? 0} 条，人工已确认 {relations.confirmed_items} 条。网页正文 {relations.passages} 块。采集记录 {relations.crawl_jobs} 次。监测任务 {relations.monitoring_tasks} 个。诊断报告 {relations.diagnosis_reports} 份。对话 {relations.conversations ?? 0} 段。检索记录 {relations.retrieval_queries ?? 0} 条。</p>
                  <p className="mt-2 text-sm leading-6 text-ink">{relations.detail}</p>
                  <div className="mt-4 flex flex-wrap gap-2">
                    <button type="button" onClick={() => { request.current++; setDialogError(""); setConfirmation({ kind: "clear-knowledge", target: current, ids: [current.id] }); }} className="rounded-full bg-white px-3 py-1 text-xs text-ink">只清空知识资料</button>
                    <button type="button" onClick={() => openDelete("delete-one", [current.id])} className="rounded-full px-3 py-1 text-xs text-[#9a5a4a]">删除商家</button>
                  </div>
                </div>
              ) : null}
            </motion.article>
          ) : (
            <motion.article key={status} initial={reduce ? false : { opacity: 0 }} animate={{ opacity: 1 }} className="min-h-[420px] rounded-[28px] bg-jade p-8">
              <p className="text-sm text-pine">{status === "error" ? "商家目录读取失败。" : status === "loading" ? "正在读取商家目录" : "没有匹配的商家。"}</p>
            </motion.article>
          )}
        </div>
      </div>
      <Drawer open={open} title={editing ? "修改商家" : "新增商家"} kicker="目录" onClose={() => { if (!submitting) { setOpen(false); setEditing(null); } }}>
        <form
          key={editing?.id ?? "new"}
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (submitting) return;
            const form = new FormData(event.currentTarget);
            const name = String(form.get("name") ?? "").trim();
            const site = String(form.get("site") ?? "").trim();
            const trade = String(form.get("industry") ?? "");
            const city = String(form.get("city") ?? "").trim();
            const competitors = splitCompetitors(String(form.get("competitors") ?? ""));
            if (!name || !/^https?:\/\/.+/.test(site) || !trade) {
              setError("请填写名称、http 开头的官网，并选择行业。");
              return;
            }
            const formElement = event.currentTarget;
            setSubmitting(true);
            setError("");
            const draft = { name, site, industry: trade, city: city || "未填写", competitors };
            const task = editing ? updateMerchant(editing.id, draft) : createMerchant(draft);
            task
              .then((created) => {
                formElement.reset();
                setOpen(false);
                setEditing(null);
                setNotice(editing ? "商家资料已更新。" : "已写入商家目录。");
                setQuery("");
                setIndustry("");
                setSelected({ id: created.id, owner: globalMerchantId });
                setVersion((value) => value + 1);
              })
              .catch((reason: unknown) => {
                setError(reason instanceof Error ? reason.message : "商家保存失败。");
              })
              .finally(() => setSubmitting(false));
          }}
        >
          <Field value={editing?.name} name="name" label="名称" />
          <Field value={editing?.site} name="site" label="官网" placeholder="https://" />
          <Field value={editing?.city} name="city" label="城市" />
          <Field value={editing?.competitors.join("、")} name="competitors" label="竞品" placeholder="多个名称用顿号或逗号分开" />
          <label className="block text-xs text-muted">
            行业
            <select defaultValue={editing?.industry ?? ""} name="industry" className="mt-1 w-full border-b border-line bg-transparent py-2 text-sm text-ink outline-none">
              <option value="">请选择</option>
              {editing?.industry && !["餐饮", "医疗", "零售", "本地服务"].includes(editing.industry) ? <option>{editing.industry}</option> : null}
              <option>餐饮</option>
              <option>医疗</option>
              <option>零售</option>
              <option>本地服务</option>
            </select>
          </label>
          {error ? <p className="text-sm text-[#9a5a4a]">{error}</p> : null}
          <button type="submit" disabled={submitting} className="rounded-full bg-ink px-4 py-2 text-sm text-white disabled:opacity-50">
            {submitting ? "保存中" : "保存"}
          </button>
        </form>
      </Drawer>
      <ConfirmDialog
        open={dialog === "clear-knowledge" && Boolean(target)}
        title="只清空知识资料"
        body={`将清空「${target?.name ?? ""}」的结构化知识、网页正文和采集记录。商家本身、监测任务、诊断报告仍保留。表结构和 .env 不会改动。`}
        deleted={["结构化知识（含已确认）", "网页正文", "采集记录与页面摘要"]}
        kept={["商家目录行", "监测任务", "诊断报告", "对话与检索历史", "表结构与 .env"]}
        phrase="清空知识库"
        danger
        secondConfirm
        confirmLabel="清空知识"
        busy={busy}
        error={dialogError}
        onCancel={() => setConfirmation(null)}
        onConfirm={() => {
          if (!target || busy) return;
          setBusy(true);
          clearLibrary(target.id, "all", "清空知识库")
            .then((result) => finish(result.note, { clearChecked: false }))
            .catch((reason: unknown) => {
              const text = reason instanceof Error ? reason.message : "知识资料没有清空。";
              setDialogError(text);
              setNotice(text);
            })
            .finally(() => setBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog === "delete-one" || dialog === "delete-batch"}
        title={dialog === "delete-one" ? `删除商家「${target?.name ?? ""}」` : `删除所选 ${confirmation?.ids.length} 个商家`}
        body={impact ? [impact.note, impact.names.join("、")].join(" ") : "删除前请核对影响。不会删除表结构或配置。"}
        deleted={impact?.deleted}
        kept={impact?.kept}
        phrase="确认删除"
        danger
        secondConfirm
        confirmLabel="删除商家"
        busy={busy}
        error={dialogError}
        onCancel={() => { setConfirmation(null); setDialogError(""); }}
        onConfirm={() => {
          if (!confirmation?.ids.length || busy) return;
          const ids = confirmation.ids;
          setBusy(true);
          batchDeleteMerchants(ids, "确认删除")
            .then((result) => {
              finish(`已删除 ${result.deleted} 个商家。`, { clearSelection: Boolean(current && ids.includes(current.id)) });
            })
            .catch((reason: unknown) => {
              const text = reason instanceof Error ? reason.message : "商家没有删除。";
              setDialogError(text);
              setNotice(text);
            })
            .finally(() => setBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog === "clear-all"}
        title="清空全部商家"
        body={impact?.note ?? "将删除目录中的全部商家及其关联业务数据。不会 DROP 表、不会改 alembic、不会动 .env。"}
        deleted={impact?.deleted}
        kept={impact?.kept}
        phrase="清空全部商家"
        danger
        secondConfirm
        confirmLabel="清空全部"
        busy={busy}
        error={dialogError}
        onCancel={() => { setConfirmation(null); setDialogError(""); }}
        onConfirm={() => {
          setBusy(true);
          clearAllMerchants("清空全部商家")
            .then((result) => {
              setSelected(undefined);
              finish(`已清空 ${result.deleted} 个商家。`, { clearSelection: true });
            })
            .catch((reason: unknown) => {
              const text = reason instanceof Error ? reason.message : "没有清空商家。";
              setDialogError(text);
              setNotice(text);
            })
            .finally(() => setBusy(false));
        }}
      />
    </div>
  );
}

function Field({ name, label, placeholder, value }: { name: string; label: string; placeholder?: string; value?: string }) {
  return (
    <label className="block text-xs text-muted">
      {label}
      <input defaultValue={value ?? ""} name={name} placeholder={placeholder} className="mt-1 w-full border-b border-line bg-transparent py-2 text-sm text-ink outline-none" />
    </label>
  );
}
