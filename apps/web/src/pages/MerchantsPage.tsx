import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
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
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [status, setStatus] = useState<Status>("loading");
  const [selected, setSelected] = useState("");
  const [checked, setChecked] = useState<string[]>([]);
  const [version, setVersion] = useState(0);
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [relations, setRelations] = useState<MerchantRelations | null>(null);
  const [dialog, setDialog] = useState<DialogKind>(null);
  const [impact, setImpact] = useState<MerchantImpact | null>(null);
  const [busy, setBusy] = useState(false);
  const [dialogError, setDialogError] = useState("");

  useEffect(() => {
    let alive = true;
    const handle = window.setTimeout(() => {
      setStatus("loading");
      listMerchants({ q: query.trim(), industry })
        .then((rows) => {
          if (!alive) return;
          setMerchants(rows);
          setSelected((current) => {
            if (rows.some((item) => item.id === current)) return current;
            if (globalMerchantId && rows.some((item) => item.id === globalMerchantId)) return globalMerchantId;
            return current || rows[0]?.id || "";
          });
          setChecked((current) => current.filter((id) => rows.some((item) => item.id === id)));
          setStatus("ready");
        })
        .catch(() => {
          if (!alive) return;
          setMerchants([]);
          setStatus("error");
        });
    }, query.trim() ? 280 : 0);
    return () => {
      alive = false;
      window.clearTimeout(handle);
    };
  }, [globalMerchantId, industry, query, version]);

  useEffect(() => {
    if (!selected) {
      setRelations(null);
      return;
    }
    getMerchantRelations(selected)
      .then(setRelations)
      .catch(() => setRelations(null));
  }, [selected, version]);

  const current = merchants.find((item) => item.id === selected) ?? null;

  function toggle(id: string) {
    setChecked((currentIds) => (currentIds.includes(id) ? currentIds.filter((item) => item !== id) : [...currentIds, id]));
  }

  function openDelete(kind: DialogKind, ids: string[]) {
    setNotice("");
    setDialogError("");
    merchantImpact(ids)
      .then((row) => {
        setImpact(row);
        setDialog(kind);
      })
      .catch((reason: unknown) => setNotice(reason instanceof Error ? reason.message : "无法读取删除影响。"));
  }

  function finish(message: string, options?: { clearSelection?: boolean; clearChecked?: boolean }) {
    setDialog(null);
    setImpact(null);
    setDialogError("");
    setNotice(message);
    if (options?.clearChecked !== false) setChecked([]);
    if (options?.clearSelection) setSelected("");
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
            setEditing(false);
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
        <button type="button" onClick={() => setChecked(merchants.map((item) => item.id))} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">
          全选当前列表
        </button>
        <button type="button" disabled={checked.length === 0} onClick={() => openDelete("delete-batch", checked)} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">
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
                        <button type="button" onClick={() => { setSelected(item.id); setMerchantId(item.id); }} className={`flex w-full items-baseline justify-between py-3 text-left ${current?.id === item.id ? "text-ink" : "text-muted"}`}>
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
        <AnimatePresence mode="wait">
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
                <button type="button" onClick={() => { setEditing(true); setOpen(true); setError(""); }} className="rounded-full bg-white px-4 py-2 text-sm text-ink">修改商家</button>
              </div>
              {relations && relations.merchant_id === current.id ? (
                <div className="mt-8 border-t border-line/70 pt-6">
                  <h3 className="text-sm font-semibold text-ink">关联数据</h3>
                  <p className="mt-2 text-sm leading-6 text-pine">知识条目 {relations.knowledge_items} 条，机器可信 {relations.trusted_items ?? 0} 条，需关注 {relations.attention_items ?? 0} 条，人工已确认 {relations.confirmed_items} 条。网页正文 {relations.passages} 块。采集记录 {relations.crawl_jobs} 次。监测任务 {relations.monitoring_tasks} 个。诊断报告 {relations.diagnosis_reports} 份。对话 {relations.conversations ?? 0} 段。检索记录 {relations.retrieval_queries ?? 0} 条。</p>
                  <p className="mt-2 text-sm leading-6 text-ink">{relations.detail}</p>
                  <div className="mt-4 flex flex-wrap gap-2">
                    <button type="button" onClick={() => setDialog("clear-knowledge")} className="rounded-full bg-white px-3 py-1 text-xs text-ink">只清空知识资料</button>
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
        </AnimatePresence>
      </div>
      <Drawer open={open} title={editing ? "修改商家" : "新增商家"} kicker="目录" onClose={() => { setOpen(false); setEditing(false); }}>
        <form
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
            const task = editing && current ? updateMerchant(current.id, draft) : createMerchant(draft);
            task
              .then((created) => {
                formElement.reset();
                setOpen(false);
                setEditing(false);
                setNotice(editing ? "商家资料已更新。" : "已写入商家目录。");
                setQuery("");
                setIndustry("");
                setSelected(created.id);
                setVersion((value) => value + 1);
              })
              .catch((reason: unknown) => {
                setError(reason instanceof Error ? reason.message : "商家保存失败。");
              })
              .finally(() => setSubmitting(false));
          }}
        >
          <Field name="name" label="名称" />
          <Field name="site" label="官网" placeholder="https://" />
          <Field name="city" label="城市" />
          <Field name="competitors" label="竞品" placeholder="多个名称用顿号或逗号分开" />
          <label className="block text-xs text-muted">
            行业
            <select name="industry" className="mt-1 w-full border-b border-line bg-transparent py-2 text-sm text-ink outline-none">
              <option value="">请选择</option>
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
        open={dialog === "clear-knowledge" && Boolean(current)}
        title="只清空知识资料"
        body={`将清空「${current?.name ?? ""}」的结构化知识、网页正文和采集记录。商家本身、监测任务、诊断报告仍保留。表结构和 .env 不会改动。`}
        deleted={["结构化知识（含已确认）", "网页正文", "采集记录与页面摘要"]}
        kept={["商家目录行", "监测任务", "诊断报告", "对话与检索历史", "表结构与 .env"]}
        phrase="清空知识库"
        danger
        secondConfirm
        confirmLabel="清空知识"
        busy={busy}
        error={dialogError}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          if (!current) return;
          setBusy(true);
          clearLibrary(current.id, "all", "清空知识库")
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
        title={dialog === "delete-one" ? `删除商家「${current?.name ?? ""}」` : `删除所选 ${checked.length} 个商家`}
        body={impact?.note ?? "删除前请核对影响。不会删除表结构或配置。"}
        deleted={impact?.deleted}
        kept={impact?.kept}
        phrase="确认删除"
        danger
        secondConfirm
        confirmLabel="删除商家"
        busy={busy}
        error={dialogError}
        onCancel={() => { setDialog(null); setImpact(null); setDialogError(""); }}
        onConfirm={() => {
          const ids = dialog === "delete-one" && current ? [current.id] : checked;
          setBusy(true);
          batchDeleteMerchants(ids, "确认删除")
            .then((result) => {
              if (current && ids.includes(current.id)) setSelected("");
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
        onCancel={() => { setDialog(null); setImpact(null); setDialogError(""); }}
        onConfirm={() => {
          setBusy(true);
          clearAllMerchants("清空全部商家")
            .then((result) => {
              setSelected("");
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

function Field({ name, label, placeholder }: { name: string; label: string; placeholder?: string }) {
  return (
    <label className="block text-xs text-muted">
      {label}
      <input name={name} placeholder={placeholder} className="mt-1 w-full border-b border-line bg-transparent py-2 text-sm text-ink outline-none" />
    </label>
  );
}
