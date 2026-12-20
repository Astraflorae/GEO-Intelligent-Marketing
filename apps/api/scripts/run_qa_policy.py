"""Run the fixed policy regression using the original offline generator."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve()
sys.path.insert(0, str(SCRIPT.parents[1]))
from scripts import score_qa_generation as score

run = score.run
HERE = run.HERE.parent / "qa_policy"
REV = "fd2ab1c1a6094a2980313787b0ccab34d3218b0f"
STAGE = "policy"


def plan():
    # Reuse the original metadata without changing the historical stage registry.
    return dict(header=dict(run.header("after"), stage=STAGE, application=REV),
                supplement=run.replay.digest(HERE / "protocol.md"),
                launcher=run.replay.digest(SCRIPT))


def execute(folder):
    folder.mkdir(exist_ok=False)
    score.save(folder / "plan.json", plan())
    with TemporaryDirectory(prefix="geo-policy-") as root:
        archive = Path(root) / "app.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", archive, REV, "apps/api/app",
                        "apps/api/alembic", "apps/api/alembic.ini"], cwd=run.replay.ROOT, check=True)
        with ZipFile(archive) as z:
            z.extractall(root)
        target = Path(root) / "apps/api"
        with run.cluster() as env:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=target, env=env, check=True)
            subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", SCRIPT, "--worker", "--output", folder],
                           cwd=target, env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    dest = args.output.resolve()
    if args.worker:
        run.require(score.read(dest / "plan.json") == plan(), "changed protocol")
        run.REVISIONS[STAGE] = REV
        run.require(run.header(STAGE) == plan()["header"], "unexpected run header")
        run.generate(STAGE, dest / "policy.jsonl")
    else:
        execute(dest)
