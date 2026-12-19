"""Rebuild the Windows application using fresh, hash-checked public packages.

Use Python 3.14 x64 with -I -S. Requires installed Node/npm, Edge, PostgreSQL
tools and network access for the two package managers' public distributions.
"""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.parse import urlsplit
import urllib.request
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reproduce_clean as clean

BASE = clean.ROOT / ".local/goal"
NPM = "https://registry.npmjs.org/"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate_sources(folder, expected):
    source = folder / "sources.json"
    check(source.resolve(strict=True) == source and clean.digest(source) == expected, "snapshot_digest")
    files = json.loads(source.read_bytes())
    names = {f"{parent}/{name}" for parent, names in clean.SOURCES.items() for name in names.split()}
    check(set(files) == names, "snapshot_allowlist")
    actual = set()
    for path in folder.rglob("*"):
        check(path.resolve(strict=True) == path and not path.is_symlink(), "snapshot_redirect")
        if path.is_file():
            check(path.stat().st_nlink == 1, "snapshot_hardlink")
            actual.add(path.relative_to(folder).as_posix())
    check(actual == names | {"sources.json"}, "unexpected_files")
    for name in names:
        path = folder / name
        check(clean.digest(path) == files[name] and not clean.SECRET.search(path.read_bytes()), "snapshot_content")
    for subdir in ("venv", "apps/web/node_modules", "profile", "wheels", "tmp"):
        check(not (folder / subdir).exists(), "existing_packages")
    return files


def public_url(url, host):
    u = urlsplit(url)
    check(u.scheme == "https" and u.netloc == host and not u.query and not u.fragment
          and u.path.startswith("/") and "\\" not in u.path and ".." not in u.path.split("/"), "distribution_host")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("unexpected_redirect")


def release_wheel(release, filename, checksum):
    # Four cache aliases use simplified platform tags. Preserve PyPI's tags,
    # but require byte identity as well as the locked distribution and version.
    prefix = "-".join(filename.split("-")[:2]) + "-"
    rows = [row for row in release["urls"] if row["digests"]["sha256"] == checksum]
    check(len(rows) == 1, "unavailable_wheel_" + filename.split("-")[0])
    row = rows[0]
    published = row["filename"]
    check(published.startswith(prefix) and re.fullmatch(r"[a-zA-Z0-9_.-]+\.whl", published)
          and row["packagetype"] == "bdist_wheel" and not row["yanked"]
          and 0 < row["size"] <= 150_000_000, "wheel_release")
    public_url(row["url"], "files.pythonhosted.org")
    check(urlsplit(row["url"]).path.endswith("/" + published), "wheel_url")
    return row


def download(folder, item):
    checksum, filename = item
    name, version = filename.split("-")[:2]
    check(re.fullmatch(r"[a-zA-Z0-9_]+", name) and re.fullmatch(r"[a-zA-Z0-9.]+", version)
          and Path(filename).name == filename and filename.endswith(".whl"), "invalid_wheel_lock")
    server = urllib.request.build_opener(NoRedirect())
    metadata = f"https://pypi.org/pypi/{name.replace('_', '-')}/{version}/json"
    for attempt in range(3):
        try:
            with server.open(metadata, timeout=25) as response:
                release = json.loads(response.read(4_000_000))
            row = release_wheel(release, filename, checksum)
            with server.open(row["url"], timeout=65) as response:
                payload = response.read(row["size"] + 1)
            check(len(payload) == row["size"] and hashlib.sha256(payload).hexdigest() == checksum, "wheel_content")
            with (folder / row["filename"]).open("xb") as output:
                output.write(payload)
            return {"file": row["filename"], "cache_alias": filename, "sha256": checksum, "bytes": len(payload)}
        except (URLError, TimeoutError, ConnectionError) as exc:
            if attempt == 2:
                raise ValueError(f"wheel_{name}_{getattr(exc, 'code', type(exc).__name__)}") from None
            time.sleep(attempt + 1)


def registry(web):
    lock = json.loads((web / "package-lock.json").read_bytes())["packages"]
    for name, item in lock.items():
        if not name or item.get("inBundle"):
            continue
        public_url(item["resolved"], "registry.npmjs.org")
        sri = item["integrity"]
        check(sri.startswith("sha512-") and len(base64.b64decode(sri[7:], validate=True)) == 64, "npm_integrity")
    return lock


def installed_web(lock, web, cache):
    modules = web / "node_modules"
    rows = json.loads((modules / ".package-lock.json").read_bytes())["packages"]
    check(rows and all(not name or row.get("optional") or name in rows for name, row in lock.items()),
          "npm_missing_package")
    payloads = {}
    for name, row in rows.items():
        check(name in lock and name.startswith("node_modules/") and (web / name).resolve().is_relative_to(modules)
              and (web / name / "package.json").is_file(), "npm_installed_path")
        check(all(row.get(k) == lock[name].get(k) for k in ("version", "integrity", "resolved")), "npm_version")
        if row.get("inBundle"):
            continue
        expected = base64.b64decode(row["integrity"][7:], validate=True).hex()
        path = cache / "_cacache/content-v2/sha512" / expected[:2] / expected[2:4] / expected[4:]
        check(path.resolve(strict=True) == path, "npm_cache_location")
        with path.open("rb") as stream:
            check(hashlib.file_digest(stream, "sha512").hexdigest() == expected, "npm_tarball")
        payloads[expected] = path.stat().st_size
    return {"installed": len(rows), "verified_tarballs": len(payloads), "bytes": sum(payloads.values()),
            "lock_omitted_optional": len(lock) - 1 - len(rows)}


def run_step(report, env, folder, stage, command, cwd=None, timeout=240):
    report["stage"] = stage
    print(stage, flush=True)
    t0 = time.monotonic()
    result = subprocess.run(command, env=env, cwd=cwd or folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW)
    report["checks"][stage] = {"exit_code": result.returncode, "seconds": round(time.monotonic() - t0, 2)}
    if result.returncode:
        report["codes"] = sorted({m.decode("ascii") for m in re.findall(
            rb"\b(?:TS\d{4}|E[A-Z0-9_]{3,32}|[A-Za-z]{2,32}Error)\b", result.stdout)})
        raise ValueError("step_failed")
    return result.stdout


def verify(folder, files, report):
    env, node = clean.environment(folder)
    web, api = folder / "apps/web", folder / "apps/api"
    lock = registry(web)
    npm = node.parent / "node_modules/npm/bin/npm-cli.js"
    py = folder / "venv/Scripts/python.exe"
    profile, tmp, wheels = folder / "profile", folder / "tmp", folder / "wheels"
    for path in (profile, tmp, wheels, profile / "local", profile / "roaming"):
        path.mkdir()
    cache = profile / "npm-cache"
    env.update(LOCALAPPDATA=str(profile / "local"), APPDATA=str(profile / "roaming"), USERPROFILE=str(profile),
               TEMP=str(tmp), TMP=str(tmp), NPM_CONFIG_CACHE=str(cache), NPM_CONFIG_REGISTRY=NPM,
               PIP_NO_CACHE_DIR="1")
    report.update(python=sys.version.split()[0], files=len(files), empty_package_cache=True,
                  origins=["pypi.org", "files.pythonhosted.org", "registry.npmjs.org"])
    run = partial(run_step, report, env, folder)

    for key, cmd in (("node", [node]), ("npm", [node, npm])):
        version = run(key, [*cmd, "--version"], timeout=20).strip()
        check(re.fullmatch(rb"v?\d+\.\d+\.\d+", version), "unexpected_tool_version")
        report[key] = version.decode("ascii")
    run("create_venv", [sys._base_executable, "-I", "-m", "venv", "--copies", folder / "venv"])
    report["stage"] = "public_wheels"
    print(report["stage"], flush=True)
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=5) as pool:
        receipts = list(pool.map(lambda item: download(wheels, item), clean.PINS.items()))
    clean.save(folder / "wheels.json", receipts)
    report["checks"]["public_wheels"] = {"count": len(receipts), "bytes": sum(w["bytes"] for w in receipts),
                                          "seconds": round(time.monotonic() - t0, 2)}
    pins = folder / "verified-requirements.txt"
    with pins.open("x", encoding="ascii", newline="\n") as f:
        for checksum, filename in clean.PINS.items():
            name, version = filename.split("-")[:2]
            f.write(f"{name}=={version} --hash=sha256:{checksum}\n")
    pip = [py, "-I", "-m", "pip", "--disable-pip-version-check", "--no-input", "--no-cache-dir"]
    install = [*pip, "install", "--no-index", "--find-links", wheels, "--only-binary=:all:", "--no-compile"]
    run("pinned_install", [*install, "--require-hashes", "-r", pins])
    requirements = api / "requirements.txt"
    check(all(re.fullmatch(r"[a-zA-Z0-9_-]+(?:\[binary\])?>=\d+(?:\.\d+)*", line)
              for line in requirements.read_text(encoding="utf8").splitlines() if line.strip()), "requirements_changed")
    run("requirements", [*install, "-r", requirements])
    run("pip_check", [*pip, "check"])
    packages = json.loads(run("venv_isolation", [py, "-I", "-c", """
from importlib import metadata
from pathlib import Path
import json, sys
dists = list(metadata.distributions())
root = Path('venv').resolve()
assert Path(sys.prefix).resolve() == root and sys.prefix != sys.base_prefix
assert all(Path(d.locate_file('')).resolve().is_relative_to(root) for d in dists)
print(json.dumps({d.name.lower().replace('-', '_'): d.version for d in dists}))
"""]))
    report["pip"] = packages.pop("pip")
    check(packages == {n.split("-")[0]: n.split("-")[1] for n in clean.PINS.values()}, "distribution_drift")
    report["python_packages"] = len(packages)
    check(not (cache / "_cacache").exists(), "npm_cache_not_empty")
    env["NPM_CONFIG_OFFLINE"] = "false"
    run("npm_ci", [node, npm, "ci", "--prefer-online", "--ignore-scripts", "--no-audit", "--no-fund",
                   "--cache", cache, "--registry", NPM], cwd=web, timeout=600)
    env["NPM_CONFIG_OFFLINE"] = "true"
    report["stage"] = "verify_tarballs"
    report["npm_packages"] = installed_web(lock, web, cache)
    run("web_build", [node, npm, "run", "build"], cwd=web)
    run("practice", [py, "-I", api / "scripts/demo_web.py", "--check", "--practice"], cwd=api)
    browser_checks(folder, files, report)


def browser_checks(folder, files, report):
    # System Edge requires real Windows profile paths. Never use them for
    # dependency installation. Playwright launches its own temporary profile.
    env, _ = clean.environment(folder)
    env.update(NPM_CONFIG_CACHE=str(folder / "profile/npm-cache"), PIP_NO_CACHE_DIR="1")
    py, api = folder / "venv/Scripts/python.exe", folder / "apps/api"
    run = partial(run_step, report, env, folder)
    out = run("browser_smoke", [py, "-I", api / "scripts/smoke_web.py", "--output", folder / "screens"],
              cwd=api, timeout=420)
    check(b"PASS:" in out, "smoke_incomplete")
    report["screens"] = sorted(p.name for p in (folder / "screens").glob("*.png"))
    for width in (390, 1440):
        exported = folder / "screens" / f"paired-{width}.json"
        result = json.loads(run(f"replay_{width}", [py, "-I", "-S", api / "app/monitor/paired_stats.py", exported]))
        check(result["verified"] and result["origin"] == "practice" and result["units"] == 64, "invalid_replay")
    report["stage"] = "verify_sources"
    check(all(clean.digest(folder / n) == h for n, h in files.items()), "snapshot_mutation")
    report["source_drift"] = [n for n, h in files.items() if not (clean.ROOT / n).is_file()
                              or clean.digest(clean.ROOT / n) != h]
    report["stage"] = "snapshot_only" if report["source_drift"] else "complete"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepared", help="a previously captured clean uncached-<12 hex> snapshot without dependencies")
    parser.add_argument("--sha256", help="expected SHA-256 of the prepared sources.json")
    args = parser.parse_args()
    if sys.platform != "win32" or sys.version_info[:2] != (3, 14) or sys.maxsize < 2**32:
        parser.error("use Windows x64 CPython 3.14")
    if BASE.resolve() != BASE or bool(args.prepared) != bool(args.sha256):
        parser.error("invalid snapshot arguments")
    if args.prepared:
        check(re.fullmatch("uncached-[a-f0-9]{12}", args.prepared), "snapshot_name")
        folder = BASE / args.prepared
        expected = args.sha256
    else:
        folder = BASE / ("uncached-" + uuid4().hex[:12])
        folder.mkdir(parents=True)
        clean.copy_sources(folder)
        expected = clean.digest(folder / "sources.json")
    print(folder.name, flush=True)
    check(folder.resolve(strict=True) == folder, "snapshot_redirect")
    files = validate_sources(folder, expected)
    report = {"checks": {}, "stage": "snapshot", "sources_sha256": expected}
    try:
        verify(folder, files, report)
    except (OSError, ValueError, LookupError, subprocess.SubprocessError) as exc:
        reason = str(exc)
        report["failure"] = reason if type(exc) is ValueError and re.fullmatch(r"[a-zA-Z0-9_]{1,90}", reason) else type(exc).__name__
    finally:
        clean.save(folder / "verification.json", report)
        print(json.dumps(report, indent=2, ensure_ascii=True))
    return int(report["stage"] != "complete")


if __name__ == "__main__":
    sys.exit(main())
