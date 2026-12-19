"""Run integration tests on a fresh local PostgreSQL cluster, never the operator's database."""

from __future__ import annotations

import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

API = Path(__file__).resolve().parents[1]
ROOT = API.parents[1]
LOCAL_PG = ROOT / ".local" / "pgsql" / "bin"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def pg_tool(name: str) -> str:
    binary = name + (".exe" if os.name == "nt" else "")
    folder = Path(os.getenv("GEO_TEST_PG_BIN", str(LOCAL_PG)))
    if (folder / binary).is_file():
        return str(folder / binary)
    path = shutil.which(binary)
    if not path:
        raise SystemExit(f"找不到 {name}，请将 GEO_TEST_PG_BIN 指向 PostgreSQL 的 bin 目录。")
    return path


def clean_env() -> dict[str, str]:
    inherited = {
        "PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT",
        "TEMP", "TMP", "TMPDIR", "USERPROFILE", "USERNAME", "APPDATA",
        "LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "HOME", "LANG", "USER",
        "LD_LIBRARY_PATH", "TZ",
    }
    env = {k: v for k, v in os.environ.items() if k.upper() in inherited}
    env.update(PYTHONUTF8="1", GEO_ISOLATED="1", GEO_SKIP_EMBED="1", GEO_SKIP_OCR="1",
               HF_HUB_OFFLINE="1", PYTHONIOENCODING="utf-8")
    if path := os.getenv("GEO_TEST_GONGNIU_EXPORT"):
        env["GEO_TEST_GONGNIU_EXPORT"] = str(Path(path).resolve(strict=True))
    if os.getenv("GEO_LIVE_CRAWL") == "1":
        env["GEO_LIVE_CRAWL"] = "1"
    return env


def _start_postgres(ctl: list, data: Path, env: dict[str, str]) -> int:
    # The kernel cannot reserve an ephemeral port for pg_ctl once our socket
    # closes. Pick it after initdb, and retry only a diagnosed bind failure.
    for attempt in range(3):
        port = free_port()
        log = data.parent / f"pg-{attempt}.log"
        with (data / "postgresql.conf").open("a", encoding="ascii") as config:
            config.write(f"\nlisten_addresses = '127.0.0.1'\nport = {port}\nunix_socket_directories = ''\n")
        try:
            subprocess.run([*ctl, "start", "-l", log], env=env, check=True)
            return port
        except subprocess.CalledProcessError:
            diagnostic = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
            print(diagnostic, file=sys.stderr)
            if (attempt == 2 or (data / "postmaster.pid").exists()
                    or 'could not bind IPv4 address "127.0.0.1"' not in diagnostic
                    or "could not create any TCP/IP sockets" not in diagnostic):
                raise
    raise RuntimeError("PostgreSQL did not start")


@contextmanager
def cluster():
    """Create the database from scratch and only stop the server we started."""
    initdb, pg_ctl = pg_tool("initdb"), pg_tool("pg_ctl")
    env = clean_env()
    name = "geo_isolated"
    password = secrets.token_hex(24)
    with tempfile.TemporaryDirectory(prefix="geo-check-") as tmp:
        base = Path(tmp)
        data = base / "data"
        pw = base / "init.pw"
        pw.write_text(password + "\n", encoding="ascii")
        pw.chmod(0o600)
        subprocess.run([initdb, "-D", data, "-U", name, "-A", "scram-sha-256",
                        "--pwfile", pw, "--no-locale", "-E", "UTF8"],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        pw.unlink()
        ctl = [pg_ctl, "-D", data, "-w"]
        port = _start_postgres(ctl, data, env)
        try:
            print(f"Fresh disposable PostgreSQL on 127.0.0.1:{port}", flush=True)
            yield dict(env, DATABASE_URL=f"postgresql+psycopg://{name}:{password}@127.0.0.1:{port}/postgres")
        finally:
            subprocess.run([*ctl, "stop", "-m", "fast"], env=env, check=True)


if __name__ == "__main__":
    with cluster() as isolated:
        subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                       cwd=API, env=isolated, check=True)
        result = subprocess.run([sys.executable, "-m", "pytest", "-q", *(sys.argv[1:] or ["tests"])],
                                cwd=API, env=isolated)
    sys.exit(result.returncode)
