"""Package only selected development studies, exact sources and synthetic replay inputs.

Run from the project root. No archive or private experiment is accepted as input.
The zip is assembled from an explicit list and a newly reproduced synthetic run.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "apps/api/scripts"))
import reproduce_clean
import reproduce_geo
import verify_delivery


BUNDLE = {
    "apps/api/scripts": (
        "attribute_geo.py probe_geo_bm25.py probe_geo_patches.py reproduce_geo.py run_geo_trial.py "
        "benchmark_retrieval.py retrieval_support.py benchmark_diagnosis.py benchmark_local_llm.py isolated_check.py "
        "pilot_qa.py pilot_report.py blind_review.py build_pilot_view.py"
    ),
    "apps/api/app/research": (
        "attribution.py bm25.py bm25_probe.py dataset.py evaluation.py evaluation_io.py manifest.py "
        "patches.py reproduction.py reproduction_report.py trial.py trial_store.py blind.py blind_form.py"
    ),
    # Include application modules referenced by the benchmark sources for
    # inspection. Only the offline replay paths are runnable without package
    # dependencies. No environment, database, weights or app test data.
    "apps/api/app": "__init__.py config.py db.py merchants.py models.py schemas.py",
    "apps/api/app/degeo/experiments": "__init__.py baselines.py fixtures.py metrics.py runner.py synthetic.py",
    "apps/api/app/diagnosis": "NOTICE __init__.py advise.py extract.py fetch.py render.py rules.py",
    "apps/api/app/llm": "__init__.py base.py deepseek.py mock.py openai.py openai_compat.py qwen.py",
    "apps/api/research/tests": "test_pilot_qa.py test_pilot_view.py",
    "apps/api/app/monitor": (
        "__init__.py admission.py catalog.py comparability.py dashscope.py evals.py extract.py "
        "extract_v71.py history_links.py metrics.py paired_mentions.py questions.py"
    ),
    "research/fixtures/retrieval": (
        "dining.json relevance.json result.json result_v2.json result_v3.json result_v4.json result_v5.json "
        "result_v6.json result_v7.json result_v8.json support_v1.json"
    ),
    "research/fixtures/diagnosis_dev": "inputs.json gold.json before.json after.json combined.json",
    "research/fixtures/local_llm_dev": "result.jsonl review.json",
    "research/fixtures/pilot_dev": "answers.jsonl",
    "research/reports": ("retrieval_benchmark.md retrieval_support.md diagnosis_benchmark.md local_llm.md reproduction_engineering.md "
                         "pilot_qa.md blind_review.md"),
}
for folder in ("apps/api/app/knowledge", "apps/api/app/retrieval", "apps/api/app/degeo"):
    BUNDLE[folder] = reproduce_clean.SOURCES[folder]

CHECKS = {
    "retrieval": ["benchmark_retrieval.py", "--replay", "research/fixtures/retrieval/result_v6.json"],
    "retrieval_v7": ["benchmark_retrieval.py", "--replay", "research/fixtures/retrieval/result_v7.json"],
    "retrieval_v8": ["benchmark_retrieval.py", "--replay", "research/fixtures/retrieval/result_v8.json"],
    "retrieval_support_v7": ["retrieval_support.py", "research/fixtures/retrieval/result_v7.json"],
    "retrieval_support_v8": ["retrieval_support.py", "research/fixtures/retrieval/result_v8.json"],
    "diagnosis_before": ["benchmark_diagnosis.py", "--replay", "research/fixtures/diagnosis_dev/before.json"],
    "diagnosis_after": ["benchmark_diagnosis.py", "--replay", "research/fixtures/diagnosis_dev/after.json"],
    "diagnosis_combined": ["benchmark_diagnosis.py", "--replay", "research/fixtures/diagnosis_dev/combined.json"],
    "pilot": ["pilot_qa.py", "--verify", "research/fixtures/pilot_dev/answers.jsonl"],
    "local_llm": ["benchmark_local_llm.py", "--verify", "research/fixtures/local_llm_dev/result.jsonl",
                  "--review", "research/fixtures/local_llm_dev/review.json"],
    "synthetic": ["reproduce_geo.py", "--verify", "research/local/synthetic"],
}


def eligible():
    files = {f"{folder}/{name}" for folder, names in BUNDLE.items() for name in names.split()}
    files.update(verify_delivery.V8_COPY_ROOT + path for path in verify_delivery.V8_COPIES)
    return sorted(files | {"research/" + name for name in reproduce_geo.INPUTS})


def readme():
    commands = "\n".join("py -3.14 -I -S -B -X utf8 apps/api/scripts/" + " ".join(args) for args in CHECKS.values())
    return f"""# 见引 · 开发集复算包

仅供团队在本地核查。本包只含开发用的虚构商家样本、记录、所需代码及报告。
未包含商家原文、付费调用、独立留出题、模型权重、数据库或正式平台实验。

先解压，再用浏览器打开「逐题核查.html」。可选任意问题和重复次序，查看三组回答及模型实际收到的资料。浏览器无需联网。

## 阅读顺序

1. research/reports/retrieval_benchmark.md 记录 24 道餐饮开发题的检索结果。
   checks/retrieval.json 保留 v6，供原 96 次本地问答核对。v7 是中间版本，v8 是后续修订前的历史基准。
   retrieval_support.md 说明同一组问题中哪些说法有直接依据。第二组复算分别读取 v7、v8 的检索轨迹，
   只检查覆盖情况。不能用新轨迹替换历史问答的原始输入，也不能把覆盖率当作回答正确率。
2. research/reports/diagnosis_benchmark.md 比较同一组 28 题在规则修复前后的变化。
   before、after、combined 都是历史观测。包内包含此后更新的商品范围和监测题库源码，
   三份记录中的诊断指标只适用于各自保存的版本，不能用来证明当前规则的效果。
3. research/reports/local_llm.md 对比 96 次本地模型生成。正文核对由助手完成，缺少独立人工盲审。
4. research/local/synthetic/report.md 为 18 个合成单元的演练。包含一次故意注入的失败，
   不能把这些单元和实际模型生成相加，也不能从中推断真实推荐效果。
5. research/reports/pilot_qa.md 单独记录 6 道虚构餐饮题、3 组、3 次重复的本地模型结果。
   标识匹配和引用支持分开处理。盲审说明另见 blind_review.md。请勿把本包交给独立评审。

## 如何复核

先解压整个目录。进入含本文件的目录，使用生成时的 CPython {sys.version.split()[0]}，无需安装第三方包。
其他系统可将 py -3.14 换为相应解释器。不要先转换换行符。原始记录保留每次运行时的代码指纹。
检索和诊断的复算命令会在当前源码与历史记录有差异时提示。旧记录只说明当时版本的表现。
复算无法重新测量当时的时延。包内应用依赖源码供查阅，以下命令不会连接数据库、调用模型或启动应用。

## v8 源码核对

{verify_delivery.V8_INDEX} 列出 v8 记录的 18 个文件摘要、核对路径和当前应用文件摘要。
apps/api/ 保留当前版本。{verify_delivery.V8_COPY_ROOT} 存放 {len(verify_delivery.V8_COPIES)} 份历史副本，
取自 Git 提交 {verify_delivery.V8_COPY_REVISION}。该提交是核对副本的来源，原测量以记录中的摘要为准。
其余文件直接核对当前应用源码。只允许整份文件统一转换 LF 或 CRLF 换行符，不执行历史副本。
这些文件只覆盖原测量所记录的源码范围。新增的 {verify_delivery.POST_V8_SOURCE} 仅列在 current_only 中，
本次复算不会测量新规则的效果。

## 离线复算命令

```powershell
{commands}
```

最后一条从头重建合成实验并核对逐项输出，其余命令重算已保存的观察。checks/ 保存打包时的输出。
SHA256.json 是各文件的字节摘要，用于比对传输前后的一致性。它不能证明学术结论或作者身份。
本包不含完整 Web 应用。报告中指向新测、模型安装、测试和其他研发文件的链接需在原项目中使用。
"""


def run_check(folder, args):
    result = subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", "apps/api/scripts/" + args[0], *args[1:]],
                            cwd=folder, timeout=90, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace")[-1200:])
    payload = json.loads(result.stdout)
    if args[0] == "reproduce_geo.py" and payload.get("verified") is not True:
        raise RuntimeError("synthetic reproduction did not verify")
    return result.stdout


def collect(folder, receipt):
    """The staging directory may contain unrelated files. Only read known outputs."""
    if (receipt["protocol"] != "geo-synthetic-reproduction-v1" or receipt["mode"] != "synthetic"
            or receipt["split"] != "dev" or receipt["model_calls"] != 0):
        raise ValueError("unexpected T10 source")
    names = set(eligible()) | {"README.md", "逐题核查.html", "research/local/synthetic/manifest.json"}
    names.update(f"checks/{name}.json" for name in CHECKS)
    stable = {"probe.json", "proposals.jsonl", "variants.jsonl", "repairs.jsonl", "results.jsonl",
              "evidence.jsonl", "attribution.json", "metrics.json", "cases.jsonl", "report.md"}
    stable.update("inputs/" + Path(name).name for name in reproduce_geo.INPUTS)
    stable.update("trial/" + name for name in reproduce_geo.reproduction.TRIAL_FILES)
    if (receipt["files_sha256"].keys() != stable
            or receipt["volatile_sha256"].keys() != set(reproduce_geo.reproduction.VOLATILE)):
        raise ValueError("invalid synthetic record list")
    generated = {"research/local/synthetic/" + name: expected
                 for group in ("files_sha256", "volatile_sha256") for name, expected in receipt[group].items()}
    members = {}
    for name in sorted(names.union(generated)):
        path = folder / name
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("indirect study member")
        data = path.read_bytes()
        if name in generated and hashlib.sha256(data).hexdigest() != generated[name]:
            raise ValueError("synthetic record drift")
        if reproduce_clean.SECRET.search(data):
            raise ValueError("review study member " + name)
        members[name] = data
    return members


def create(folder, destination):
    if folder.resolve(strict=True) != folder or any(folder.iterdir()):
        raise ValueError("empty study staging directory required")
    for name in eligible():
        origin = ROOT / name
        if origin.resolve(strict=True) != origin or not origin.is_file():
            raise ValueError(f"unexpected source: {name}")
        target = folder / name
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(origin, target)
    synthetic = folder / "research/local/synthetic"
    run_check(folder, ["reproduce_geo.py", "--out-dir", "research/local/synthetic"])
    (folder / "checks").mkdir()
    for label, args in CHECKS.items():
        (folder / "checks" / (label + ".json")).write_bytes(run_check(folder, args))
    subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", "apps/api/scripts/build_pilot_view.py",
                    "逐题核查.html"], cwd=folder, check=True, timeout=45)
    (folder / "README.md").write_text(readme(), encoding="utf-8", newline="\n")
    receipt = json.loads((synthetic / "manifest.json").read_text(encoding="utf-8"))
    members = collect(folder, receipt)
    # Do not release a staging copy if a source was edited while the eleven
    # checks were running, including modules outside historical fingerprints.
    for name in eligible():
        if members[name] != (ROOT / name).read_bytes():
            raise ValueError("study source drift: " + name)
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in members.items()}
    record = json.loads(members[verify_delivery.RETRIEVAL + "result_v8.json"], object_pairs_hook=verify_delivery.unique)
    index = verify_delivery.v8_source_index(record, hashes)
    members[verify_delivery.V8_INDEX] = json.dumps(index, sort_keys=True, indent=2).encode("utf-8")
    hashes[verify_delivery.V8_INDEX] = verify_delivery.digest(members[verify_delivery.V8_INDEX])
    verify_delivery.check_retrieval(hashes, members.__getitem__, latest=True, snapshot=True)
    members["SHA256.json"] = json.dumps(hashes, indent=2, sort_keys=True).encode("utf-8")
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() or any(archive.read(name) != data for name, data in members.items()):
            raise RuntimeError("zip read-back failed")
        archived = verify_delivery.check_archive(archive)
        verify_delivery.check_retrieval(archived, archive.read, latest=True, snapshot=True)
    return {"file": destination.relative_to(ROOT).as_posix(), "files": len(members),
            "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
            "reproduction_hash": receipt["reproduction_hash"], "verified": list(CHECKS)}


if __name__ == "__main__":
    base = ROOT / ".local/goal/study"
    base.mkdir(parents=True, exist_ok=True)
    if base.resolve() != base:
        raise SystemExit("Refusing redirected destination")
    with tempfile.TemporaryDirectory(prefix="geo-study-") as tmp:
        print(json.dumps(create(Path(tmp), base / f"study-{uuid.uuid4().hex[:10]}.zip"), indent=2))
