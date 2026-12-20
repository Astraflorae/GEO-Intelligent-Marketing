"""Verify the archived 24-question scoped QA report without Git or a model.

Run with python -I -B -X utf8 apps/api/scripts/replay_scoped_archive.py.
Only the three changed QA modules are archived. The original worker fingerprints
all imported application sources, so drift in shared dependencies fails verification.
"""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

API = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API))
from scripts import check_scoped_qa as replay
from scripts.isolated_check import cluster

FIXTURE = replay.ROOT / "research/fixtures/scoped_qa"
REVISION = "aabd69f50c8b15d70e40e648924e8932e2aec009"
REPORT_SHA256 = "42413e8e6ceb394dbad0d720a2e5f6a60e35880425f6ccb84305ff81e40cc6a5"
SOURCE_SHA256 = {
    "grounding.py": "58e2a26d2bd0d2eff174828f88694de9438650e7b3c7b8cc806cd37da8c56b46",
    "service.py": "8dc15307ea1ab53e4374485f9b1944b099160468ce5e258de8059fa335c87345",
    "scoped_facts.py": "7e0dc5a860327632a7d22a4350e12be75be3b8bc46380edc6a3f26cda621700f",
}


def stage(target: Path) -> None:
    # Exclude local configuration, caches and compiled bytecode.
    for directory in ("app", "alembic"):
        for source in (API / directory).rglob("*.py"):
            destination = target / source.relative_to(API)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
    shutil.copyfile(API / "alembic.ini", target / "alembic.ini")
    archive = FIXTURE / f"source_{REVISION[:7]}"
    for name, checksum in SOURCE_SHA256.items():
        destination = target / "app/qa" / name
        shutil.copyfile(archive / f"{name}.txt", destination)
        replay.require(replay.digest(destination) == checksum, f"archived source mismatch: {name}")


def main() -> None:
    path = FIXTURE / "after.json"
    replay.require(replay.digest(path) == REPORT_SHA256, "archived after.json changed")
    expected = json.loads(path.read_text(encoding="utf-8"))
    replay.require(replay.digest(replay.SCRIPT) == expected["script"], "replay worker changed")
    for name, checksum in expected["inputs"].items():
        replay.require(replay.digest(replay.BASE / name) == checksum, f"input changed: {name}")

    with tempfile.TemporaryDirectory(prefix="geo-scope-archive-") as folder:
        target = Path(folder) / "apps/api"
        output = Path(folder) / "result.json"
        stage(target)
        with cluster() as env:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                           cwd=target, env=env, check=True)
            subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", replay.SCRIPT, "--worker", output],
                           cwd=target, env=env, check=True)
        # The historical run labeled this snapshot "current". Preserve that label.
        report = dict(version="current", **json.loads(output.read_text(encoding="utf-8")))
    replay.require(report == expected, "archived scoped QA replay mismatch")
    print(json.dumps(dict(archive_verified=True, revision=REVISION, questions=len(report["rows"]),
                          counts=report["counts"]), ensure_ascii=False))


if __name__ == "__main__":
    main()
