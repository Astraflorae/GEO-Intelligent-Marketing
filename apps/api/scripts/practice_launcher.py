"""Windows 练习包入口。请先用团队另行提供的摘要核对压缩包，再完整解压。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import sysconfig
import tempfile

ROOT = Path(__file__).absolute().parent
STATE = ROOT / ".practice"
SCRIPTS = "apps/api/scripts"
REQUIRED = {"practice_launcher.py", "apps/web/dist/index.html",
            *(f"{SCRIPTS}/{name}.py" for name in ("demo_web", "reproduce_clean", "reproduce_uncached"))}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unique(entries):
    data = dict(entries)
    if len(data) != len(entries):
        raise ValueError("清单有重复项")
    return data


def check_path(path, *, directory=False):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (not stat.S_ISDIR(info.st_mode) if directory else
                not stat.S_ISREG(info.st_mode) or info.st_nlink != 1)):
        raise ValueError(f"不接受链接或特殊文件 {path.name}")


def verify():
    """Enumerate real files. Never open a path constructed from unchecked manifest text."""
    check_path(ROOT, directory=True)
    if ROOT.resolve(strict=True) != ROOT:
        raise ValueError("请从解压目录直接启动")
    manifest = ROOT / "sources.json"
    check_path(manifest)
    files = json.loads(manifest.read_bytes(), object_pairs_hook=unique)
    if not isinstance(files, dict) or not REQUIRED <= files.keys():
        raise ValueError("练习包清单不完整")
    found = set()
    pending = [ROOT]
    while pending:
        for path in pending.pop().iterdir():
            name = path.relative_to(ROOT).as_posix()
            if name == ".practice":
                check_path(path, directory=True)
            elif path.is_dir(follow_symlinks=False):
                check_path(path, directory=True)
                pending.append(path)
            elif name != "sources.json":
                check_path(path)
                if name not in files or digest(path) != files[name]:
                    raise ValueError(f"文件不在清单内或内容已变更 {name}")
                found.add(name)
    if found != files.keys():
        raise ValueError("清单与实际文件不一致，请重新解压到空目录")
    print(f"已核对 {len(files)} 个文件，sources.json SHA-256 {digest(manifest)}", flush=True)
    return files


def postgres():
    explicit = os.environ.get("GEO_TEST_PG_BIN")
    if explicit:
        choices = [Path(explicit)]
    else:
        home = Path(os.environ["PROGRAMFILES"]) / "PostgreSQL"
        versions = sorted((p for p in home.glob("*") if p.name.isdecimal()),
                          key=lambda p: int(p.name), reverse=True)
        choices = [p / "bin" for p in versions]
        choices.extend(Path(p.strip('"')) for p in os.environ.get("PATH", "").split(os.pathsep)
                       if Path(p.strip('"')).is_absolute())
    for folder in choices:
        if all((folder / f"{name}.exe").is_file() for name in ("initdb", "pg_ctl", "postgres")):
            return folder.resolve(strict=True)
    raise ValueError("找不到 PostgreSQL 工具，请将 GEO_TEST_PG_BIN 指向已安装的 bin 目录后重试")


def environment(folder, pg):
    keys = {"SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "USERNAME",
            "PROGRAMFILES", "PROGRAMFILES(X86)"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keys}
    win = Path(env["SYSTEMROOT"])
    profile, tmp = folder / "profile", folder / "tmp"
    for path in (profile / "local", profile / "roaming", tmp):
        path.mkdir(parents=True)
    env.update(PATH=os.pathsep.join(map(str, (win / "System32", win))),
               USERPROFILE=str(profile), LOCALAPPDATA=str(profile / "local"),
               APPDATA=str(profile / "roaming"), TEMP=str(tmp), TMP=str(tmp),
               PIP_CONFIG_FILE=os.devnull, GEO_TEST_PG_BIN=str(pg), PYTHONUTF8="1")
    return env


def installed(py, pins, env):
    """Confirm the interpreter and all distributions belong to this private environment."""
    probe = """
import sys, json
from pathlib import Path
from importlib import metadata
root = Path(sys.argv[1]).resolve()
assert Path(sys.prefix).resolve() == root and sys.prefix != sys.base_prefix
rows = list(metadata.distributions())
assert all(Path(d.locate_file('')).resolve().is_relative_to(root) for d in rows)
print(json.dumps(sorted((d.name.lower().replace('-', '_'), d.version) for d in rows if d.name != 'pip')))
"""
    root = py.parents[1]
    result = subprocess.check_output([py, "-I", "-B", "-c", probe, root], cwd=root, env=env, timeout=60)
    if json.loads(result) != sorted(name.split("-")[:2] for name in pins.values()):
        raise ValueError("安装的依赖与锁定版本不一致")


def interpreter(clean, fetch, folder, env, wheels):
    # Never resume a partial install. Only publish a pointer after pip and the
    # isolated interpreter have checked the new environment at its final path.
    marker = STATE / "ready.json"
    key = [sys.version, sys._base_executable, clean.PINS]
    if os.path.lexists(marker):
        check_path(marker)
        try:
            info = json.loads(marker.read_bytes())
            if info["key"] == key and re.fullmatch(r"venv-[a-z0-9_]+", info["directory"]):
                root = STATE / info["directory"]
                py = root / "Scripts/python.exe"
                check_path(root, directory=True)
                check_path(py.parent, directory=True)
                check_path(py)
                if digest(py) == info["python"]:
                    installed(py, clean.PINS, env)
                    print("复用已检查的练习环境，无需联网安装。", flush=True)
                    return py
        except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
            print("上次的练习环境无法复用，正在准备新环境。", flush=True)

    staging = folder / "wheels"
    staging.mkdir()
    if wheels is not None:
        print("正在核对本地依赖包。", flush=True)
        clean.collect_wheels(wheels.resolve(strict=True), staging)
    else:
        print(f"正在从 PyPI 下载并核对 {len(clean.PINS)} 个锁定的依赖包。", flush=True)
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(lambda item: fetch.download(staging, item), clean.PINS.items()))
    pins = folder / "pins.txt"
    with pins.open("x", encoding="ascii") as stream:
        for checksum, filename in clean.PINS.items():
            name, version = filename.split("-")[:2]
            stream.write(f"{name}=={version} --hash=sha256:{checksum}\n")
    print("正在安装独立的 Python 环境。", flush=True)
    root = Path(tempfile.mkdtemp(dir=STATE, prefix="venv-"))
    py = root / "Scripts/python.exe"
    pip = [py, "-I", "-B", "-m", "pip", "--disable-pip-version-check", "--no-input", "--no-cache-dir"]
    for command in (
        [sys._base_executable, "-I", "-B", "-S", "-m", "venv", "--copies", root],
        [*pip, "install", "--require-hashes", "--only-binary=:all:", "--no-index", "--no-deps",
         "--find-links", staging, "--no-compile", "--quiet", "-r", pins],
        [*pip, "check"],
    ):
        subprocess.run(command, cwd=folder, env=env, check=True, timeout=360)
    installed(py, clean.PINS, env)
    ready = folder / "ready.json"
    clean.save(ready, dict(directory=root.name, key=key, python=digest(py)))
    ready.replace(marker)
    return py


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify-only", action="store_true", help="只核对解压文件")
    mode.add_argument("--check", action="store_true", help="启动临时库并自检，完成后退出")
    parser.add_argument("--wheels", type=Path, metavar="DIR", help="从本地 wheel 目录离线安装")
    args = parser.parse_args()
    files = verify()
    if args.verify_only:
        return
    if (sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 14)
            or sysconfig.get_platform() != "win-amd64" or not sys.flags.isolated or not sys.flags.no_site):
        parser.error("请使用 Windows x64 CPython 3.14，运行 py -3.14 -I -B -S -X utf8 practice_launcher.py")
    pg = postgres()
    STATE.mkdir(exist_ok=True)
    check_path(STATE, directory=True)
    with tempfile.TemporaryDirectory(prefix="run-", dir=STATE) as work:
        folder = Path(work)
        # Alembic and the web service spawn children that may write bytecode.
        # Confine every such write to this run's verified disposable copy.
        for name, expected in files.items():
            if name.startswith(("apps/api/", "apps/web/dist/", "research/")):
                target = folder / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
                if digest(target) != expected:
                    raise ValueError(f"复制过程中内容已变更 {name}")
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(folder / SCRIPTS))
        import reproduce_clean
        import reproduce_uncached

        env = environment(folder, pg)
        py = interpreter(reproduce_clean, reproduce_uncached, folder, env, args.wheels)
        command = [py, "-I", "-B", "-X", "utf8", folder / SCRIPTS / "demo_web.py",
                   "--practice", "--check" if args.check else "--open-preview"]
        with subprocess.Popen(command, cwd=folder, env=env) as child:
            try:
                code = child.wait()
            except KeyboardInterrupt:
                # The shared console also notified demo_web. Let it stop PostgreSQL.
                code = child.wait()
        if code:
            raise ValueError(f"演示服务退出，状态码 {code}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("已中断。可重新运行启动命令。")
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"启动失败，{error}\n请检查解压目录和本机工具。首次安装可用 --wheels DIR 指定完整依赖目录后重试。")
