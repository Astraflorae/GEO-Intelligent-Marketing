"""Run one development regression from a pinned Git archive."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parents[1]))
from scripts import run_qa_transfer as base

HERE = base.HERE.parent / "qa_orders"
REV = "b3700478431ad8c6df5ce19d083c7c37530a576e"


def plan():
    return dict(orders=dict(base.header("later"), stage="orders", application=REV),
                wrapper=base.replay.digest(SCRIPT), protocol=base.replay.digest(HERE / "protocol.md"))


def execute(dest):
    base.documents()
    meta = plan()
    dest.mkdir(exist_ok=False)
    (dest / "plan.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8", newline="\n")
    with tempfile.TemporaryDirectory(prefix="geo-orders-") as folder:
        archive = Path(folder) / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", archive, REV, "apps/api/app",
                        "apps/api/alembic", "apps/api/alembic.ini"], cwd=base.replay.ROOT, check=True)
        with ZipFile(archive) as z:
            z.extractall(folder)
        target = Path(folder) / "apps/api"
        with base.cluster() as env:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=target, env=env, check=True)
            subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", SCRIPT, "--worker", "--output",
                            dest / "orders.jsonl"], cwd=target, env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.worker:
        base.REVISIONS["orders"] = REV
        base.generate("orders", args.output.resolve())
    else:
        execute(args.output.resolve())
