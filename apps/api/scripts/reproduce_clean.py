"""Windows CPython 3.14 x64 offline clean installation, build and browser smoke.

The allowlist and wheel digests are deliberately local to this verifier.
Run with py -3.14 -I apps/api/scripts/reproduce_clean.py from the repository.
No environment export, project virtualenv, user database or installed node_modules.
"""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "apps/api": "alembic.ini requirements.txt",
    "apps/api/alembic": "env.py script.py.mako",
    "apps/api/alembic/versions": (
        "202611240001_merchants_and_competitors.py 202611240002_monitoring_tasks.py "
        "202611240003_diagnosis_reports.py 202611240004_diagnosis_extract_mode.py "
        "202611240005_knowledge_library.py 202611240006_retrieval.py 202611240007_qa_conversations.py "
        "202611240008_crawl_redirect_chain.py 202611240009_page_passages.py "
        "202611250010_knowledge_intelligence.py 202611250011_passage_ocr.py "
        "202611250012_section_hierarchy.py 202611250013_monitor_v7.py 202611250014_monitor_batch_cost.py "
        "202611250015_monitor_v71_qwen.py 202611250016_monitor_run_http_errors.py "
        "202611250017_monitor_batch_concurrency.py 202611260018_monitor_v72_doubao.py "
        "202611260019_crawl_job_progress.py 202611270020_degeo_v80.py 202612010021_degeo_jobs_tasks.py "
        "202612140022_question_bank.py 202612140023_history_links.py 202612140024_monitor_confirmations.py "
        "202612190025_claim_reviews.py"
    ),
    "apps/api/app": (
        "__init__.py adapters.py config.py db.py http_errors.py main.py merchants.py models.py "
        "monitoring.py schemas.py"
    ),
    "apps/api/app/degeo": (
        "__init__.py actions.py booking_calendar.py call_window.py day_hours.py diagnose.py dining_details.py evidence.py facts.py features.py intent.py jobs.py judge.py "
        "labels.py planner.py preview.py preview_sources.py product_scope.py replay_export.py report.py requirements.py retrieve.py routes.py scenes.py similarity.py "
        "tasks.py tools.py traces.py"
    ),
    "apps/api/app/degeo/experiments": (
        "__init__.py baselines.py fixtures.py metrics.py runner.py synthetic.py"
    ),
    "apps/api/app/degeo/experiments/data": "labeled.json",
    "apps/api/app/diagnosis": (
        "NOTICE __init__.py advise.py checks.py evaluate.py extract.py fetch.py render.py routes.py "
        "rules.py score.py service.py"
    ),
    "apps/api/app/knowledge": (
        "__init__.py concurrency.py conflicts.py credibility.py discover.py display.py domains.py "
        "extract_info.py freshness.py graph_org.py limits.py ocr.py passages.py reserved.py routes.py "
        "service.py source_class.py warranty.py"
    ),
    "apps/api/app/llm": "__init__.py base.py deepseek.py mock.py openai.py openai_compat.py qwen.py",
    "apps/api/app/monitor": (
        "__init__.py adapters.py admission.py ark.py bank.py catalog.py claims.py comparability.py confirmation.py "
        "cost.py dashscope.py errors.py evals.py execution_scope.py extract.py extract_v71.py fake_adapter.py "
        "history_inspect.py history_links.py history_routes.py limits.py metrics.py questions.py routes.py "
        "paired.py paired_mentions.py paired_stats.py scheduler.py service.py"
    ),
    "apps/api/app/qa": "__init__.py adapter.py booking_window.py delivery_fee.py device_capabilities.py grounding.py implicit_mouse.py meal_services.py order_schedule.py package_details.py pairing.py part_warranty.py routes.py scope_support.py scoped_facts.py service.py",
    "apps/api/app/research": (
        "bm25.py case_questions.py cases.py copy_intake.py copy_retest.py dataset.py manifest.py patches.py review.py scoped_copy.py "
        "case_order.py case_order_api.py case_order_report.py case_order_reading.py evaluation_io.py"
    ),
    "apps/api/app/retrieval": (
        "__init__.py adapt.py device_scope.py diagnostics.py dietary.py dining_scope.py embedder.py evidence_builder.py hybrid.py query_processor.py "
        "ranker.py retriever.py routes.py routing.py service.py"
    ),
    "apps/api/scripts": "isolated_check.py smoke_web.py smoke_onboarding.py paired_practice.py preview_practice.py demo_web.py",
    "apps/web": (
        "index.html package-lock.json package.json tsconfig.app.json tsconfig.json tsconfig.node.json "
        "vite.config.ts"
    ),
    "apps/web/public": "favicon.svg icons.svg",
    "apps/web/src": (
        "App.css App.tsx index.css main.tsx merchant.ts metrics.ts motion.ts onboarding.ts store.ts StoreProvider.tsx"
    ),
    "apps/web/src/api": (
        "caseReplay.ts claims.ts copyReview.ts degeo.ts diagnosis.ts http.ts knowledge.ts merchants.ts monitorConfirm.ts "
        "monitoring.ts paired.ts qa.ts retrieval.ts"
    ),
    "apps/web/src/assets": "hero.png react.svg vite.svg",
    "apps/web/src/components": (
        "AppShell.tsx BrandMark.tsx CaseAnswers.tsx CaseReplay.tsx ComparePanel.tsx ConfirmDialog.tsx "
        "CopyIntake.tsx CopyRetest.tsx CopyReview.tsx CountUp.tsx "
        "ClaimReview.tsx Drawer.tsx EmptyState.tsx EvalKindsPanel.tsx GeoProgress.tsx HighlightAnswer.tsx "
        "HistoryLinkPanel.tsx JadeChart.tsx MerchantSelect.tsx MetricExplain.tsx MonitorBatchControls.tsx "
        "MonitorChartsPanel.tsx MonitorConfirmPanel.tsx MonitorExecution.tsx MonitorHistoryReviewPanel.tsx "
        "MonitorRunPanel.tsx Onboarding.tsx PairedReview.tsx ScoreRing.tsx TrendChart.tsx WaveField.tsx"
    ),
    "apps/web/src/data": "home.ts",
    "apps/web/src/degeo": (
        "EvidencePreview.tsx MerchantAnalysis.tsx PreviewPicker.tsx Report.tsx Research.tsx TaskBoard.tsx copy.ts intake.ts optimize.css ui.tsx "
        "useResource.ts"
    ),
    "apps/web/src/help": "topics.ts",
    "apps/web/src/monitor": "display.ts",
    "apps/web/src/pages": (
        "AnalyticsPage.tsx DashboardPage.tsx DiagnosisPage.tsx EvaluationPage.tsx HelpPage.tsx "
        "KnowledgePage.tsx MerchantsPage.tsx MonitorDebugPage.tsx MonitorHistoryPage.tsx MonitorTasks.tsx "
        "MonitorTasksPage.tsx MonitorWizardPage.tsx MonitorsPage.tsx OptimizePage.tsx QaPage.tsx "
        "RetrievalPage.tsx"
    ),
    "apps/web/src/visual": (
        "ArtPlayground.tsx CrawlGraph.tsx DataFlow.tsx InkStage.tsx Landscape.tsx MagnetCard.tsx "
        "MistGL.tsx PageFrame.tsx VisualProvider.tsx visualContext.ts icons.tsx prefs.ts"
    ),
    "apps/web/src/visual/kg": (
        "KnowledgeGraph.tsx buildGraph.ts buildMind.ts draw2d.ts forceSim.ts layoutMind.ts types.ts "
        "view3d.ts"
    ),
    "research/datasets/open_examples_v1": (
        "README.md case_answers.json cases.json protocol.md order_protocol.md order_reading.md"
    ),
    "research/datasets/open_examples_v1/order": "mixed.json uniform.json reader-a.json reader-b.json summary.json",
    "research/fixtures/bm25": "documents.jsonl queries_dev.jsonl",
    "research/fixtures/patches": "cases.json",
    "research/fixtures": "scoped_copies.json",
}

# Exact cached distributions observed on the Windows development machine.
# This is a reproducibility lock, not independent validation of package provenance.
WHEEL_LOCK = """
alembic-1.20.1-py3-none-any.whl 9970712cfb81ea26c8658d378aaa5b8f6ff9146e5bb111d70497c164016cf598
annotated_doc-0.0.7-py3-none-any.whl 6bc31bbbec6dfaaedc1676dbc11dbda96fe22a2b5c400e9ebad113fec44a9dc6
annotated_types-0.8.0-py3-none-any.whl f072f4d804ea359e4eaf198b1af7a8b0943881a87f31bb764f8bf219bb9419e0
anyio-4.16.0-py3-none-any.whl c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026
certifi-2026.11.20-py3-none-any.whl 7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f
charset_normalizer-3.5.3-cp314-cp314-win_amd64.whl b66a0e045cf859d7418f26a554509b65f21ebb6d90a95152460781939e8264f4
click-8.5.1-py3-none-any.whl 8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37
colorama-0.4.6-py3-none-any.whl 4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6
fastapi-0.165.0-py3-none-any.whl 896f48462042bb4f162147eb8fac7e858753dc1f486765709baf105d70e4fc5b
fastembed-0.9.1-py3-none-any.whl 95042ac7f685bda6697861066d49f8b119fbde8b75ed5162bbb7e84e2dad0e1d
filelock-4.3.1-py3-none-any.whl 79e43df8e9fe509cd83a3899a7c186c8077cbbe4d200a1ed3705c2f3bb6bc487
flatbuffers-25.12.19-py3-none-any.whl 7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4
fsspec-2026.9.0-py3-none-any.whl 8dd6e646e99ea382bd85f97a45e6b526a442d79423a7dc673f1e2756d05fcb5f
greenlet-3.5.6-cp314-cp314-win_amd64.whl f8f0bd690e1a41294ac87905e8121c81a3761ec2583c768f13467428606c8c7a
h11-0.16.0-py3-none-any.whl 63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86
hf_xet-1.8.0-cp38-abi3-win_amd64.whl 92188598dedc1e1f5609bd718d4db8687a6c89915553912571e2f587892eecec
httpcore-1.0.9-py3-none-any.whl 2d400746a40668fc9dec9810239072b40b4484b640a8c38fd654a024c7a1bf55
httpx-0.28.1-py3-none-any.whl d909fcccc110f8c7faf814ca82a9a4d816bc5a6dbfea25d6591d6985b8ba59ad
huggingface_hub-1.33.0-py3-none-any.whl 04e434b06e100eddbce9a6e817d72693a7884b10a79bd67ab48080d5c07eb899
idna-3.20-py3-none-any.whl ab7ae7122974553370f0bdb919e1a960b2cd1bc1ef0276416d896db81c14582c
iniconfig-2.3.1-py3-none-any.whl 9121e2c1fdb355232495be3194c8dfe87ccc2d5dee45947b78e68f499790d7a7
loguru-0.7.3-py3-none-any.whl 31a33c10c8e1e10422bfd431aeb5d351c7cf7fa671e3c4df004162264b28220c
mako-1.4.3-py3-none-any.whl 723296007c870bfd6b3f0c3230dba7198096e5269297ebf5e4eff9e7ffa39d4f
markupsafe-3.0.4-cp314-cp314-win_amd64.whl c1bc67752d5f21013cfe430df4062441714eab79f65a6a05e01505957e9c35fe
mmh3-5.3.1-cp314-cp314-win_amd64.whl 156152ea77713eecffed175e4e384aa47bf24fedcf1a9f30773dd2737a8b8c76
numpy-2.5.5-cp314-cp314-win_amd64.whl 20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710
onnxruntime-1.32.0-cp314-cp314-win_amd64.whl 2b08ee990d00ab2ee129c5e039f7339963335a4d76f5bd22bfb4f896ae1cec0a
opentelemetry_api-1.45.2-py3-none-any.whl 2cbd737377e710ee740d261c94e93fa0f08e6d037c18f17513cc0a2d94479a34
packaging-26.4-py3-none-any.whl 81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2
pillow-13.0.0-cp314-cp314-win_amd64.whl f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a
playwright-1.65.2-py3-none-any.whl d0aec9e1c97b6f497f3d9f2ad6e1b7f299968e61239d71f100298b0690f3c776
pluggy-1.7.0-py3-none-any.whl 7dd7b0d8832ba3cb632c306926ded123429211b83641b35dc5c41ad2d34f9bec
protobuf-7.36.2-cp310-abi3-win_amd64.whl a300819d441e078a5608c0d3c709796bb548136058fda017ae51d425b44fd353
psycopg-3.3.9-py3-none-any.whl d2d7d04a1ce6dab4f5b27316bea3b52585cafa2f2d631e5b09dd69823f5c26f6
psycopg_binary-3.3.9-cp314-cp314-win_amd64.whl 109c5df5b0e5117e01a42d3b56a2f4ccd5431bd54d25efdfc89df095ac9f9605
publicsuffixlist-1.1.2.20261122-py3-none-any.whl 2ac7244bc07718c8435aaf43f489bfed39a00f9ec1a17a1eea185a0f2ca87aa8
py_rust_stemmers-0.1.8-cp314-cp314-win_amd64.whl 931d13570962b093417e5443a9d1bd63d73fa239ebb81e5b1d346663571403e4
pydantic-2.14.4-py3-none-any.whl 653a2ad9f6d8858529c77c72717d0ea991d6c6837fe683246b2f4b2bbfc3fadc
pydantic_core-2.50.5-cp314-cp314-win_amd64.whl 887424ba7c2145e97f131bc2cc73383a8c464d7bcd56eb98bbd941afb6868b95
pydantic_settings-2.16.3-py3-none-any.whl d1db16a2d34006323a1b42c0640898da58adfbad7ec30baaa9e2b18aafc08999
pygments-2.21.0-py3-none-any.whl 2363c69b61c4a97c838da3b130dcd6468f4848992b21a82f2a63ec34377137d9
pytest-9.2.0-py3-none-any.whl 07acdcf88ec174f907dc01af70bf52d49b014bbab03faeeade31c96b18c2e588
python_dotenv-1.2.4-py3-none-any.whl 42269a8a5b3fd54ffa6f3d84b18abed50064717576b4ecf03dc4a55d8aa04fdc
pyyaml-6.0.4-cp314-cp314-win_amd64.whl 1d2f08c122727c86f8303bb1dd45159ca1de1f2d68798e671ec46974e321008e
requests-2.34.2-py3-none-any.whl 2a0d60c172f83ac6ab31e4554906c0f3b3588d37b5cb939b1c061f4907e278e0
sqlalchemy-2.1.9-cp314-cp314-win_amd64.whl 4790b72d53f7e38465d27733e33136cf63c5e68c6b3d2b231c771f4bbd0f4cef
starlette-1.10.0-py3-none-any.whl 478c0ab3b4ced6e82719849c118fa406f0278a3499c1a898cd15cd31bdc38ce4
tokenizers-0.23.3-cp310-abi3-win_amd64.whl 1f0823bb00c5fdc98e487354d54dd55a03848d61a1a0bf29a68c77f24f3b26c3
tqdm-4.70.1-py3-none-any.whl c293e525e6fef9c20e8728fd4612df02a0aa31bb5fe91ecd93e123b1b7bffa73
typing_extensions-4.16.0-py3-none-any.whl 481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8
typing_inspection-0.4.5-py3-none-any.whl bc210535442b39e1bf2805e0c7a17dfd6a4ace760c84c7f7d16245d23a6b1c39
tzdata-2026.6-py3-none-any.whl 0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec
urllib3-2.8.0-py3-none-any.whl 0cf3cae568d36aa9576b28dfb35f11328f1cb974ca7647d9475ebb86c75ac6e3
uvicorn-0.54.0-py3-none-any.whl 505bdb0f318731d45f1f712071fc781a8981f6847a31c902c9f5e652d4f67faf
win32_setctime-1.2.1-py3-none-any.whl a9edc685b35414bec69392c866ed82456ad125ac4a6a4b703ec1d8b462d4f477
"""
PINS = {digest: filename for filename, digest in (line.split() for line in WHEEL_LOCK.strip().splitlines())}
SECRET = re.compile(rb"(?i)-----BEGIN [^\r\n]*PRIVATE KEY|(?:sk-|ghp_|github_pat_)[A-Za-z0-9_-]{20,}"
                    rb"|(?:api[_-]?key|access[_-]?token|client[_-]?secret)[\x22\x27]?\s*[:=]\s*[\x22\x27]"
                    rb"[A-Za-z0-9_+./=-]{12,}[\x22\x27]|https?://[^\s/:]+:[^\s/@]+@")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def copy_sources(target):
    files = {}
    for folder, children in SOURCES.items():
        for name in children.split():
            rel = f"{folder}/{name}"
            origin = ROOT / rel
            if origin.resolve(strict=True) != origin or not origin.is_file() or name.startswith("."):
                raise ValueError("refusing indirect input " + rel)
            data = origin.read_bytes()
            if SECRET.search(data):
                raise ValueError("credential-like value: review " + rel)
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as output:
                output.write(data)
            files[rel] = hashlib.sha256(data).hexdigest()
    lock = json.loads((target / "apps/web/package-lock.json").read_text(encoding="utf-8"))["packages"]
    for key, item in lock.items():
        if key and not item.get("inBundle"):
            if (not item.get("resolved", "").startswith("https://registry.npmjs.org/")
                    or not item.get("integrity", "").startswith("sha512-")):
                raise ValueError("npm lock requires review")
    save(target / "sources.json", files)
    return files


def collect_wheels(cache, wheelhouse):
    """Stage only whitelisted wheel bytes, rechecking the staged payloads."""
    remaining = PINS.copy()
    for suffix in ("*.whl", "*.body"):
        for item in cache.rglob(suffix):
            if item.is_symlink() or not item.is_file() or not item.resolve().is_relative_to(cache):
                continue
            with item.open("rb") as stream:
                if stream.read(2) != b"PK":
                    continue
            checksum = digest(item)
            if checksum not in remaining:
                continue
            dest = wheelhouse / remaining.pop(checksum)
            shutil.copyfile(item, dest)
            if digest(dest) != checksum:
                raise ValueError("cached wheel changed while staging")
            if not remaining:
                return
    raise ValueError("uncached exact wheels: " + ", ".join(sorted(remaining.values())))


def environment(folder):
    keys = {"SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP",
            "USERPROFILE", "USERNAME", "APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keys}
    node = Path(shutil.which("node.exe") or "").resolve(strict=True)
    if not node.is_file():
        raise ValueError("Node.js required")
    win = Path(os.environ["SYSTEMROOT"])
    env.update(PATH=os.pathsep.join(str(d) for d in (node.parent, win / "System32", win)),
               GEO_TEST_PG_BIN=str(Path(os.getenv("GEO_TEST_PG_BIN", ROOT / ".local/pgsql/bin")).resolve()),
               PYTHONUTF8="1", PYTHONNOUSERSITE="1", PIP_CONFIG_FILE=os.devnull,
               NPM_CONFIG_OFFLINE="true", NPM_CONFIG_UPDATE_NOTIFIER="false",
               NPM_CONFIG_USERCONFIG=str(folder / "no-user-config"), NPM_CONFIG_LOGS_MAX="0",
               NPM_CONFIG_GLOBALCONFIG=str(folder / "no-global-config"))
    return env, node


def verify(folder, report):
    env, node = environment(folder)
    npm = node.parent / "node_modules/npm/bin/npm-cli.js"
    if not npm.is_file():
        raise ValueError("npm bundled with Node.js required")
    local = Path(env["LOCALAPPDATA"])
    web = folder / "apps/web"
    api = folder / "apps/api"
    py = folder / "venv/Scripts/python.exe"

    def run(stage, command, *, cwd=folder, timeout=180):
        report["stage"] = stage
        print(stage, flush=True)
        start = time.monotonic()
        # No child log is copied to disk or echoed. It may contain ephemeral
        # database credentials, user paths or diagnostics from third-party code.
        result = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
        report["checks"][stage] = {"exit_code": result.returncode,
                                   "elapsed_seconds": round(time.monotonic() - start, 2)}
        if result.returncode:
            codes = re.findall(rb"\b(?:TS\d{4}|E[A-Z]{4,20}|[A-Za-z]{2,32}Error)\b", result.stdout)
            report["codes"] = sorted(set(c.decode("ascii") for c in codes))
            raise ValueError(f"{stage} failed ({result.returncode})")
        return result.stdout

    files = copy_sources(folder)
    report.update(sources_sha256=digest(folder / "sources.json"), files=len(files),
                  python=sys.version.split()[0], wheel_count=len(PINS))
    for key, cmd in (("node", [node]), ("npm", [node, npm])):
        version = run(key, [*cmd, "--version"], timeout=20).strip()
        if not re.fullmatch(rb"v?\d+\.\d+\.\d+", version):
            raise ValueError("unexpected tool version")
        report[key] = version.decode("ascii")
    run("create_venv", [sys._base_executable, "-I", "-m", "venv", "--copies", folder / "venv"])
    pip = [py, "-I", "-m", "pip", "--disable-pip-version-check", "--no-input", "--no-cache-dir"]
    report["stage"] = "wheel_inventory"
    pins = folder / "verified-requirements.txt"
    with pins.open("x", encoding="ascii", newline="\n") as stream:
        for checksum, filename in PINS.items():
            name, version = filename.split("-")[:2]
            stream.write(f"{name}=={version} --hash=sha256:{checksum}\n")
    with tempfile.TemporaryDirectory(prefix="geo-verified-wheels-") as staging:
        collect_wheels((local / "pip/cache/http-v2").resolve(), Path(staging))
        install = [*pip, "install", "--no-index", "--find-links", staging, "--only-binary=:all:", "--no-compile"]
        run("pinned_install", [*install, "--require-hashes", "-r", pins])
        # Check that the exact set also solves the project's direct requirements.
        requirements = api / "requirements.txt"
        if not all(re.fullmatch(r"[a-zA-Z0-9_-]+(?:\[binary\])?>=\d+(?:\.\d+)*", line)
                   for line in requirements.read_text(encoding="utf-8").splitlines() if line.strip()):
            raise ValueError("requirements syntax changed: review before running")
        run("requirements", [*install, "-r", requirements])
    run("pip_check", [*pip, "check"])
    verify_install = """
import json, sys
from pathlib import Path
from importlib import metadata
root = Path('venv').resolve()
assert Path(sys.prefix).resolve() == root and sys.prefix != sys.base_prefix
packages = list(metadata.distributions())
assert all(Path(d.locate_file('')).resolve().is_relative_to(root) for d in packages)
print(json.dumps({d.name.lower().replace('-', '_'): d.version for d in packages}))
"""
    installed = json.loads(run("venv_isolation", [py, "-I", "-c", verify_install]))
    report["pip"] = installed.pop("pip")
    if installed != {name.split("-")[0]: name.split("-")[1] for name in PINS.values()}:
        raise ValueError("installed distribution set differs from wheel lock")
    report["python_packages"] = len(installed)
    run("npm_ci", [node, npm, "ci", "--offline", "--cache", local / "npm-cache",
                   "--ignore-scripts", "--no-fund", "--no-audit"], cwd=web)
    modules = web / "node_modules"
    if modules.is_symlink() or modules.resolve() != modules or not modules.is_dir():
        raise ValueError("unexpected node_modules location")
    if any((web / f).exists() or (api / f).exists() for f in (".env", ".env.local", ".env.production")):
        raise ValueError("unexpected env file in sandbox")
    run("web_build", [node, npm, "run", "build"], cwd=web)
    out = run("browser_smoke", [py, "-s", api / "scripts/smoke_web.py", "--output", folder / "screens"],
              cwd=api, timeout=None)
    if b"PASS:" not in out:
        raise ValueError("missing smoke completion marker")
    report["screens"] = sorted(p.name for p in (folder / "screens").glob("*.png"))
    report["stage"] = "verify_sources"
    if any(digest(folder / name) != sha for name, sha in files.items()):
        raise ValueError("source mutated in sandbox")
    report["source_drift"] = [name for name, sha in files.items()
                              if not (ROOT / name).is_file() or digest(ROOT / name) != sha]
    report["stage"] = "snapshot_only" if report["source_drift"] else "complete"


def main():
    if sys.platform != "win32" or sys.version_info[:2] != (3, 14) or sys.maxsize < 2**32:
        raise SystemExit("Use Windows x64 CPython 3.14")
    base = ROOT / ".local/goal"
    if base.resolve() != base:
        raise SystemExit("Refusing redirected sandbox root")
    folder = base / ("clean-" + uuid4().hex[:12])
    folder.mkdir(parents=True, exist_ok=False)
    print(folder.name, flush=True)
    report = {"stage": "copy", "checks": {}, "offline": True}
    try:
        verify(folder, report)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        # ValueError messages generated here name only allowlisted inputs.
        report["failure"] = str(exc) if type(exc) is ValueError else type(exc).__name__
    finally:
        save(folder / "verification.json", report)
        print(json.dumps(report, ensure_ascii=True, indent=2))
    return int(report["stage"] != "complete")


if __name__ == "__main__":
    sys.exit(main())
