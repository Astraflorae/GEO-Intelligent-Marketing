"""Build the two-industry audit bundle and replay both runs from its extracted files."""
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import constraint_score as score, constraint_probe as probe, constraint_view as view
from scripts.constraint_run import ROOT, require
from scripts.verify_delivery import check_archive

FILES = {
    "research/fixtures/constraint_dev": (
        "protocol.md dining.json dining_gold.json mouse.json mouse_gold.json retrieval.json plan.json "
        "answers.jsonl summary.json"),
    "research/fixtures/constraint_probe": "protocol.md plan.json responses.jsonl summary.json",
    "research/reports": "constraint_inventory.md constraint_check.md",
    "apps/api/app/research": "evaluation_io.py",
    "apps/api/scripts": ("benchmark_local_llm.py benchmark_retrieval.py constraint_run.py "
                         "constraint_score.py constraint_probe.py constraint_view.py"),
    "apps/api/research/tests": "test_constraint_score.py test_constraint_probe.py",
}
VIEW = "双行业逐题核查.html"
GUIDE = """见引 · 双行业陈述核查

双击“双行业逐题核查.html”，搜索 d02，选择自适应。检查引用里写的停止接单时间。
再看 m02，比较顾客问的型号和引文里的型号。页面离线运行。
完整报告在 research/reports/constraint_check.md，包含复算命令。

首轮六法各答对 8/24。144 次回答全选支持。72 次事后探查单独计算。
这是虚构商家开发验证，含参考标签和计分。不得给盲评人员使用或当作正式案例。
这里复算固定观察值。包内没有大模型、检索库或私有配置，不执行生成和抓取。
"""


def members():
    data = {}
    for directory, names in FILES.items():
        for name in names.split():
            path = ROOT / directory / name
            require(path.is_file() and path.resolve() == path, "unexpected study input")
            data[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    rows = score.replay()
    for run, base in ((score.summarize(rows), score.BASE), (probe.summarize(), probe.HERE)):
        require(score.digest(run) == score.digest(score.read_json(base / "summary.json")), "study discrepancy")
    data[VIEW] = view.render(rows).encode()
    data["请先读我.txt"] = GUIDE.encode("utf-8-sig")
    return data


def check_extracted(root):
    run = [sys.executable, "-I", "-B", "-S", "-X", "utf8"]
    for args in (
        ["apps/api/scripts/constraint_score.py", "--verify", "research/fixtures/constraint_dev/summary.json"],
        ["apps/api/scripts/constraint_probe.py", "--verify"],
        ["apps/api/research/tests/test_constraint_score.py"],
        ["apps/api/research/tests/test_constraint_probe.py"],
        ["apps/api/scripts/constraint_view.py", "--output", "new.html"],
    ):
        subprocess.run(run + args, cwd=root, check=True, timeout=60, stdout=subprocess.DEVNULL)
    require((root / "new.html").read_bytes() == (root / VIEW).read_bytes(), "viewer differs from archived records")


def build():
    destination = ROOT / ".local/goal/study"
    destination.mkdir(exist_ok=True, parents=True)
    require(destination.resolve() == destination, "redirected destination")
    data = members()
    hashes = {n: sha256(raw).hexdigest() for n, raw in data.items()}
    data["SHA256.json"] = json.dumps(hashes, sort_keys=True, indent=2).encode()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        draft = root / "draft.zip"
        with zipfile.ZipFile(draft, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, raw in data.items():
                archive.writestr(name, raw)
        with zipfile.ZipFile(draft) as archive:
            require(check_archive(archive) == hashes, "manifest mismatch")
            archive.extractall(root / "study")
        check_extracted(root / "study")
        raw = draft.read_bytes()
    checksum = sha256(raw).hexdigest()
    output = destination / ("见引-双行业陈述核查-" + checksum[:10] + ".zip")
    with output.open("xb") as out:
        out.write(raw)
    require(sha256(output.read_bytes()).hexdigest() == checksum, "copy failed")
    return {"archive": output.name, "entries": len(data), "sha256": checksum}


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False))
