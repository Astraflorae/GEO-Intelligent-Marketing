import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import {
  clearQuestions,
  confirmBankVersion,
  deleteQuestion,
  generateQuestions,
  getBusinessProfile,
  listBankVersions,
  listPlatforms,
  listQuestions,
  saveBusinessProfile,
  updateQuestion,
  type BankVersion,
  type BusinessProfile,
  type MonitorQuestion,
  type MonitoringPlatform,
} from "../api/monitoring";
import { MonitorExecution } from "../components/MonitorExecution";
import { WIZARD_STEPS } from "../monitor/display";
import { useMerchant } from "../store";

const TYPE_LABEL: Record<string, string> = {
  brand: "品牌直问",
  industry_rec: "行业推荐",
  geo_rec: "地域推荐",
  product_rec: "产品推荐",
  competitor: "竞品",
  decision: "决策",
};

const KIND_LABEL: Record<string, string> = {
  organic: "自然问",
  compare: "对比",
  brand_fact: "品牌事实",
  reputation: "口碑",
};

export function MonitorWizardPage() {
  const { merchantId } = useMerchant();
  return <MerchantWizard key={merchantId} />;
}

function MerchantWizard() {
  const { merchantId, merchant } = useMerchant();
  const [step, setStep] = useState(0);
  const [platforms, setPlatforms] = useState<MonitoringPlatform[]>([]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [offline, setOffline] = useState(false);
  const [questions, setQuestions] = useState<MonitorQuestion[]>([]);
  const [audience, setAudience] = useState("");
  const [product, setProduct] = useState("");
  const [location, setLocation] = useState("");
  const [editing, setEditing] = useState("");
  const [draftText, setDraftText] = useState("");
  const [error, setError] = useState("");
  const [generationNote, setGenerationNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [concurrency, setConcurrency] = useState("auto");
  const [draftVersion, setDraftVersion] = useState<BankVersion | null>(null);
  const [confirmed, setConfirmed] = useState<BankVersion | null>(null);
  const [profile, setProfile] = useState<BusinessProfile | null>(null);
  const profileRevision = useRef(0);
  const [profileInput, setProfileDraft] = useState<string | null>(null);
  const profileDraft = profileInput ?? (profile?.product_classes ?? []).join("、");
  const [revision, setRevision] = useState(0);

  function reloadQuestions() {
    setRevision((value) => value + 1);
  }

  useEffect(() => {
    if (!merchantId) return;
    let active = true;
    listQuestions({ merchantId })
      .then((rows) => { if (active) setQuestions(rows.filter((row) => row.merchant_id === merchantId)); })
      .catch(() => { if (active) setQuestions([]); });
    listBankVersions(merchantId, "draft")
      .then((rows) => { if (active) setDraftVersion(rows.find((row) => row.merchant_id === merchantId) ?? null); })
      .catch(() => { if (active) setDraftVersion(null); });
    listBankVersions(merchantId, "confirmed")
      .then((rows) => { if (active) setConfirmed(rows.find((row) => row.merchant_id === merchantId) ?? null); })
      .catch(() => { if (active) setConfirmed(null); });
    const reading = profileRevision.current;
    getBusinessProfile(merchantId)
      .then((row) => { if (active && reading === profileRevision.current) setProfile(row); })
      .catch(() => { if (active && reading === profileRevision.current) setProfile(null); });
    return () => { active = false; };
  }, [merchantId, revision]);

  useEffect(() => {
    let active = true;
    listPlatforms()
      .then((platformRows) => {
        if (!active) return;
        setPlatforms(platformRows);
        setChosen(platformRows.filter((item) => item.availability === "connected" && item.queue_role === "live").map((item) => item.id));
      })
      .catch(() => { if (active) setError("平台名单读取失败。"); });
    return () => { active = false; };
  }, []);

  function generate(family: "organic" | "brand_direct", replace = false) {
    setBusy(true);
    setError("");
    setGenerationNote("");
    generateQuestions({
      merchant_id: merchantId,
      audience,
      product,
      location,
      include_brand: family === "brand_direct",
      family,
      replace,
    })
      .then((payload) => {
        if (!Array.isArray(payload)) {
          if (payload.hint) setError(payload.hint);
          if (payload.profile) setProfile(payload.profile);
        } else {
          const scope = product.trim() ? "本次填写的品类只用于出题，业务画像单独保存。" : "";
          setGenerationNote(payload.length
            ? `已生成 ${payload.length} 条草稿。${scope}`
            : "没有可新增的题目，原有草稿已保留。");
        }
        reloadQuestions();
      })
      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "生成失败。依据不足时请到知识库补充摘录或在本页填写品类。"))
      .finally(() => setBusy(false));
  }

  const confirmedIds = confirmed?.question_ids ?? [];
  const versionId = confirmed?.id ?? "";

  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-[11px] tracking-[0.22em] text-pine">NEW MONITOR</p>
          <h1 className="mt-2 text-4xl font-semibold text-ink">新建监测</h1>
          <p className="mt-2 max-w-xl text-sm text-muted">先看业务画像再生成四类草稿。未确认的官网摘录只辅助画像，正式监测只使用已确认的题库版本。</p>
        </div>
        <Link to="/monitors" className="text-sm text-pine">
          返回结果
        </Link>
      </div>

      <ol className="mt-8 flex flex-wrap gap-2">
        {WIZARD_STEPS.map((label, index) => (
          <li key={label}>
            <button
              type="button"
              onClick={() => {
                if (index <= step) setStep(index);
              }}
              className={`rounded-full px-3 py-1 text-xs ${index === step ? "bg-ink text-white" : index < step ? "bg-jade text-ink" : "text-muted"}`}
            >
              {index + 1} {label}
            </button>
          </li>
        ))}
      </ol>
      {error ? <p className="mt-4 text-sm text-[#9a5a4a]">{error}</p> : null}

      {step === 0 ? (
        <section className="mt-8 rounded-[28px] bg-jade p-6">
          <p className="text-sm text-muted">监测对象是当前商家。需要换商家请用顶栏切换。</p>
          {merchant ? (
            <p className="mt-4 text-lg font-semibold text-ink">
              {merchant.name}
              <span className="ml-2 text-sm font-normal text-muted">{merchant.city || merchant.site || ""}</span>
            </p>
          ) : (
            <p className="mt-4 text-sm text-muted">请先在顶栏选择一家商家。</p>
          )}
          <button type="button" disabled={!merchantId} onClick={() => setStep(1)} className="mt-6 rounded-full bg-pine px-4 py-2 text-sm text-white disabled:opacity-50">
            下一步：设置问题
          </button>
        </section>
      ) : null}

      {step === 1 ? (
        <section className="mt-8 rounded-[28px] bg-jade p-6">
          <p className="text-sm text-muted">先看业务画像，再生成四类草稿。官网高可信未确认摘录只辅助画像与草稿，不会当成已确认事实。不会用行业标签套模板，也不会编造型号和认证。</p>
          {profile ? (
            <div className="mt-4 rounded-2xl bg-white/70 p-4 text-sm">
              <p className="text-xs text-pine">商家业务画像{profile.unconfirmed_used ? " · 含未确认官网摘录" : ""}</p>
              <p className="mt-1 text-ink">品类 {(profile.product_classes ?? []).join("、") || "尚未识别"}</p>
              <p className="mt-1 text-muted">场景 {(profile.scenes ?? []).join("、") || "—"} · 地点 {(profile.locations ?? []).join("、") || "—"} · 竞品 {(profile.competitors ?? []).join("、") || "—"}</p>
              {profile.hint ? <p className="mt-2 text-xs text-[#9a5a4a]">{profile.hint}</p> : null}
              <label className="mt-3 block text-xs text-muted">
                修改品类（顿号分隔）
                <input value={profileDraft} onChange={(event) => setProfileDraft(event.target.value)} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
              </label>
              <div className="mt-3 flex flex-wrap gap-3">
                <button
                  type="button"
                  disabled={busy || !merchantId}
                  onClick={() => {
                    setBusy(true);
                    saveBusinessProfile({
                      merchant_id: merchantId,
                      product_classes: profileDraft.split(/[、,，]/).map((item) => item.trim()).filter(Boolean),
                    })
                      .then((row) => {
                        // An older profile read must not replace the saved response.
                        profileRevision.current += 1;
                        setProfile(row);
                        setProfileDraft((current) => current === profileDraft ? null : current);
                      })
                      .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "画像没有保存。"))
                      .finally(() => setBusy(false));
                  }}
                  className="text-xs text-pine"
                >
                  保存画像
                </button>
                <Link to="/knowledge" className="text-xs text-pine">
                  去知识库补充摘录
                </Link>
              </div>
            </div>
          ) : null}
          <div className="mt-4 grid gap-3 md:grid-cols-3">
            <label className="text-xs text-muted">
              人群（可空）
              <input value={audience} onChange={(event) => setAudience(event.target.value)} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
            </label>
            <label className="text-xs text-muted">
              品类（知识不足时请人工填）
              <input value={product} onChange={(event) => setProduct(event.target.value)} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
            </label>
            <label className="text-xs text-muted">
              地点（可空）
              <input value={location} onChange={(event) => setLocation(event.target.value)} placeholder={merchant?.city && merchant.city !== "未填写" ? merchant.city : ""} className="mt-1 w-full border-b border-line bg-transparent py-1 text-sm text-ink outline-none" />
            </label>
          </div>
          <div className="mt-5 flex flex-wrap gap-3">
            <button type="button" disabled={busy || !merchantId} onClick={() => generate("organic")} className="rounded-full bg-ink px-4 py-2 text-sm text-white disabled:opacity-50">
              生成自然问句
            </button>
            <button type="button" disabled={busy || !merchantId} onClick={() => generate("brand_direct")} className="rounded-full border border-ink px-4 py-2 text-sm disabled:opacity-50">
              生成品牌直问
            </button>
            <button type="button" disabled={busy || !!editing} onClick={() => generate("organic", true)} className="text-sm text-pine">
              重新生成草稿
            </button>
            <button
              type="button"
              disabled={busy || !!editing}
              onClick={() => {
                if (!window.confirm("清空当前商家的全部草稿？手写和修改过的草稿也会删除，已确认题目会保留。")) return;
                setBusy(true);
                setError("");
                setGenerationNote("");
                clearQuestions(merchantId)
                  .then(() => reloadQuestions())
                  .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "清空失败。"))
                  .finally(() => setBusy(false));
              }}
              className="text-sm text-muted"
            >
              清空草稿
            </button>
          </div>
          <p className="mt-2 text-xs text-muted">重新生成只替换本次任务里未经编辑的自动自然问句和对比题。手写题、已修改的题目和品牌直问会保留。</p>
          {generationNote ? <p role="status" className="mt-2 text-sm text-pine">{generationNote}</p> : null}
          <ul className="mt-4 space-y-3">
            {questions.map((item) => (
              <li key={item.id} className="border-t border-line pt-3 text-sm">
                <span className="text-xs text-pine">{TYPE_LABEL[item.question_type] ?? item.question_type}</span>
                {item.eval_kind ? <span className="ml-2 text-xs text-muted">{KIND_LABEL[item.eval_kind] ?? item.eval_kind}</span> : null}
                <span className="ml-2 text-xs text-muted">
                  {item.bank_status === "confirmed" ? "已确认" : item.bank_status === "legacy" ? "历史" : "草稿"}
                </span>
                {editing === item.id ? (
                  <div className="mt-2 flex gap-2">
                    <input value={draftText} onChange={(event) => setDraftText(event.target.value)} className="w-full border-b border-line bg-transparent py-1 outline-none" />
                    <button
                      type="button"
                      onClick={() => {
                        updateQuestion(item.id, { ...item, merchant_id: item.merchant_id, question_type: item.question_type, text: draftText })
                          .then(() => {
                            setEditing("");
                            reloadQuestions();
                          })
                          .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "保存失败。"));
                      }}
                      className="text-xs text-pine"
                    >
                      保存
                    </button>
                    <button type="button" onClick={() => setEditing("")} className="text-xs text-muted">取消</button>
                  </div>
                ) : (
                  <p>{item.text}</p>
                )}
                {item.rationale ? <p className="mt-1 text-xs text-muted">依据：{item.rationale}</p> : null}
                {item.similar_warning && item.similar_warning.length > 0 ? <p className="mt-1 text-xs text-[#9a5a4a]">与已有问句相近。</p> : null}
                {item.industry_fit === "needs_review" ? <p className="mt-1 text-xs text-[#9a5a4a]">行业匹配待人工核对。</p> : null}
                {item.bank_status !== "confirmed" ? (
                  <div className="mt-1 flex gap-3 text-xs text-muted">
                    <button
                      type="button"
                      onClick={() => {
                        setEditing(item.id);
                        setDraftText(item.text);
                      }}
                    >
                      编辑
                    </button>
                    <button type="button" onClick={() => deleteQuestion(item.id).then(() => reloadQuestions())}>
                      删除
                    </button>
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
          <div className="mt-6 flex flex-wrap gap-3">
            <button type="button" onClick={() => setStep(0)} className="text-sm text-muted">
              上一步
            </button>
            <button
              type="button"
              disabled={busy || !draftVersion}
              onClick={() => {
                if (!draftVersion) return;
                setBusy(true);
                confirmBankVersion(draftVersion.id)
                  .then((row) => {
                    if (row.merchant_id !== merchantId || row.id !== draftVersion.id) {
                      throw new Error("返回的题库版本与当前选择不符，请重新核对。");
                    }
                    setConfirmed(row);
                    reloadQuestions();
                  })
                  .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "确认失败。"))
                  .finally(() => setBusy(false));
              }}
              className="rounded-full border border-ink px-4 py-2 text-sm disabled:opacity-50"
            >
              确认本题库
            </button>
            <button type="button" disabled={confirmedIds.length === 0} onClick={() => setStep(2)} className="rounded-full bg-pine px-4 py-2 text-sm text-white disabled:opacity-50">
              下一步：选择平台
            </button>
          </div>
        </section>
      ) : null}

      {step === 2 ? (
        <section className="mt-8 rounded-[28px] bg-jade p-6">
          <p className="text-sm text-muted">只显示业务名称。密钥与接入细节在「技术调试」。</p>
          <div className="mt-4 flex flex-wrap gap-2">
            {platforms.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setChosen((current) => (current.includes(item.id) ? current.filter((id) => id !== item.id) : [...current, item.id]))}
                className={`rounded-full px-3 py-1 text-xs ${chosen.includes(item.id) ? "bg-ink text-white" : "bg-white/70 text-muted"}`}
              >
                {item.name} · {item.availability_label}
              </button>
            ))}
          </div>
          <label className="mt-4 flex items-center gap-2 text-xs text-muted">
            <input type="checkbox" checked={offline} onChange={(event) => setOffline(event.target.checked)} />
            同时跑离线对照（同一模型不联网，单独统计）
          </label>
          <details className="mt-5 text-sm text-muted">
            <summary className="cursor-pointer text-pine">高级：并发（普通使用保持自动）</summary>
            <p className="mt-2 text-xs">自动模式从低并发爬升，稳定后最高 16。固定 1 为串行对照。不会提高调用次数或预算上限。</p>
            <select value={concurrency} onChange={(event) => setConcurrency(event.target.value)} className="mt-2 border-b border-line bg-transparent py-1 text-sm text-ink outline-none">
              <option value="auto">自动（目标 8，可升至 16）</option>
              <option value="1">固定 1（串行）</option>
              <option value="4">固定 4</option>
              <option value="8">固定 8</option>
              <option value="16">固定 16</option>
            </select>
          </details>
          <div className="mt-6 flex gap-3">
            <button type="button" onClick={() => setStep(1)} className="text-sm text-muted">
              上一步
            </button>
            <button type="button" disabled={chosen.length === 0 || confirmedIds.length === 0} onClick={() => setStep(3)} className="rounded-full bg-pine px-4 py-2 text-sm text-white disabled:opacity-50">
              下一步：确认费用
            </button>
          </div>
        </section>
      ) : null}

      {step >= 3 ? (
        <MonitorExecution merchantId={merchantId} versionId={versionId} questionIds={confirmedIds} platforms={chosen} includeOffline={offline} concurrency={concurrency} />
      ) : null}
    </div>
  );
}
