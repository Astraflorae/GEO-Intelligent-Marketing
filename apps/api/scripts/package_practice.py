"""Package the verified Windows demo without a database, user profile, venv or Node runtime."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
from io import BytesIO

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reproduce_clean as clean

BASE = clean.ROOT
WEB = Path("apps/web")
DIST = WEB / "dist"
EXTRAS = {
    "apps/api/scripts/reproduce_clean.py": "apps/api/scripts/reproduce_clean.py",
    "apps/api/scripts/reproduce_uncached.py": "apps/api/scripts/reproduce_uncached.py",
    "practice_launcher.py": "apps/api/scripts/practice_launcher.py",
    "使用说明.md": "docs/delivery/windows_practice.md",
    "research/reports/case_order.md": "research/reports/case_order.md",
    "research/reports/public_case_qa.md": "research/reports/public_case_qa.md",
}
RUN = r"""@echo off
setlocal
cd /d "%~dp0" || exit /b 1
chcp 65001 >nul
echo See 使用说明.md for setup. First launch requires local PostgreSQL tools and an internet connection.
if /i "%~1"=="--check" (
  py -3.14 -I -B -S -X utf8 practice_launcher.py --check
) else (
  py -3.14 -I -B -S -X utf8 practice_launcher.py
)
if errorlevel 1 (
  if /i not "%~1"=="--check" pause
  exit /b 1
)
"""


def require(ok, why):
    if not ok:
        raise ValueError(why)


def checked(path):
    require(path.is_file() and path.resolve() == path and not path.is_symlink(), "indirect file")
    data = path.read_bytes()
    # The scanner's own literal pattern is not key material.
    scan = data.replace(rb"-----BEGIN [^\r\n]*PRIVATE KEY", b"") if path == Path(clean.__file__) else data
    require(not clean.SECRET.search(scan), "review content of " + path.name)
    return data


def hashed(contents):
    return {name: sha256(data).hexdigest() for name, data in sorted(contents.items())}


def snapshot(folder):
    report = json.loads(checked(folder / "verification.json"))
    sources = checked(folder / "sources.json")
    require(report["stage"] == "complete" and not report["source_drift"]
            and report["sources_sha256"] == sha256(sources).hexdigest(), "incomplete build")
    require(all(report["checks"][name]["exit_code"] == 0 for name in ("web_build", "browser_smoke")),
            "frontend not verified")
    files = {f"{parent}/{file}": checked(folder / parent / file)
             for parent, names in clean.SOURCES.items() for file in names.split()}
    require(hashed(files) == json.loads(sources), "unexpected snapshot files")
    for path in sorted((folder / DIST).rglob("*")):
        if path.is_file():
            name = path.relative_to(folder).as_posix()
            require(re.fullmatch(r"apps/web/dist/(?:index\.html|(?:favicon|icons)\.svg|assets/[-\w.]+\.(?:js|css))",
                                 name), "unexpected asset")
            files[name] = checked(path)
    require("apps/web/dist/index.html" in files and any(n.endswith(".js") for n in files), "missing frontend")
    return files


def notices(folder):
    """Include available notices and lockfile identifiers, including build dependencies."""
    web = folder / WEB
    lock = json.loads(checked(web / "package-lock.json"))
    sections = ["前端依赖与构建工具。此处包括构建时安装的包，并非每个包都进入浏览器。"
                "声明取自本次安装的包和锁文件。公开资料的署名、翻译与节选说明另见 research/datasets/open_examples_v1/README.md。"]
    for key, item in sorted(lock["packages"].items()):
        if not key or not (web / key).is_dir():
            continue
        path = web / key
        require(path.resolve().is_relative_to(web / "node_modules"), "unusual package path")
        metadata = json.loads(checked(path / "package.json"))
        require(metadata["version"] == item["version"], "dependency changed")
        label = metadata.get("license", item.get("license", ""))
        entries = [f"{metadata['name']} {item['version']}   {label}"]
        extras = list((path / "licenses").glob("*"))
        for file in sorted([*path.iterdir(), *extras]):
            if file.is_file() and re.fullmatch(r"(?:licen[cs]e|copying|notice|copyright(?:notice)?)(?:[-.][\w.-]+)?", file.name, re.I):
                entries.append(file.name + "\n" + checked(file).decode("utf-8-sig"))
        sections.append("\n\n".join(entries))
    return "\n\n----\n\n".join(sections).encode("utf8")


def build(first, second):
    files = snapshot(first)
    require(files == snapshot(second), "clean builds disagree")
    require(all(checked(BASE / k) == v for k, v in files.items()), "working tree differs")
    files.update({name: checked(BASE / path) for name, path in EXTRAS.items()})
    files["THIRD_PARTY.txt"] = notices(second)
    files["Start.cmd"] = RUN.replace("\n", "\r\n").encode("utf8")
    files["sources.json"] = (json.dumps(hashed(files), ensure_ascii=False, indent=2) + "\n").encode("utf8")
    return files


def pack(files, target):
    require(target.suffix == ".zip" and not target.exists(), "use a new zip")
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for name, content in sorted(files.items()):
            archive.writestr(ZipInfo(name), content, ZIP_DEFLATED)
    data = output.getvalue()
    with ZipFile(BytesIO(data)) as archive:
        require(archive.namelist() == sorted(files) and archive.testzip() is None, "invalid zip")
        require(all(archive.read(k) == v for k, v in files.items()), "archive mismatch")
    with target.open("xb") as stream:
        stream.write(data)
    print(target.name, len(files), "files", len(data), "bytes", sha256(data).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", type=Path, required=True)
    parser.add_argument("--uncached", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    a, b = (p.resolve(strict=True) for p in (args.offline, args.uncached))
    require(a != b and json.loads(checked(b / "verification.json"))["empty_package_cache"] is True,
            "expected separate builds")
    pack(build(a, b), args.out)
