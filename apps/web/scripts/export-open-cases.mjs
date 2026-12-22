/** Build one self-contained, read-only snapshot without touching dist or running the app. */
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import { build, normalizePath } from "vite";

const web = fileURLToPath(new URL("../", import.meta.url));
const repo = path.resolve(web, "../..");
const api = path.join(repo, "apps/api");
const output = path.join(repo, ".local/goal/demo/见引-五例同题对照.html");
const python = path.join(api, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const hash = (value, format = "hex") => createHash("sha256").update(value).digest(format);
const requireOK = (ok, reason) => { if (!ok) throw new Error(reason); };
const check = process.argv[2] === "--check";
requireOK(process.argv.length === (check ? 3 : 2), "Usage: node apps/web/scripts/export-open-cases.mjs [--check]");

function runPython(args, input) {
  const result = spawnSync(python, ["-I", "-B", "-X", "utf8", ...args], {
    cwd: api, input, encoding: "utf8", windowsHide: true, maxBuffer: 4_000_000, timeout: 180_000,
  });
  if (result.error) throw result.error;
  requireOK(result.status === 0, result.stderr || "Python validation failed");
  return result.stdout.trim();
}

// answers() invokes case_questions.verify and checks the fixed run and corpus hashes.
// Reconcile each precomputed replay with the *same* verified prompt job.
const snapshot = JSON.parse(runPython(["-c", String.raw`
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from app.research import cases as api, case_questions as qa
from app.research.bm25 import Page

rows = api.cases()
plan = qa.plan()
qa.require(len(rows) == 5 and qa.digest([r.model_dump(exclude_unset=True) for r in rows]) == plan["corpus_hash"],
           "unverified summaries")
jobs = {(j["case_id"],j["kind"],j["arm"]): j for j in plan["jobs"]}
payload = {"cases":[], "rankings":{}, "answers":{}, "corpus":plan["corpus_hash"], "run":api.RUN_HASH}
for r in rows:
    result = api.answers(r.id)
    qa.require(result["run_hash"] == api.RUN_HASH and [q["kind"] for q in result["questions"]] ==
               ["original","paraphrase"], "unexpected answer set")
    for q in result["questions"]:
        qa.require(q.get("order", {}).get("cells"), "missing verified order comparison")
        expected = [arm for arm in qa.ARMS if (r.id, q["kind"], arm) in jobs]
        qa.require([a["arm"] for a in q["records"]] == expected, "incomplete comparison")
        for a in q["records"]:
            job = jobs[r.id, q["kind"], a["arm"]]
            qa.require(job["prompt_hash"] == a["prompt_hash"] and job["question"] == q["question"],
                       "wrong prompt")
            a["usage"] = {k:a["usage"][k] for k in ("input_tokens","output_tokens","latency_ms")}
    payload["cases"].append(r.model_dump())
    payload["answers"][r.id] = result
    payload["rankings"][r.id] = {}
    for version, arm in (("original","before"),("candidate","after")):
        replay = api.replay(r.id, api.ReplayIn(version=version))
        job = jobs[r.id,"original",arm]
        page = Page(r.id, "https://summaries.test/" + r.id, getattr(r, version))
        qa.require(replay["page_hash"] == page.version_hash and
                   replay["index_hash"] == job["text_index"] == job["order_index"], "ranking drift")
        qa.require(replay["rank"] == next((i for i, s in enumerate(job["inputs"], 1)
                   if s["id"] == r.id), None), "rank and source position differ")
        payload["rankings"][r.id][version] = replay
print(json.dumps(payload, allow_nan=False, ensure_ascii=False, separators=(",",":")))
`]));

const dataModule = `
const data = ${JSON.stringify(snapshot).replaceAll("<", "\\u003c")};
function read(value, signal) {
  signal.throwIfAborted();
  if (!value) throw new Error("离线记录缺失");
  return structuredClone(value);
}
export async function getCases(signal) { return { cases: read(data.cases, signal) }; }
export async function replayCase(id, version, signal) { return read(data.rankings[id]?.[version], signal); }
export async function getCaseAnswers(item, signal) { return read(data.answers[item.id], signal); }
`;
const entry = "virtual:case-viewer";
const adapter = "\0public-snapshot";
const component = normalizePath(path.join(web, "src/components/CaseReplay.tsx"));
const answers = normalizePath(path.join(web, "src/components/CaseAnswers.tsx"));
const stylesheet = normalizePath(path.join(web, "src/index.css"));
const labels = {
  "公开资料复测": "公开案例回放",
  "本次复测未完成，结果没有更新。请重试。": "未能读取快照，请重新打开文件。",
  "正在复测…": "正在读取…",
  "运行前后复测": "查看排名与回答",
  "撤销副本并复测": "撤销演示，回看原版排名",
  "仅切换本地检索文本，不修改或发布网站。": "回放预计算的 BM25 排名和本地模型回答。",
  "已切回原版，页面哈希、索引哈希和排名与首次复测一致。": "已回放原版记录。撤销仅展示保存的原版排名，不会重新检索。",
  "已重新检索原版，结果与首次复测不一致，请核对页面和检索范围。": "两份原版记录不一致，请核对快照。",
  "撤销后排名": "撤销后排名（回放）",
};

function replaceLabel(text, from, to) {
  requireOK(text.split(from).length === 2, "Component wording changed. Review the offline labels.");
  return text.replace(from, to);
}

// Keep the production components, but remove outbound navigation and avoid
// wording that implies a fresh retrieval. Preserve inspectable attribution URLs.
function offlineComponents() {
  return {
    name: "five-public-cases", enforce: "pre",
    resolveId(id, importer) {
      if (id === entry) return "\0" + entry;
      if (id === "../api/caseReplay" && [component, answers].includes(normalizePath(importer ?? ""))) {
        return adapter;
      }
    },
    load(id) {
      if (id === adapter) return dataModule;
      if (id === "\0" + entry) return `
        import { createElement } from "react";
        import { createRoot } from "react-dom/client";
        import { CaseReplay } from "/src/components/CaseReplay.tsx";
        import "/src/index.css";
        createRoot(document.getElementById("reader")).render(createElement(CaseReplay));
      `;
    },
    transform(text, id) {
      const file = normalizePath(id);
      if (file === stylesheet) {
        // Keep the single-file stylesheet limited to the two embedded components.
        const replay = replaceLabel(text, '@source "./**/*.{tsx,ts}";', '@source "./components/CaseReplay.tsx";');
        return replaceLabel(replay, '@source "../index.html";', '@source "./components/CaseAnswers.tsx";');
      }
      if (file !== component && file !== answers) return;
      const changes = file === component ? labels : { "新问法会重新排序。": "下方展示新问法当时的排序。" };
      for (const [from, to] of Object.entries(changes)) text = replaceLabel(text, from, to);
      const link = /<a className="[^"]+" href=(\{[^{}]+\}|"[^"]+") target="_blank" rel="noreferrer">([^<]+)<\/a>/g;
      requireOK([...text.matchAll(link)].length === 2, "Review changed attribution markup.");
      return text.replace(link, '<SourceAddress address=$1>$2</SourceAddress>') + `
        function SourceAddress({ address, children }) {
          const [visible, toggle] = useState(false);
          return <span><button type="button" className="source-address" aria-expanded={visible}
            onClick={() => toggle(!visible)}>{children}</button>
            {visible && <code className="source-url">{address}</code>}
          </span>;
        }
      `;
    },
  };
}

const built = await build({
  root: web, configFile: false, envDir: false, publicDir: false, logLevel: "warn",
  plugins: [offlineComponents(), tailwindcss()],
  build: {
    write: false, emptyOutDir: false, copyPublicDir: false, sourcemap: false, modulePreload: false,
    cssCodeSplit: false, target: "es2022",
    rolldownOptions: { input: entry, output: { format: "iife", codeSplitting: false } },
  },
});
const chunks = built.output.filter(x => x.type === "chunk");
const styles = built.output.filter(x => x.type === "asset" && x.fileName.endsWith(".css"));
requireOK(chunks.length === 1 && styles.length === 1 && built.output.length === 2, "Expected one script and stylesheet");
const bundle = chunks[0];
requireOK(!bundle.imports.length && !bundle.dynamicImports.length, "Unexpected external dependency");
const modules = Object.keys(bundle.modules).map(normalizePath);
for (const id of [component, answers, adapter]) requireOK(modules.includes(id), "Missing required component");
for (const id of modules) {
  if (id.startsWith(normalizePath(web) + "src/")) {
    requireOK([component, answers, stylesheet].includes(id), "Unexpected application module");
  }
}
const js = bundle.code.replaceAll("\r\n", "\n");
requireOK(!/<\/script|\/api\/|localhost:|127\.0\.0\.1|[A-Z]:[\\/](Users|GEO-)/i.test(js), "Unexpected bundle content");
const css = String(styles[0].source).replaceAll("\r\n", "\n") + `
html,body{height:auto}
body{background:radial-gradient(ellipse at top right,#dae5d7,transparent 42rem),#f4f0e6;color:#20392d}
main{max-width:1160px;margin:auto;padding:24px 28px 42px}
.mast,.identity,.snapshot{display:flex;align-items:center}
.mast{justify-content:space-between;gap:12px;padding-bottom:16px;border-bottom:1px solid #365c4433}
.identity{gap:10px;font-weight:650;letter-spacing:.04em}
.identity svg{width:34px;height:34px}
.identity small{font-size:13px;font-weight:500;border-left:1px solid #38534450;padding-left:10px}
.snapshot{gap:8px;font-weight:600;color:#294f39;font-size:13px}
.snapshot:before{content:"";width:7px;height:7px;border-radius:50%;background:#3d7956}
.intro{margin:26px 0 21px}
.intro h1{font:650 clamp(24px,3vw,37px)/1.35 var(--font-display);letter-spacing:.02em}
.intro p,.end{font-size:14px;line-height:1.8;color:#405c4d}
.intro p{margin-top:9px}
button,select,summary{cursor:pointer}
button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #977027;outline-offset:3px}
.source-address{font:inherit;text-decoration:underline;text-underline-offset:3px}
.source-url{display:block;user-select:all;overflow-wrap:anywhere;background:#fffdf8;margin:6px 0;padding:5px 8px}
.end{margin:25px 0 0;padding-top:15px;border-top:1px solid #365c4433;font-size:12px;overflow-wrap:anywhere}
.end details{margin-top:8px}
.end pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:11px}
@media(max-width:640px){main{padding:15px 13px 26px}.intro{margin:19px 0 16px}.intro p{font-size:13px}.identity{gap:8px}.identity small{padding-left:8px}.mast{padding-bottom:12px}}
`;
requireOK(!/<\/style|@import|url\(/i.test(css) && css.includes(".jade-glass-report"), "Unexpected stylesheet");
const policy = `default-src 'none'; script-src 'sha256-${hash(js, "base64")}'; style-src 'sha256-${hash(css, "base64")}'; connect-src 'none'; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'`;
const notices = await Promise.all(["react", "react-dom", "scheduler", "tailwindcss"].map(async name => {
  const file = await readFile(path.join(web, "node_modules", name, "LICENSE"), "utf8");
  return name + "\n" + file.replaceAll("\r\n", "\n").replaceAll("&","&amp;").replaceAll("<","&lt;");
}));
const html = `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${policy}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>见引 · 五例实测</title><style>${css}</style></head><body>
<main>
<header class="mast">
<div class="identity"><svg viewBox="0 0 38 38" aria-hidden="true">
<rect width="38" height="38" rx="12" fill="#244e37"/>
<path d="M10 23V12h13m-8 15h12V15M12 26l11-11" fill="none" stroke="#f9f3e7" stroke-width="2.3" stroke-linecap="round"/>
<circle cx="24" cy="14" r="3.5" fill="#dec78d"/></svg>见引<small>五例实测</small></div>
<span class="snapshot">离线快照</span></header>
<section class="intro"><h1>改写摘要后，模型会怎么回答？</h1>
<p>选一个案例，查看预先计算的 BM25 排名和本地模型回答。点角标核对原句。撤销只回放原版排名，不改网站或资料。</p></section>
<div id="reader"><noscript>请在允许本地 JavaScript 的现代浏览器中打开此文件。</noscript></div>
<footer class="end">本页使用历史公开资料的中文摘要，保留原始署名与许可。点来源或许可名称可展开网址，页面不会联网。
<details><summary>查看数据版本</summary><p>摘要清单 SHA-256 · <code>${snapshot.corpus}</code></p>
<p>回答记录 SHA-256 · <code>${snapshot.run}</code></p></details>
<details><summary>开源组件许可</summary><pre>${notices.join("\n\n")}</pre></details>
</footer></main>
<script>${js}</script></body></html>
`;
const bytes = Buffer.from(html);
if (check) {
  requireOK(bytes.equals(await readFile(output)), "Existing file differs from a fresh in-memory export");
  console.log(runPython([path.join(web, "scripts/check-open-cases.py"), output], JSON.stringify(snapshot)));
} else {
  await mkdir(path.dirname(output), { recursive: true });
  await writeFile(output, bytes);
}
console.log(JSON.stringify({ name: path.basename(output), bytes: bytes.length, sha256: hash(bytes), run: snapshot.run }));
