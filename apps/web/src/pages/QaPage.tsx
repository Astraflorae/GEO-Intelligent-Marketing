import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";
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
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Drawer } from "../components/Drawer";
import { ease, qaMotion } from "../motion";
import { useMerchant } from "../store";
import { PageFrame } from "../visual/PageFrame";

type QaDialog = "conversation" | "conversations" | "message" | null;

const STATUS = { completed: "完成", failed: "调用失败", unconfigured: "尚未配置模型", no_knowledge: "知识库没有可靠资料" } as const;

type DraftMessage = ChatMessage & { streaming?: boolean; stopped?: boolean; liveStatus?: string; liveStage?: string };

const STAGE: Record<string, string> = {
  intent: "正在理解问题",
  retrieving: "正在检索知识",
  bge: "正在计算向量",
  db: "正在查询知识库",
  hybrid: "正在融合结果",
  adaptive: "正在整理证据",
  llm: "正在连接模型",
  generating: "正在生成回答",
  citation: "正在核对引用",
  checking: "正在核对引用",
};

export function QaPage() {
  const reduce = useReducedMotion();
  const { merchantId, setMerchantId } = useMerchant();
  const [question, setQuestion] = useState("");
  const [error, setError] = useState("");
  const [provider, setProvider] = useState<ProviderStatus | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState("");
  const [messages, setMessages] = useState<DraftMessage[]>([]);
  const [asking, setAsking] = useState(false);
  const [evidenceFor, setEvidenceFor] = useState("");
  const [dialog, setDialog] = useState<QaDialog>(null);
  const [pendingMessage, setPendingMessage] = useState("");
  const [dialogBusy, setDialogBusy] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    getProvider()
      .then(setProvider)
      .catch(() => setProvider(null));
    listConversations()
      .then(setConversations)
      .catch(() => setConversations([]));
  }, []);

  async function ask(text = question) {
    const asked = text.trim();
    if (!asked || asking) return;
    setQuestion(asked);
    setError("");
    abortRef.current?.abort();
    const abort = new AbortController();
    abortRef.current = abort;
    const waitMs = Math.round(((provider?.timeout_seconds ?? 45) + 15) * 1000);
    const timeout = window.setTimeout(() => abort.abort(), waitMs);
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
      await askQuestion(
        activeId,
        { question: asked },
        (event) => {
          if (event.event === "sources") {
            setMessages((items) => items.map((item) => (item.id === placeholderId ? { ...item, sources: event.sources.map((source) => ({ ...source, cited: false })) } : item)));
          }
          if (event.event === "status") {
            setMessages((items) =>
              items.map((item) =>
                item.id === placeholderId
                  ? { ...item, liveStatus: event.status, liveStage: event.stage, model_name: event.model_name || item.model_name, timings: event.timings ?? item.timings }
                  : item,
              ),
            );
          }
          if (event.event === "token") {
            setMessages((items) =>
              items.map((item) => (item.id === placeholderId ? { ...item, content: item.content + event.text, liveStatus: "generating", liveStage: "generating" } : item)),
            );
          }
          if (event.event === "error") {
            setError(event.message);
          }
          if (event.event === "done") {
            setMessages((items) => items.map((item) => (item.id === placeholderId ? { ...event.message, streaming: false } : item)));
          }
        },
        abort.signal,
      );
      const saved = await getConversation(activeId);
      setMessages(saved.messages ?? []);
      setConversations(await listConversations());
    } catch (reason: unknown) {
      const aborted = reason instanceof DOMException && reason.name === "AbortError";
      const message = aborted ? "已停止生成。" : reason instanceof Error ? reason.message : "问答没有完成。";
      setError(message);
      setMessages((items) =>
        items.map((item) =>
          item.id === placeholderId
            ? { ...item, streaming: false, stopped: aborted, status: "failed", error_message: aborted ? "" : message }
            : item,
        ),
      );
    } finally {
      window.clearTimeout(timeout);
      if (abortRef.current === abort) abortRef.current = null;
      setAsking(false);
    }
  }

  const lastUser = [...messages].reverse().find((item) => item.role === "user");

  return (
    <motion.div variants={qaMotion} initial="hidden" animate="show">
      <PageFrame
        kicker="ASSISTANT"
        title="智能问答"
        lede="先查商家资料，再回答问题。可继续追问，展开来源核对原文。关联到资料后，仍需逐项核实回答是否准确。"
      >
      {provider && !provider.configured ? (
        <p className="mt-4 rounded-[20px] bg-jade px-4 py-3 text-sm leading-6 text-ink">尚未配置问答模型。仍可核对部分商家资料原文、查看资料冲突。需要模型生成的回答，请先联系管理员完成配置。</p>
      ) : null}
      {provider?.configured ? <p className="mt-4 text-sm text-pine">当前模型 {provider.model_name}</p> : null}

      <form
        className="jade-glass mt-8 p-4"
        onSubmit={(event) => {
          event.preventDefault();
          void ask();
        }}
      >
        <input
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          placeholder="继续追问，或换一个关于商家的问题"
          className="w-full bg-transparent px-2 py-3 text-lg text-ink outline-none"
        />
        <div className="mt-2 flex flex-wrap items-center gap-3 border-t border-line pt-3">
          <button type="button" onClick={() => { setConversationId(""); setMessages([]); setEvidenceFor(""); setError(""); }} className="rounded-full bg-jade px-3 py-1 text-xs text-ink">新对话</button>
          <button type="button" disabled={!conversationId || asking} onClick={() => setDialog("conversation")} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">删除对话</button>
          <button type="button" disabled={asking || conversations.length === 0} onClick={() => setDialog("conversations")} className="rounded-full bg-jade px-3 py-1 text-xs text-ink disabled:opacity-50">清空对话</button>
          {asking ? (
            <button
              type="button"
              onClick={(event) => {
                // An abort can turn this same DOM node back into a submit button during the click.
                event.preventDefault();
                abortRef.current?.abort();
              }}
              className="ml-auto rounded-full bg-jade px-4 py-2 text-sm text-ink"
            >
              停止
            </button>
          ) : (
            <button type="submit" className="ml-auto rounded-full bg-ink px-4 py-2 text-sm text-white">
              提问
            </button>
          )}
        </div>
      </form>
      {error ? <p className="mt-3 text-sm text-[#9a5a4a]">{error}</p> : null}

      <div className="mt-6 grid gap-6 lg:grid-cols-[220px_minmax(0,1fr)]">
        <aside>
          <h2 className="text-sm font-semibold text-ink">对话</h2>
          <div className="mt-3 grid gap-2">
            {conversations.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setError("");
                  getConversation(item.id).then((row) => {
                    setConversationId(row.id);
                    setMerchantId(row.merchant_id ?? "");
                    setMessages(row.messages ?? []);
                    setEvidenceFor("");
                  });
                }}
                className={`rounded-2xl px-3 py-2 text-left text-xs leading-5 ${item.id === conversationId ? "bg-ink text-white" : "bg-white text-ink"}`}
              >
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
                className={item.role === "user" ? "ml-auto max-w-[78%] rounded-[22px] bg-ink px-4 py-3 text-sm leading-6 text-white" : "qa-ink jade-glass px-6 py-6"}
              >
                {item.role === "assistant" ? (
                  <AssistantBody item={item} onOpen={() => setEvidenceFor(item.id)} onDelete={() => { setPendingMessage(item.id); setDialog("message"); }} onRetry={lastUser ? () => void ask(lastUser.content) : undefined} asking={asking} />
                ) : (
                  <div>
                    <p>{item.content}</p>
                    {!item.id.startsWith("user-") ? <button type="button" onClick={() => { setPendingMessage(item.id); setDialog("message"); }} className="mt-2 text-xs text-white/70">删除这条</button> : null}
                  </div>
                )}
              </motion.article>
            ))}
          </AnimatePresence>
          {messages.length === 0 ? <p className="text-sm text-muted">从上面的输入开始一段新对话。同一对话里可以直接追问。</p> : null}
        </div>
      </div>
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
      </PageFrame>
    </motion.div>
  );
}

function unwrapJsonAnswer(text: string) {
  const trimmed = text.trim();
  if (!trimmed.startsWith("{") || !trimmed.includes('"answer"')) return trimmed;
  const match = trimmed.match(/"answer"\s*:\s*"((?:\\.|[^"\\])*)/);
  if (!match) return "回答不完整，没有展示原始 JSON。";
  return match[1].replace(/\\n/g, "\n").replace(/\\"/g, '"').replace(/\\\\/g, "\\");
}

// Stored answers can have a multiline footer followed by warnings added by the API.
// Keep the warnings but never re-display IDs, copied prompts or streamed fragments.
function footerWarnings(footer: string) {
  const warnings = footer.split(/\r?\n/).slice(1).filter((line) =>
    /^(?:这些资料可信度不足|资料已过期|这些资料存在冲突|（回答因长度限制被截断)/.test(line.trimStart()),
  );
  return warnings.length ? "\n" + warnings.join("\n") : "";
}

function displayAnswer(item: DraftMessage) {
  let text = unwrapJsonAnswer(item.content)
    .replace(/(?:^|(?<=[。！？!?；;]))[ \t]*(?:cited|引用条目)\s*[:：][\s\S]*/im, footerWarnings)
    .replace(/(?<!\w)CITED\s*[:：][\s\S]*/, footerWarnings)
    .trim();
  if (item.streaming || item.id.startsWith("live-")) {
    // Suppress ambiguous suffixes only while incomplete. "Type C" must survive done.
    text = text
      .replace(/(?<![^\n\r。！？!?；;])[ \t]*(?:C|CI|CIT|CITE|CITED|引|引用|引用条|引用条目)$/i, "")
      .replace(/(?<!\w)(?:C|CI|CIT|CITE|CITED)$/, "")
      .trimEnd();
  }
  const insufficient = !item.streaming && (item.status === "no_knowledge" || item.refuse_reason === "no_knowledge" ||
    /(?:^|[\n。])\s*(?:当前知识库)?没有找到可靠资料(?:[。.!！]|$)/.test(text));
  const historicalSources = insufficient && item.sources.some((source) => source.cited);
  return { text, insufficient, historicalSources };
}

function MarkdownBody({ text }: { text: string }) {
  const blocks = text.split(/\n{2,}/);
  return (
    <div className="space-y-3">
      {blocks.map((block, index) => {
        const rows = block.split("\n").map((line) => line.trimEnd());
        if (rows.every((line) => line.includes("|") && line.split("|").length >= 3)) {
          return (
            <table key={index} className="w-full border-collapse text-sm">
              <tbody>
                {rows.filter((line) => !/^\|?\s*-{2,}/.test(line)).map((line) => (
                  <tr key={line}>
                    {line.split("|").filter((cell, cellIndex, all) => !(cellIndex === 0 && cell.trim() === "") && !(cellIndex === all.length - 1 && cell.trim() === "")).map((cell) => (
                      <td key={cell} className="border-b border-line py-1 pr-3">{cell.trim()}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          );
        }
        if (rows.every((line) => /^[-*•]\s+/.test(line) || /^\d+[.)、]\s+/.test(line))) {
          return (
            <ul key={index} className="list-disc space-y-1 pl-5">
              {rows.map((line) => (
                <li key={line}>{line.replace(/^[-*•]\s+/, "").replace(/^\d+[.)、]\s+/, "")}</li>
              ))}
            </ul>
          );
        }
        return <p key={index} className="whitespace-pre-wrap">{block}</p>;
      })}
    </div>
  );
}

function excerpt(text: string, limit = 160) {
  const flat = text.replace(/\s+/g, " ").trim();
  if (flat.length <= limit) return flat;
  return `${flat.slice(0, limit)}…`;
}

function answerState(item: DraftMessage, insufficient: boolean) {
  if (item.stopped) return "已停止生成";
  if (item.streaming) return STAGE[item.liveStage || ""] || STAGE[item.liveStatus || ""] || "正在查询知识库";
  if (item.status === "failed") return "回答失败";
  if (item.status === "unconfigured") return "尚未配置模型";
  if (item.refuse_reason === "partial_dietary_evidence") return "仅有配料线索";
  if (item.refuse_reason === "conflicting_evidence" || item.refuse_reason === "conflicting_scoped_evidence") return "资料存在冲突";
  if (item.refuse_reason === "insufficient_scoped_evidence") return "核对条件不足";
  if (insufficient) return "证据不足";
  if (item.refuse_reason === "bad_citation") return "引用未通过核对";
  const cited = item.sources.filter((source) => source.cited);
  if (item.refuse_reason === "stale_only" || cited.some((source) => source.freshness_status === "stale")) return "资料可能过期";
  if (item.trust === "unverified") return "依据待核实";
  if ((item.timings?.rule_evidence_hits ?? 0) > 0) return "已核对原文";
  if (cited.some((source) => (source.source_class || "") === "official_site")) return "已关联官网资料";
  if (cited.length > 0) return "已关联资料";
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
  const { text, insufficient, historicalSources } = displayAnswer(item);
  const cited = item.sources.filter((source) => source.cited).length;
  const canDelete = !item.streaming && !item.id.startsWith("live-");
  return (
    <div>
      <div className="text-base leading-8 text-ink">
        {text ? <MarkdownBody text={text} /> : item.streaming ? null : <p>还没有生成文字。</p>}
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
        <span className="rounded-full bg-jade px-3 py-1 text-ink">{answerState(item, insufficient)}</span>
        {item.streaming ? <span className="text-muted">引用尚未核对</span> : historicalSources ? (
          <span className="text-muted">历史来源 {item.sources.length} 条，仅供查阅</span>
        ) : item.sources.length > 0 ? <span className="text-muted">候选 {item.sources.length} 条{item.timings?.llm_prompt_hits !== undefined ? `，送入模型 ${item.timings.llm_prompt_hits} 条` : ""}，关联 {cited} 条</span> : null}
        {item.timings && Object.keys(item.timings).length > 0 ? (
          <span className="text-muted">
            {[
              ["intent_ms", "意图"],
              ["bge_ms", "向量"],
              ["db_ms", "库"],
              ["hybrid_ms", "融合"],
              ["adaptive_ms", "证据"],
              ["llm_ttfb_ms", "首字"],
              ["llm_gen_ms", "生成"],
              ["parse_ms", "解析"],
              ["citation_ms", "引用"],
            ]
              .filter(([key]) => item.timings && item.timings[key] != null)
              .map(([key, label]) => `${label} ${item.timings?.[key] ?? 0}ms`)
              .join(" · ")}
          </span>
        ) : null}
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
  const historicalSources = message && displayAnswer(message).historicalSources;
  return (
    <Drawer open={Boolean(message)} title="回答依据" kicker="证据" onClose={onClose}>
      {message ? (
        <div className="grid gap-4">
          <p className="text-sm text-muted">展开可查看检索原文。系统根据资料编号或摘录匹配关联来源，无法据此确认每条结论都得到支持。</p>
          {message.sources.map((source, index) => {
            const key = `${source.item_id ?? "source"}-${index}`;
            const open = openId === key;
            return (
              <article key={key} className="rounded-2xl bg-jade/60 px-4 py-3">
                <p className="text-xs text-pine">{historicalSources ? "历史来源，未核实" : source.cited ? "回答关联" : "检索到，未关联"} · {source.source_kind === "passage" || source.kind === "passage" ? "网页正文" : "结构化知识"} · {source.kind_label} · 可信度 {source.credibility_score ?? 0}</p>
                <p className="mt-2 text-sm text-ink">{source.merchant_name}</p>
                <p className="mt-1 break-all text-xs text-muted">{source.source_url || "没有网页来源"}</p>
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
