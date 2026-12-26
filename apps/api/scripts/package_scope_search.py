"""Build and verify the offline synthetic search replay with Python's standard library."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

BASE = Path(__file__).resolve().parents[3]
APP = Path("apps/api")
FIXTURES = Path("research/fixtures")
STUDY = FIXTURES / "scope_search"
PREVIEW = FIXTURES / "preview_transfer"
REPLAYS = ("preview_transfer", "preview_followup", "preview_local")
CASEBOOK = "见引-单题核对复查.html"
LINKED = "见引-知识库核对复查.html"
CALLS = "见引-订座时段复查.html"
FILES = (
    *(APP / "scripts" / (x + ".py") for x in (
        "scope_search", "observe_transfer", "twin_run", "twin_score", "benchmark_diagnosis", "benchmark_local_llm")),
    APP / "app/__init__.py",
    *(APP / "app/research" / (x + ".py") for x in ("scope_view", "evaluation_io", "twin_reply")),
    *(APP / "research/tests" / (x + ".py") for x in ("test_scope_search", "test_scope_view")),
    *(FIXTURES / folder / (sector + ".json") for folder in ("diagnosis_twins", "diagnosis_transfer")
      for sector in ("dining", "mouse")),
    *(STUDY / name for name in ("c.json", "d.json", "protocol.md")),
    *(STUDY / "observed" / f"{group}-{v}.json" for group in "abcd" for v in ("prev", "trial", "post")),
    Path("research/reports/scope_search.md"),
    Path("research/reports/booking_review.md"),
    APP / "scripts/booking_review.py",
    APP / "research/tests/test_booking_review.py",
    *(FIXTURES / "booking_review" / name for name in (
        "protocol.md", "fresh.json", "provided.json", "guard.json", "a.json", "b.json", "c.json", "d.json")),
    *(APP / "scripts" / f"{name}.py" for name in REPLAYS),
    APP / "app/research/preview_view.py",
    *(APP / "research/tests" / f"test_preview_{part}.py" for part in ("transfer", "local", "view")),
    Path("research/reports/preview_transfer.md"),
    PREVIEW / "protocol.md", PREVIEW / "followup.md",
    *(PREVIEW / f"{name}.json" for name in (
        "dining", "mouse", "reserve_new", "device_new", "before", "trial", "display", "local",
        "final", "final_display", "guard", "guard_display")),
    *(PREVIEW / f"{g}{suffix}.json" for g in "abcd" for suffix in ("", "-latest", "-guard")),
    APP / "scripts/linked_review.py",
    APP / "app/research/linked_view.py",
    APP / "research/tests/test_linked_view.py",
    APP / "research/tests/test_linked_review.py",
    Path("research/reports/linked_review.md"),
    *(FIXTURES / "linked_review" / name for name in ("protocol.md", "dining.json", "mouse.json")),
    *(FIXTURES / "linked_review/observed" / f"{name}.json"
      for name in ("old", "trial", "linked", "post", "post-linked")),
    APP / "scripts/call_transfer.py",
    APP / "scripts/call_wording.py",
    APP / "app/research/call_view.py",
    APP / "research/tests/test_call_transfer.py",
    Path("research/reports/call_transfer.md"),
    *(FIXTURES / "call_transfer" / name for name in ("protocol.md", "a.json", "b.json")),
    *(FIXTURES / "call_transfer/observed" / f"{name}.json" for name in ("old", "trial", "linked", "wording")),
)
FROZEN = ("summary.json", "scenes.json", "见引-检索证据对照.html")
POST = ("post-hoc-regression.json",)
PRODUCTS = FROZEN + POST + ("booking-review.json", CASEBOOK, "linked-review.json", LINKED,
                            "call-transfer.json", CALLS) + tuple(
    name.replace("_", "-") + ".json" for name in REPLAYS)
README = """见引 · 知识库核对、网页诊断与自适应检索

解压后双击「见引-订座时段复查.html」，无需联网。八个新问题的 24 个明确场景都未达标。
存疑场景的 8 分与一律暂缓同分。事后措辞对照使用已知标签，详见 research/reports/call_transfer.md。
另见「见引-知识库核对复查.html」。G、H 组共八个问题，各有三种网页条件。
第一次测试 24 个场景全部暂缓。修正记录属于已见题复测。参见 research/reports/linked_review.md。
此前两轮见「见引-单题核对复查.html」，建议从 E06 的错误建议开始看。
E、F 为第二次冻结后新题，T、U 同题修正数据已用于开发。追加保护的结果单列。
首轮本地小模型将 24 题都判为已覆盖。完整说明见 research/reports/preview_transfer.md。
另可双击「见引-检索证据对照.html」，先看 C、D 组的原始结果。
切换检索方法可核对同题排序、网页、知识、索引可见性与相近干扰项。
研究结论和计算口径见 research/reports/scope_search.md。所有数据均为虚构。
订座诊断的独立题组、误判及回归见 research/reports/booking_review.md。
请将冻结后新编题的首次结果与同题修复回归分开使用。正式回答数为零。

在解压目录中打开终端，使用 Python 3.11 或更新版本运行以下命令。
在 Windows 上也可将 python 换为 py -3.14。输出目录须为新目录。

python -I -B -S -X utf8 apps/api/scripts/scope_search.py --out repeat
python -I -B -S -X utf8 apps/api/scripts/scope_search.py --post-check --out repeat-post
python -I -B -S -X utf8 apps/api/scripts/booking_review.py --out repeat-booking.json
python -I -B -S -X utf8 apps/api/scripts/preview_transfer.py --out repeat-transfer.json
python -I -B -S -X utf8 apps/api/scripts/preview_followup.py --out repeat-followup.json --html repeat.html
python -I -B -S -X utf8 apps/api/scripts/preview_local.py --out repeat-local.json
python -I -B -S -X utf8 apps/api/scripts/linked_review.py --out repeat-linked.json --html linked.html
python -I -B -S -X utf8 apps/api/scripts/call_transfer.py --out repeat-calls.json --html calls.html
python -I -B -S -X utf8 -m unittest discover -s apps/api/research/tests

第一条复算原始对照，可与根目录的 summary.json、scenes.json 和 HTML 逐字节比较。
第二条结果对应 post-hoc-regression.json，post 是看过新题后的版本。fresh 仅标明题组来源。
第三条复算订座诊断，结果对应 booking-review.json。提供知识的题组和同题回归单独列出。
第四至六条分别复算首轮、第二轮及追加保护、事后小模型探索，与 preview-*.json 对应。
第五条还会重新生成单题核对复查页。第七条复算本次三种网页条件的对照，与 linked-review.json
和知识库核对复查页对应。第八条复算订座时段的四种网页条件及措辞对照，与 call-transfer.json
和订座时段复查页对应。最后一条运行评分和展示测试，默认跳过可选的浏览器检查。
SHA256SUMS.txt 记录包内其余文件的 SHA-256。
本包复算封存记录，不含模型权重、应用服务、数据库或在线采集环境。重新采集须另用完整仓库。
"""


def run(where: Path, *args: str):
    subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", *args], cwd=where, check=True)


def render(where: Path, target: Path):
    target.mkdir()
    run(where, "apps/api/scripts/call_transfer.py", "--out", str(target / "call-transfer.json"),
        "--html", str(target / CALLS))
    run(where, "apps/api/scripts/linked_review.py", "--out", str(target / "linked-review.json"),
        "--html", str(target / LINKED))
    run(where, "apps/api/scripts/booking_review.py", "--out", str(target / "booking-review.json"))
    for name in REPLAYS:
        output = target / (name.replace("_", "-") + ".json")
        flags = ("--html", str(target / CASEBOOK)) if name == "preview_followup" else ()
        run(where, f"apps/api/scripts/{name}.py", "--out", str(output), *flags)
    for name, flags, files in (("frozen", (), FROZEN), ("post", ("--post-check",), POST)):
        out = target / name
        run(where, "apps/api/scripts/scope_search.py", *flags, "--out", str(out))
        if {p.name for p in out.iterdir()} != set(files):
            raise ValueError("unexpected products")
        for filename in files:
            shutil.copyfile(out / filename, target / filename)


def checksums(folder: Path, members: tuple[Path, ...]):
    return "".join(f"{sha256((folder / p).read_bytes()).hexdigest()}  {p.as_posix()}\n"
                   for p in sorted(members, key=lambda k: k.as_posix()))


def pack(dest: Path):
    archive = dest.with_name(dest.name + ".zip")
    if dest.exists() or archive.exists():
        raise FileExistsError("Provide a new path for both folder and archive")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="study-") as td:
        temp = Path(td)
        root, extracted = temp / "source", temp / "verified"
        for p in FILES:
            source = BASE / p
            if source.resolve(strict=True) != source or not source.is_file():
                raise ValueError(p)
            (root / p).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(source, root / p)
        render(root, temp / "products")
        for filename in PRODUCTS:
            shutil.copyfile(temp / "products" / filename, root / filename)
        (root / "复算说明.txt").write_text(README, encoding="utf-8", newline="\n")
        members = FILES + tuple(map(Path, PRODUCTS + ("复算说明.txt",)))
        manifest = Path("SHA256SUMS.txt")
        (root / manifest).write_text(checksums(root, members), encoding="utf-8", newline="\n")
        tmpzip = temp / "study.zip"
        with zipfile.ZipFile(tmpzip, "x") as z:
            for p in (*members, manifest):
                z.writestr(zipfile.ZipInfo(p.as_posix()), (root / p).read_bytes(), zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(tmpzip) as z:
            if z.testzip() or z.namelist() != [p.as_posix() for p in (*members, manifest)]:
                raise ValueError("archive verification failed")
            z.extractall(extracted)
        if checksums(extracted, members) != (extracted / manifest).read_text(encoding="utf-8"):
            raise ValueError("manifest mismatch")
        run(extracted, "-m", "unittest", "discover", "-s", "apps/api/research/tests")
        render(extracted, temp / "repeat")
        for name in PRODUCTS:
            if (temp / "repeat" / name).read_bytes() != (extracted / name).read_bytes():
                raise ValueError("replay differs for " + name)
        shutil.copytree(extracted, dest)
        with archive.open("xb") as target:
            target.write(tmpzip.read_bytes())
        print("verified", len(members), "files and manifest,", len(PRODUCTS), "identical outputs")
        print(archive, sha256(archive.read_bytes()).hexdigest())


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, required=True)
    pack(args.parse_args().out.absolute())
