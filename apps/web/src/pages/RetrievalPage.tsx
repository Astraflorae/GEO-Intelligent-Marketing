import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import { listMerchants, type Merchant } from "../api/merchants";
import {
  askQuestion,
  clearConversations,
  createConversation,
  deleteConversation,
  deleteMessage,
  getConversation,
  getProvider,
  listConversations,
  type ChatMessage,
  type Conversation,
  type ProviderStatus,
} from "../api/qa";
import {
  clearRetrievalHistory,
  deleteRetrievalHistory,
  getRetrievalHit,
  listRetrievalHistory,
  searchKnowledge,
  type HitDetail,
  type RetrievalHistory,
  type RetrievalResult,
} from "../api/retrieval";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Drawer } from "../components/Drawer";
import { ease } from "../motion";

type RetrievalDialog = "conversation" | "conversations" | "message" | "history" | "histories" | null;

const METHODS = { keyword: "关键词基线", vector: "向量", hybrid: "混合" } as const;
const STATUS = { completed: "完成", failed: "调用失败", unconfigured: "尚未配置模型", no_knowledge: "知识库没有可靠资料" } as const;
const KINDS = [
  ["", "全部类型"],
  ["brand_name", "品牌名称"],
  ["introduction", "品牌介绍"],
  ["industry", "所属行业"],
  ["history", "品牌历史"],
  ["products", "产品及服务"],
  ["stores", "门店信息"],
  ["hours", "营业时间"],
  ["contact", "联系方式"],
  ["address", "地址"],
  ["faq", "常见问题"],
] as const;

type DraftMessage = ChatMessage & { streaming?: boolean; liveStatus?: string };

export function RetrievalPage() {
  const reduce = useReducedMotion();
  const [mode, setMode] = useState<"search" | "qa">("search");
  const [merchants, setMerchants] = useState<Merchant[]>([]);
  const [merchantId, setMerchantId] = useState("");
  const [kind, setKind] = useState("");
  const [method, setMethod] = useState<"keyword" | "vector" | "hybrid">("hybrid");
  const [confirmedOnly, setConfirmedOnly] = useState(false);
  const [question, setQuestion] = useState("");
  const [phase, setPhase] = useState<"idle" | "loading" | "ready" | "empty" | "error">("idle");
  const [result, setResult] = useState<RetrievalResult | null>(null);
  const [history, setHistory] = useState<RetrievalHistory[]>([]);
  const [openId, setOpenId] = useState("");
  const [error, setError] = useState("");
  const [provider, setProvider] = useState<ProviderStatus | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState("");
  const [messages, setMessages] = useState<DraftMessage[]>([]);
  const [asking, setAsking] = useState(false);
  const [evidenceFor, setEvidenceFor] = useState("");
  const [debug, setDebug] = useState(false);
  const [expanded, setExpanded] = useState<HitDetail | null>(null);
  const [dialog, setDialog] = useState<RetrievalDialog>(null);
  const [pendingMessage, setPendingMessage] = useState("");
  const [pendingHistory, setPendingHistory] = useState("");
  const [dialogBusy, setDialogBusy] = useState(false);

  useEffect(() => {
    listMerchants({})
      .then(setMerchants)
      .catch(() => setError("商家目录暂时无法读取。"));
    listRetrievalHistory()
      .then(setHistory)
      .catch(() => setHistory([]));
    getProvider()
      .then(setProvider)
      .catch(() => setProvider(null));
    listConversations()
      .then(setConversations)
      .catch(() => setConversations([]));
  }, []);

  function run(text = question) {
    const asked = text.trim();
    if (!asked || phase === "loading") return;
    setQuestion(asked);
    setError("");
    setResult(null);
    setOpenId("");
    setPhase("loading");
    searchKnowledge({ question: asked, merchant_id: merchantId || undefined, kind, confirmed_only: debug ? confirmedOnly : false, mode: method, debug })
      .then((row) => {
        setResult(row);
        setPhase(row.hits.length ? "ready" : "empty");
        return listRetrievalHistory();
      })
      .then(setHistory)
      .catch((reason: unknown) => {
        setPhase("error");
        setError(reason instanceof Error ? reason.message : "检索没有完成。");
      });
  }

  async function ask(text = question) {
    const asked = text.trim();
    if (!asked || asking) return;
    setQuestion(asked);
    setError("");
    setAsking(true);
    const placeholderId = `live-${Date.now()}`;
    const userMessage = localMessage("user", asked);
    const placeholder: DraftMessage = { ...localMessage("assistant", ""), id: placeholderId, streaming: true, liveStatus: "retrieving" };
    try {
      const current = conversations.find((item) => item.id === conversationId);
      const sameMerchant = Boolean(current && (current.merchant_id ?? "") === merchantId);
      let activeId = conversationId;
      if (!sameMerchant) {
        const created = await createConversation(merchantId || null);
        activeId = created.id;
        setConversationId(created.id);
        setConversations((items) => [created, ...items.filter((item) => item.id !== created.id)]);
        setMessages([userMessage, placeholder]);
      } else {
        setMessages((items) => [...items, userMessage, placeholder]);
      }
      await askQuestion(activeId, { question: asked, kind, confirmed_only: debug ? confirmedOnly : false }, (event) => {
        if (event.event === "sources") {
          setMessages((items) => items.map((item) => (item.id === placeholderId ? { ...item, sources: event.sources } : item)));
        }
        if (event.event === "status") {
          setMessages((items) =>
            items.map((item) => (item.id === placeholderId ? { ...item, liveStatus: event.status, model_name: event.model_name } : item)),
          );
        }
        if (event.event === "token") {
          setMessages((items) =>
            items.map((item) => (item.id === placeholderId ? { ...item, content: item.content + event.text, liveStatus: "generating" } : item)),
          );
        }
        if (event.event === "error") {
          setError(event.message);
        }
        if (event.event === "done") {
          setMessages((items) => items.map((item) => (item.id === placeholderId ? { ...event.message, streaming: false } : item)));
        }
      });
      const saved = await getConversation(activeId);
      setMessages(saved.messages ?? []);
      const listed = await listConversations();
      setConversations(listed);
    } catch (reason: unknown) {
      setError(reason instanceof Error ? reason.message : "问答没有完成。");
      setMessages((items) =>
        items.map((item) =>
          item.id === placeholderId
            ? { ...item, streaming: false, status: "failed", error_message: reason instanceof Error ? reason.message : "问答没有完成。" }
            : item,
        ),
      );
    } finally {
      setAsking(false);
    }
  }

  async function openConversation(id: string) {
    setError("");
    const row = await getConversation(id);
    setConversationId(row.id);
    setMerchantId(row.merchant_id ?? "");
    setMessages(row.messages ?? []);
    setEvidenceFor("");
  }

  async function removeConversation() {
    if (!conversationId || asking) return;
    setDialog("conversation");
  }

  async function removeAllConversations() {
    if (asking) return;
    setDialog("conversations");
  }

  async function removeOneMessage(id: string) {
    if (asking || id.startsWith("live-") || id.startsWith("user-") || id.startsWith("assistant-")) return;
    setPendingMessage(id);
    setDialog("message");
  }

  async function removeHistory(id: string) {
    setPendingHistory(id);
    setDialog("history");
  }

  async function removeAllHistory() {
    setDialog("histories");
  }

  function hostOf(url: string) {
    try {
      return url ? new URL(url).host : "无来源";
    } catch {
      return url || "无来源";
    }
  }

  const lastUser = [...messages].reverse().find((item) => item.role === "user");

  return (
    <div>
      <p className="text-[11px] tracking-[0.22em] text-pine">RETRIEVAL</p>
      <div className="mt-2 flex flex-wrap items-end justify-between gap-4">
        <h1 className="text-4xl font-semibold text-ink">{mode === "search" ? "知识检索" : "智能问答"}</h1>
        <div className="rounded-full bg-white p-1">
          <button type="button" onClick={() => setMode("search")} className={`rounded-full px-4 py-1.5 text-sm ${mode === "search" ? "bg-ink text-white" : "text-ink"}`}>检索</button>
          <button type="button" onClick={() => setMode("qa")} className={`rounded-full px-4 py-1.5 text-sm ${mode === "qa" ? "bg-ink text-white" : "text-ink"}`}>问答</button>
        </div>
      </div>
      <p className="mt-3 max-w-2xl text-sm leading-6 text-muted">
        {mode === "search"
          ? "关键词基线只查结构化知识。向量和混合还会查网页正文，网页正文尚未审核。"
          : "问答先使用同一套知识检索，再把检索到的条目交给已配置的模型。没有配置模型时不会生成回答。"}
      </p>

      {mode === "qa" && provider && !provider.configured ? (
        <p className="mt-4 rounded-[20px] bg-jade px-4 py-3 text-sm leading-6 text-ink">尚未配置模型服务。请在服务端设置 API_BASE_URL、API_KEY 和 MODEL_NAME 后重启接口。当前不会返回伪造的回答。</p>
      ) : null}
      {mode === "qa" && provider?.configured ? (
        <p className="mt-4 text-sm text-pine">当前模型 {provider.model_name}</p>
      ) : null}

      <form
        className="mt-8 rounded-[28px] bg-white p-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (mode === "search") run();
          else void ask();
        }}
      >
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder={mode === "search" ? "例如：海底捞是什么时候创立的？" : "输入关于这个商家的问题"}
          className="w-full bg-transparent px-2 py-3 text-lg text-ink outline-none"
        />
        <div className="mt-2 flex flex-wrap items-center gap-3 border-t border-line pt-3">
          <select value={merchantId} onChange={(event) => setMerchantId(event.target.value)} className="bg-transparent text-sm text-ink outline-none">
            <option value="">全部商家</option>
            {merchants.map((item) => (
              <option key={item.id} value={item.id}>{item.name}</option>
            ))}
          </select>
          <select value={kind} onChange={(event) => setKind(event.target.value)} className="bg-transparent text-sm text-ink outline-none">
            {KINDS.map(([key, label]) => (
              <option key={key} value={key}>{label}</option>
            ))}
          </select>
          {mode === "search" ? (
            <select value={method} onChange={(event) => setMethod(event.target.value as "keyword" | "vector" | "hybrid")} className="bg-transparent text-sm text-ink outline-none">
              <option value="hybrid">混合</option>
              <option value="keyword">关键词基线</option>
              <option value="vector">向量</option>
            </select>
          ) : null}
          <button type="button" onClick={() => setDebug((value) => !value)} className={`rounded-full px-3 py-1 text-xs ${debug ? "bg-ink text-white" : "bg-jade text-ink"}`}>
            {debug ? "调试信息已打开" : "调试信息"}
          </button>
          {debug ? (
            <button type="button" onClick={() => setConfirmedOnly((value) => !value)} className={`rounded-full px-3 py-1 text-xs ${confirmedOnly ? "bg-ink text-white" : "bg-jade text-ink"}`}>
              {confirmedOnly ? "只看已确认" : "包含未确认"}
            </button>
          ) : null}
          {mode === "qa" ? (
            <>
              <button type="button" onClick={() => { setConversationId(""); setMessages([]); setEvidenceFor(""); setError(""); }} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">新对话</button>
              <button type="button" disabled={!conversationId || asking} onClick={() => void removeConversation()} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">删除对话</button>
              <button type="button" disabled={asking || conversations.length === 0} onClick={() => void removeAllConversations()} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">清空对话</button>
            </>
          ) : null}
          <button type="submit" disabled={mode === "search" ? phase === "loading" : asking} className="ml-auto rounded-full bg-ink px-4 py-2 text-sm text-white disabled:opacity-60">
            {mode === "search" ? (phase === "loading" ? "检索中" : "检索") : asking ? "回答中" : "提问"}
          </button>
        </div>
      </form>

      {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : null}

      {mode === "search" ? (
        <>
          {phase === "loading" ? <p className="mt-4 text-sm text-pine">正在查询知识库。</p> : null}
          {result ? <p className="mt-4 text-sm text-pine" role="status">{result.message}</p> : null}
          {result && debug ? (
            <p className="mt-2 text-xs text-muted">
              模式 {METHODS[(result.mode as keyof typeof METHODS) || "hybrid"]} · {result.elapsed_ms ?? 0} 毫秒 · 嵌入 {result.diagnostics?.embed_status ?? "—"} · 结构化 {result.diagnostics?.structured_after_filter ?? "—"} · 关键词正文 {result.diagnostics?.keyword_passages ?? "—"} · 向量 {result.diagnostics?.vector_passages ?? "—"}
            </p>
          ) : null}
          <ul className="mt-6 grid gap-3">
            <AnimatePresence initial={false}>
              {(result?.hits ?? []).map((item, index) => {
                const open = openId === item.item_id;
                return (
                  <motion.li
                    layout
                    key={item.item_id}
                    initial={reduce ? false : { opacity: 0, y: 12 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: 0.4, delay: reduce ? 0 : index * 0.04, ease }}
                    className="rounded-[24px] bg-white px-5 py-4"
                  >
                    <button type="button" onClick={() => setOpenId(open ? "" : item.item_id)} className="flex w-full items-start justify-between gap-4 text-left">
                      <span>
                        <span className="text-xs text-pine">{item.merchant_name} · {item.source_kind === "passage" ? "网页正文" : "结构化知识"} · {item.kind_label} · {hostOf(item.source_url)} · 可信度 {item.credibility_score ?? 0} · {item.freshness_status || "时效未知"} · {item.updated_at.slice(0, 16).replace("T", " ")}</span>
                        <span className="mt-2 block text-base leading-7 text-ink">{excerpt(item.snippet || item.content, 160)}</span>
                      </span>
                      <span className="shrink-0 text-xs text-muted">{open ? "收起" : "查看"}</span>
                    </button>
                    <AnimatePresence initial={false}>
                      {open ? (
                        <motion.div key="detail" initial={reduce ? false : { height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.35, ease }} className="overflow-hidden">
                          <div className="mt-4 border-t border-line pt-4 text-sm leading-6">
                            <p className="text-xs text-muted">摘要</p>
                            <p className="mt-1 text-ink">{item.snippet || excerpt(item.content, 160)}</p>
                            <p className="mt-3 text-xs text-muted">来源网页</p>
                            <p className="break-all text-ink">{item.source_url || "没有网页来源"}</p>
                            <p className="mt-3 text-xs text-muted">原始摘录</p>
                            <p className="text-pine">{item.evidence}</p>
                            <button
                              type="button"
                              className="mt-3 text-xs text-pine"
                              onClick={() => {
                                getRetrievalHit(item.item_id, item.source_kind || "item")
                                  .then(setExpanded)
                                  .catch((reason: unknown) => setError(reason instanceof Error ? reason.message : "原文没有打开。"));
                              }}
                            >
                              展开原文
                            </button>
                            {expanded && expanded.item_id === item.item_id ? <p className="mt-3 whitespace-pre-wrap text-ink">{expanded.content}</p> : null}
                            {debug ? <p className="mt-3 text-xs text-muted">匹配方式 {METHODS[(item.match_method as keyof typeof METHODS) || "keyword"]} · 匹配词 {item.matched_terms.join("、") || "语义相近"}</p> : null}
                          </div>
                        </motion.div>
                      ) : null}
                    </AnimatePresence>
                  </motion.li>
                );
              })}
            </AnimatePresence>
          </ul>
          {phase === "empty" ? <p className="mt-4 text-sm text-muted">知识库里没有与这个问题对应的条目。</p> : null}
          <section className="mt-10">
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-lg font-semibold text-ink">检索记录</h2>
              {history.length > 0 ? <button type="button" onClick={() => void removeAllHistory()} className="text-xs text-[#9a5a4a]">清空检索记录</button> : null}
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {history.map((item) => (
                <span key={item.id} className="inline-flex items-center gap-2 rounded-full bg-jade px-3 py-1 text-xs text-ink">
                  <button type="button" onClick={() => run(item.question)}>{item.question} · {item.result_count} 条</button>
                  <button type="button" onClick={() => void removeHistory(item.id)} className="text-[#9a5a4a]" aria-label={`删除检索记录 ${item.question}`}>删除</button>
                </span>
              ))}
            </div>
            {history.length === 0 ? <p className="mt-3 text-sm text-muted">还没有检索记录。</p> : null}
          </section>
        </>
      ) : (
        <div className="mt-6 grid gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
          <aside>
            <h2 className="text-sm font-semibold text-ink">对话</h2>
            <div className="mt-3 grid gap-2">
              {conversations.map((item) => (
                <button key={item.id} type="button" onClick={() => void openConversation(item.id)} className={`rounded-2xl px-3 py-2 text-left text-xs leading-5 ${item.id === conversationId ? "bg-ink text-white" : "bg-white text-ink"}`}>
                  {item.title || "未命名对话"}
                </button>
              ))}
              {conversations.length === 0 ? <p className="text-sm text-muted">还没有对话。</p> : null}
            </div>
          </aside>
          <div className="grid gap-3">
            <AnimatePresence initial={false}>
              {messages.map((item) => (
                <motion.article
                  key={item.id}
                  initial={reduce ? false : { opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.35, ease }}
                  className={item.role === "user" ? "ml-auto max-w-[78%] rounded-[22px] bg-ink px-4 py-3 text-sm leading-6 text-white" : "rounded-[28px] bg-white px-6 py-6"}
                >
                  {item.role === "assistant" ? (
                    <AssistantBody item={item} onOpen={() => setEvidenceFor(item.id)} onDelete={() => void removeOneMessage(item.id)} onRetry={lastUser ? () => void ask(lastUser.content) : undefined} asking={asking} />
                  ) : (
                    <div>
                      <p>{item.content}</p>
                      {!item.id.startsWith("user-") ? <button type="button" onClick={() => void removeOneMessage(item.id)} className="mt-2 text-xs text-white/70">删除这条</button> : null}
                    </div>
                  )}
                </motion.article>
              ))}
            </AnimatePresence>
            {messages.length === 0 ? <p className="text-sm text-muted">从上面的输入开始一段新对话。回答只会依据检索到的知识。</p> : null}
          </div>
        </div>
      )}
      <EvidenceDrawer message={messages.find((item) => item.id === evidenceFor) ?? null} onClose={() => setEvidenceFor("")} />
      <ConfirmDialog
        open={dialog === "conversation"}
        title="删除这段对话"
        body="删除这段对话及其消息、引用记录。商家知识和采集记录不会改变。"
        deleted={["当前对话、消息、引用快照"]}
        kept={["商家知识", "采集记录", "其他对话"]}
        danger
        confirmLabel="删除对话"
        busy={dialogBusy}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          if (!conversationId) return;
          setDialogBusy(true);
          deleteConversation(conversationId)
            .then(() => {
              setConversations((items) => items.filter((item) => item.id !== conversationId));
              setConversationId("");
              setMessages([]);
              setEvidenceFor("");
              setDialog(null);
            })
            .finally(() => setDialogBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog === "conversations"}
        title="清空问答历史"
        body="将删除当前范围的对话、消息和引用记录。商家知识库、采集记录和已经保存的知识不会改变。"
        phrase="确认清空"
        danger
        secondConfirm
        confirmLabel="清空对话"
        busy={dialogBusy}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          setDialogBusy(true);
          clearConversations("确认清空", merchantId || undefined)
            .then(() => {
              setConversations([]);
              setConversationId("");
              setMessages([]);
              setEvidenceFor("");
              setDialog(null);
            })
            .finally(() => setDialogBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog === "message"}
        title="删除这条消息"
        body="只删除这一条消息。如果它是回答，连同引用记录一起删除。商家知识不会改变。"
        confirmLabel="删除消息"
        busy={dialogBusy}
        onCancel={() => { setDialog(null); setPendingMessage(""); }}
        onConfirm={() => {
          const id = pendingMessage;
          setDialogBusy(true);
          deleteMessage(id)
            .then(() => {
              setMessages((items) => items.filter((item) => item.id !== id));
              if (evidenceFor === id) setEvidenceFor("");
              setDialog(null);
              setPendingMessage("");
            })
            .finally(() => setDialogBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog === "history"}
        title="删除检索记录"
        body="只删除这一条检索记录，不删除知识本身。"
        confirmLabel="删除记录"
        busy={dialogBusy}
        onCancel={() => { setDialog(null); setPendingHistory(""); }}
        onConfirm={() => {
          const id = pendingHistory;
          setDialogBusy(true);
          deleteRetrievalHistory(id)
            .then(() => {
              setHistory((items) => items.filter((item) => item.id !== id));
              setDialog(null);
              setPendingHistory("");
            })
            .finally(() => setDialogBusy(false));
        }}
      />
      <ConfirmDialog
        open={dialog === "histories"}
        title="清空检索记录"
        body="将清空检索记录。商家知识、采集记录和对话不会改变。"
        phrase="确认清空"
        danger
        secondConfirm
        confirmLabel="清空检索"
        busy={dialogBusy}
        onCancel={() => setDialog(null)}
        onConfirm={() => {
          setDialogBusy(true);
          clearRetrievalHistory("确认清空", merchantId || undefined)
            .then(() => {
              setHistory([]);
              setDialog(null);
            })
            .finally(() => setDialogBusy(false));
        }}
      />
    </div>
  );
}

function excerpt(text: string, limit = 160) {
  const flat = text.replace(/\s+/g, " ").trim();
  if (flat.length <= limit) return flat;
  return `${flat.slice(0, limit)}…`;
}

function answerState(item: DraftMessage) {
  if (item.streaming) return item.liveStatus === "generating" ? "正在生成回答" : "正在查询知识库";
  if (item.status === "failed") return "回答失败";
  if (item.status === "unconfigured") return "尚未配置模型";
  if (item.status === "no_knowledge" || item.content.includes("当前知识库没有找到可靠资料")) return "证据不足";
  const cited = item.sources.filter((source) => source.cited);
  const mentionsConflict = item.content.includes("冲突") && !item.content.includes("不存在冲突") && !item.content.includes("未发现冲突") && !item.content.includes("无冲突");
  if (mentionsConflict) return "资料存在冲突";
  if (item.content.includes("资料已过期")) return "资料可能过期";
  if (item.content.includes("可信度不足") || item.content.includes("不能当作已核实事实")) return "可信度不足";
  if (item.trust === "unverified" || item.refuse_reason === "bad_citation") return "未能关联证据，不能视为已证实";
  if (cited.some((source) => (source.source_class || "") === "official_site")) return "已引用官网资料";
  return item.status === "completed" ? "已生成回答" : STATUS[item.status as keyof typeof STATUS] ?? item.status;
}

function localMessage(role: "user" | "assistant", content: string): DraftMessage {
  return {
    id: `${role}-${Date.now()}-${Math.random().toString(16).slice(2)}`,
    conversation_id: "",
    role,
    content,
    status: "completed",
    trust: "not_applicable",
    model_name: "",
    error_message: "",
    created_at: new Date().toISOString(),
    sources: [],
  };
}

function AssistantBody({
  item,
  onOpen,
  onDelete,
  onRetry,
  asking,
}: {
  item: DraftMessage;
  onOpen: () => void;
  onDelete: () => void;
  onRetry?: () => void;
  asking: boolean;
}) {
  const cited = item.sources.filter((source) => source.cited).length;
  const canDelete = !item.streaming && !item.id.startsWith("live-");
  return (
    <div>
      <p className="whitespace-pre-wrap text-base leading-8 text-ink">{item.content || (item.streaming ? "" : "还没有生成文字。")}</p>
      <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
        <span className="rounded-full bg-jade px-3 py-1 text-ink">{answerState(item)}</span>
        {!item.streaming && item.sources.length > 0 ? <span className="text-muted">引用 {cited} 条</span> : null}
        {item.model_name ? <span className="text-muted">{item.model_name}</span> : null}
      </div>
      {item.error_message ? <p className="mt-3 text-sm text-[#9a5a4a]">{item.error_message}</p> : null}
      {!item.streaming && item.status === "no_knowledge" ? <p className="mt-3 text-sm text-muted">没有把模型自身的记忆写成商家事实。</p> : null}
      <div className="mt-4 flex flex-wrap gap-2">
        {!item.streaming && item.sources.length > 0 ? (
          <button type="button" onClick={onOpen} className="rounded-full bg-ink px-3 py-1 text-xs text-white">查看依据</button>
        ) : null}
        {item.status === "failed" && onRetry ? (
          <button type="button" disabled={asking} onClick={onRetry} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">重试</button>
        ) : null}
        {canDelete ? (
          <button type="button" onClick={onDelete} className="rounded-full px-3 py-1 text-xs text-[#9a5a4a]">删除这条</button>
        ) : null}
      </div>
    </div>
  );
}

function EvidenceDrawer({ message, onClose }: { message: DraftMessage | null; onClose: () => void }) {
  const reduce = useReducedMotion();
  const [openId, setOpenId] = useState("");
  return (
    <Drawer open={Boolean(message)} title="回答依据" kicker="证据" onClose={onClose}>
      {message ? (
        <div className="grid gap-4">
          <p className="text-sm text-muted">默认只保留摘录入口。展开后可以看到完整原文。</p>
          {message.sources.map((source, index) => {
            const key = `${source.item_id ?? "source"}-${index}`;
            const open = openId === key;
            return (
              <article key={key} className="rounded-2xl bg-jade/60 px-4 py-3">
                <p className="text-xs text-pine">{source.cited ? "本次回答引用" : "检索到，未被引用"} · {source.source_kind === "passage" || source.kind === "passage" ? "网页正文" : "结构化知识"} · {source.kind_label} · 可信度 {source.credibility_score ?? 0} · {source.freshness_status || "时效未知"}</p>
                <p className="mt-2 text-sm text-ink">{source.merchant_name}</p>
                <p className="mt-1 break-all text-xs text-muted">{source.source_url || "没有网页来源"}</p>
                <p className="mt-1 text-xs text-muted">采集/更新 {source.updated_at ? source.updated_at.slice(0, 16).replace("T", " ") : "未知"}</p>
                <p className="mt-2 text-sm text-ink">{source.snippet || excerpt(source.content, 160)}</p>
                <button type="button" onClick={() => setOpenId(open ? "" : key)} className="mt-3 text-xs text-pine">{open ? "收起原文" : "展开原文"}</button>
                <AnimatePresence initial={false}>
                  {open ? (
                    <motion.div initial={reduce ? false : { height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.35, ease }} className="overflow-hidden">
                      <p className="mt-3 whitespace-pre-wrap text-sm leading-6 text-ink">{source.content}</p>
                      <p className="mt-2 text-xs leading-5 text-pine">{source.evidence}</p>
                    </motion.div>
                  ) : null}
                </AnimatePresence>
              </article>
            );
          })}
        </div>
      ) : null}
    </Drawer>
  );
}
