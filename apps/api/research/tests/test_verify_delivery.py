"""In-memory checks only. Never unpack incoming ZIPs."""
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import verify_delivery as vd


def archive(entries, manifest=None):
    buf = BytesIO()
    if manifest is None:
        manifest = json.dumps({path: vd.digest(data) for path, data in entries.items()})
    with zipfile.ZipFile(buf, "w") as z:
        for path, data in entries.items():
            z.writestr(path, data)
        z.writestr("SHA256.json", manifest)
    return zipfile.ZipFile(buf)


class DeliveryTests(unittest.TestCase):
    def test_web_build_matches_exact_file_set_and_bytes(self):
        data = {"index.html": b"entry", "assets/index.js": b"script", "assets/style.css": b"style"}
        expected = {"project/apps/web/dist/" + k: vd.digest(v) for k, v in data.items()}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "assets").mkdir()
            for key, value in data.items():
                (folder / key).write_bytes(value)
            self.assertEqual(vd.check_web_build(folder, {**expected, "project/README.md": "other"}), 3)
            with self.assertRaisesRegex(ValueError, "no complete"):
                vd.check_web_build(folder, {})
            with self.assertRaisesRegex(ValueError, "missing web"):
                vd.check_web_build(folder, {**expected, "project/apps/web/dist/other.js": vd.digest(b"")})
            (folder / "assets/style.css").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "bytes differ"):
                vd.check_web_build(folder, expected)
            (folder / "assets/style.css").write_bytes(data["assets/style.css"])
            (folder / "leftover.js").write_bytes(b"old")
            with self.assertRaisesRegex(ValueError, "unexpected web"):
                vd.check_web_build(folder, expected)

    def test_scoped_qa_is_required_only_for_newer_application(self):
        self.assertEqual(vd.check_scoped_qa(None, {"11-双行业逐题核查.html": "old"}), 0)
        for marker in (vd.SCOPE_PAGE, "project/apps/api/app/qa/scoped_facts.py",
                       vd.SCOPE_ROOT + "after.json"):
            with self.assertRaisesRegex(ValueError, "incomplete scoped QA"):
                vd.check_scoped_qa(None, {marker: "present"})

    def test_scoped_qa_records_and_inputs_are_bound_to_the_viewer(self):
        from scripts.scoped_qa_view import render
        root = Path(__file__).resolve().parents[4]
        data = {"project/" + name: (root / name).read_bytes() for name in (
            "apps/api/scripts/check_scoped_qa.py", "apps/api/scripts/scoped_qa_view.py",
            "apps/api/app/qa/scoped_facts.py", "apps/api/app/knowledge/warranty.py",
            "research/reports/scoped_qa.md", "research/fixtures/scoped_qa/before.json",
            "research/fixtures/scoped_qa/after.json", "research/fixtures/constraint_dev/dining.json",
            "research/fixtures/constraint_dev/mouse.json")}
        data[vd.SCOPE_PAGE] = render().encode()
        with archive(data) as bundle:
            self.assertEqual(vd.check_scoped_qa(bundle, vd.check_archive(bundle)), 24)
        for key in (vd.SCOPE_PAGE, vd.SCOPE_ROOT + "before.json", vd.SCOPE_ROOT + "after.json",
                    "project/apps/api/scripts/check_scoped_qa.py",
                    "project/research/fixtures/constraint_dev/dining.json"):
            with self.subTest(key=key), archive({**data, key: b"{}"}) as altered:
                with self.assertRaisesRegex(ValueError, "scoped QA"):
                    vd.check_scoped_qa(altered, vd.check_archive(altered))

    def test_legacy_delivery_and_missing_new_study(self):
        self.assertEqual(vd.check_constraints(None, {"03-实验复算.zip": "old"}), 0)
        for marker in ("11-双行业逐题核查.html", "12-双行业陈述核查.zip",
                       "project/apps/api/app/degeo/product_scope.py"):
            with self.assertRaisesRegex(ValueError, "missing claim"):
                vd.check_constraints(None, {marker: "present"})

    def test_nested_claim_chain_matches_the_fixed_observations(self):
        root = Path(__file__).resolve().parents[4] / "research/fixtures"
        entries = {"双行业逐题核查.html": b"viewer"}
        for folder, observations in (("constraint_dev", "answers.jsonl"), ("constraint_probe", "responses.jsonl")):
            for name in ("summary.json", "plan.json", observations):
                entries[f"research/fixtures/{folder}/{name}"] = (root / folder / name).read_bytes()
        def run():
            with archive(entries) as nested:
                data = {"12-双行业陈述核查.zip": nested.fp.getvalue(), "11-双行业逐题核查.html": b"viewer"}
            data.update({"project/" + name: raw for name, raw in entries.items()})
            with archive(data) as outer:
                return vd.check_constraints(outer, vd.check_archive(outer))
        self.assertEqual(run(), len(entries))
        name = "research/fixtures/constraint_probe/responses.jsonl"
        rows = entries[name].splitlines()
        last = json.loads(rows.pop())
        last["elapsed_ms"] += 1
        entries[name] = b"\n".join([*rows, json.dumps(last).encode()])
        with self.assertRaisesRegex(ValueError, "response changed"):
            run()

    def test_manifest_and_case_collisions(self):
        with archive({"项目/说明.txt": b"ok"}) as z:
            self.assertEqual(vd.check_archive(z), {"项目/说明.txt": vd.digest(b"ok")})
        for name in ("../outside", "/x", "c:/x", "private/x", ".Git/x", "x//y", "x.", "A.TXT"):
            with self.subTest(path=name), archive({"a.txt": b"ok", name: b"x"}) as z:
                with self.assertRaisesRegex(ValueError, "member"):
                    vd.check_archive(z)

    def test_no_untracked_or_tampered_members(self):
        for raw in ('{}', '{"a":"wrong"}', '{"a":"1","a":"2"}'):
            with self.subTest(raw=raw), archive({"a": b"content"}, raw) as z:
                with self.assertRaises(ValueError):
                    vd.check_archive(z)

    def test_source_receipts_must_agree(self):
        source = b"example"
        manifest = json.dumps({"app.py": vd.digest(source)}).encode()
        receipt = dict(stage="complete", source_drift=[], files=1, sources_sha256=vd.digest(manifest),
                       screens=["a.png"], checks={k: {"exit_code": 0} for k in
                       ("web_build", "browser_smoke", "pinned_install", "pip_check", "npm_ci",
                        "practice", "replay_390", "replay_1440", "public_wheels")})
        files = {"project/app.py": source, "checks/sources.json": manifest, "checks/screens/a.png": b"demo",
                 "checks/verification.json": json.dumps(dict(receipt, offline=True)).encode()}
        key = "checks/uncached/verification.json"
        for change in ({}, {"stage": "snapshot_only"}, {"files": 2}, {"source_drift": ["app.py"]},
                       {"sources_sha256": "different"}, {"checks": {}}):
            files[key] = json.dumps({**receipt, "empty_package_cache": True, **change}).encode()
            with self.subTest(change=change), archive(files) as z:
                members = vd.check_archive(z)
                if change:
                    with self.assertRaises(ValueError):
                        vd.check_sources(z, members)
                else:
                    self.assertEqual(vd.check_sources(z, members), 1)

    def test_transport_hash_before_opening(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "untouched.zip"
            path.write_bytes(b"not an archive")
            with self.assertRaisesRegex(ValueError, "archive checksum"):
                vd.verify(path, "0" * 64)


if __name__ == "__main__":
    unittest.main()
