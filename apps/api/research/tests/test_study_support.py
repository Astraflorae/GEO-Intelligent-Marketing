"""Inspect public source and synthetic fixtures. Never extract or execute ZIP contents."""

import ast
from importlib.util import resolve_name
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api"))
from scripts import benchmark_retrieval as benchmark, package_study as package
from scripts import retrieval_support as support, verify_delivery as verify


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode()


def hashes(files):
    return {name: verify.digest(data) for name, data in files.items()}


def with_index(files):
    record = json.loads(files[verify.RETRIEVAL + "result_v8.json"])
    index = verify.v8_source_index(record, hashes(files))
    return {**files, verify.V8_INDEX: encoded(index)}


def previous_v8(files):
    """Model the original package format, with measured sources in apps/api."""
    legacy = {k: v for k, v in files.items()
              if k not in (verify.V8_INDEX, verify.POST_V8_SOURCE) and not k.startswith(verify.V8_HISTORY)}
    for path in verify.V8_COPIES:
        legacy["apps/api/" + path] = files[verify.V8_COPY_ROOT + path]
    return legacy


def fixture(latest):
    base = verify.RETRIEVAL
    files = {base + name: (ROOT / base / name).read_bytes() for name in ("dining.json", "relevance.json")}
    if latest:
        for name in verify.SUPPORT_FILES:
            if not name.startswith("checks/"):
                files[name] = (ROOT / name).read_bytes()
        labels = json.loads(files[base + "support_v1.json"])
    for n in ((6, 7, 8) if latest else (6,)):
        path = base + f"result_v{n}.json"
        files[path] = (ROOT / path).read_bytes()
        record = json.loads(files[path])
        key = "checks/retrieval.json" if n == 6 else f"checks/retrieval_v{n}.json"
        files[key] = encoded(benchmark.check_result(record))
        if n > 6:
            files[f"checks/retrieval_support_v{n}.json"] = encoded(support.report(record, labels))
        if n == 8:
            for source in record["sources"]:
                path = "apps/api/" + source
                files[path] = (ROOT / path).read_bytes()
            for source in verify.V8_COPIES:
                path = verify.V8_COPY_ROOT + source
                files[path] = (ROOT / path).read_bytes()
            files[verify.POST_V8_SOURCE] = (ROOT / verify.POST_V8_SOURCE).read_bytes()
            files = with_index(files)
    return files


def verify_files(files, latest=False):
    verify.check_retrieval(hashes(files), files.__getitem__, latest=latest)


def as_zip(files):
    data = BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name, contents in files.items():
            archive.writestr(name, contents)
        archive.writestr("SHA256.json", encoded(hashes(files)))
    return data.getvalue()


class LegacyTests(unittest.TestCase):
    def test_v6_retains_original_local_model_inputs(self):
        files = fixture(False)
        verify_files(files)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            verify_files(files, latest=True)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            verify_files({**files, "checks/retrieval_v8.json": b"{}"})
        files["checks/retrieval.json"] = b"{}"
        with self.assertRaisesRegex(ValueError, "v6 summary"):
            verify_files(files)

    def test_only_public_development_inputs_in_package(self):
        names = set(package.eligible()) | {"checks/" + label + ".json" for label in package.CHECKS}
        self.assertTrue(verify.SUPPORT_FILES <= names)
        self.assertEqual({name for name in names if name.startswith(verify.V8_HISTORY)},
                         {verify.V8_COPY_ROOT + path for path in verify.V8_COPIES})
        self.assertTrue(all(name.startswith(("research/fixtures/", "research/reports/", "research/configs/",
                                             "apps/api/", "checks/")) for name in names))
        self.assertEqual(package.CHECKS["retrieval"][-1], verify.RETRIEVAL + "result_v6.json")
        for n in (7, 8):
            for prefix in ("retrieval", "retrieval_support"):
                self.assertEqual(package.CHECKS[f"{prefix}_v{n}"][-1], verify.RETRIEVAL + f"result_v{n}.json")
        self.assertFalse(any("private" in s or ".local/" in s or "wireless_mouse_v1/" in s
                             or "constraint" in s or "/experiments/data/" in s for s in names))

    def test_application_imports_are_available_as_source(self):
        # Offline replay never executes the DB-backed worker imports. Detect
        # missing source references without importing the application itself.
        included = set(package.eligible())
        self.assertIn("apps/api/app/degeo/product_scope.py", included)
        self.assertIn("apps/api/app/monitor/paired_mentions.py", included)
        approved = {folder + "/" + name for folder, files in package.reproduce_clean.SOURCES.items()
                    for name in files.split()}
        for path in sorted(included):
            if path.startswith("apps/api/app/") and not path.startswith("apps/api/app/research/"):
                self.assertIn(path, approved)
            if not path.startswith("apps/api/") or not path.endswith(".py"):
                continue
            parent = ".".join(Path(path).relative_to("apps/api").parent.parts)
            for node in ast.walk(ast.parse((ROOT / path).read_bytes())):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    base = resolve_name("." * node.level + (node.module or ""), parent)
                    modules = [base, *(base + "." + alias.name for alias in node.names)]
                else:
                    continue
                for module in modules:
                    parts = module.split(".")
                    if parts[0] not in {"app", "scripts"}:
                        continue
                    for i in range(1, len(parts) + 1):
                        stem = "apps/api/" + "/".join(parts[:i])
                        for item in (stem + ".py", stem + "/__init__.py"):
                            if (ROOT / item).is_file():
                                self.assertIn(item, included, f"{path} requires {item}")

    def test_diagnosis_replays_remain_historical(self):
        self.assertEqual(len(package.CHECKS), 11)
        self.assertIn("历史观测", package.readme())
        for label in ("diagnosis_before", "diagnosis_after", "diagnosis_combined"):
            command = package.CHECKS[label]
            self.assertEqual(command[:2], ["benchmark_diagnosis.py", "--replay"])
            record = json.loads((ROOT / command[2]).read_bytes())
            self.assertNotIn("app/degeo/product_scope.py", record["sources"])
            saved = record["sources"]["app/monitor/questions.py"]
            current = (ROOT / "apps/api/app/monitor/questions.py").read_bytes()
            self.assertNotEqual(saved, verify.digest(current))

    def test_private_assets_are_never_staged(self):
        for path in (".local/goal/answers.jsonl", ".env.local", "folder/id.key", "model.gguf",
                     "files/ONNX.onnx", "credentials.pem", "main.sqlite3", "private/sheet.json"):
            with self.subTest(path=path), zipfile.ZipFile(BytesIO(as_zip({path: b"dummy"}))) as archive:
                with self.assertRaisesRegex(ValueError, "member"):
                    verify.check_archive(archive)
        with tempfile.TemporaryDirectory() as raw:
            folder = Path(raw).resolve()
            (folder / "unrelated.json").write_text("{}", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "empty"):
                package.create(folder, folder / "leak.zip")
            receipt = dict(protocol="geo-synthetic-reproduction-v1", mode="synthetic", split="dev", model_calls=0,
                           files_sha256={"../external.json": "unused"}, volatile_sha256={})
            with self.assertRaisesRegex(ValueError, "record list"):
                package.collect(folder, receipt)
            self.assertFalse((folder / "leak.zip").exists())


class CurrentStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = fixture(True)

    def test_frozen_reports_and_live_computations_agree(self):
        verify_files(self.files)
        for label, cmd in package.CHECKS.items():
            if label.startswith("retrieval"):
                with self.subTest(label=label):
                    raw = package.run_check(ROOT, cmd)
                    self.assertEqual(verify.canonical(json.loads(raw)),
                                     verify.canonical(json.loads(self.files[f"checks/{label}.json"])))

    def test_legacy_v8_snapshot_still_requires_original_source(self):
        legacy = previous_v8(self.files)
        verify_files(legacy, latest=True)
        for key in verify.V8_COPIES:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "source mismatch"):
                verify_files({**legacy, "apps/api/" + key: b"# changed"})

    def test_all_measured_sources_are_checked_even_with_rewritten_index_and_hashes(self):
        index = json.loads(self.files[verify.V8_INDEX])
        record = json.loads(self.files[verify.RETRIEVAL + "result_v8.json"])
        self.assertEqual(len(index["sources"]), 18)
        self.assertEqual(index["current_only"], {verify.POST_V8_SOURCE: verify.digest(self.files[verify.POST_V8_SOURCE])})
        self.assertEqual(index["sources"].keys(), record["sources"].keys())
        for path, row in index["sources"].items():
            self.assertEqual(row["measured_sha256"], record["sources"][path])
            self.assertEqual(row["current"], "apps/api/" + path)
            self.assertEqual(row["source"], (verify.V8_COPY_ROOT if path in verify.V8_COPIES else "apps/api/") + path)
            with self.subTest(key=path), self.assertRaisesRegex(ValueError, "source mismatch"):
                verify_files(with_index({**self.files, row["source"]: b"# changed"}))

    def test_snapshot_rejects_missing_or_unexpected_copies_and_forged_provenance(self):
        for path in verify.V8_COPIES:
            for prefix in (verify.V8_COPY_ROOT, "apps/api/"):
                with self.subTest(prefix=prefix, path=path), self.assertRaises(ValueError):
                    verify_files({k: v for k, v in self.files.items() if k != prefix + path})
        with self.assertRaisesRegex(ValueError, "unexpected v8"):
            verify_files({**self.files, verify.V8_COPY_ROOT + "extra.py": b""})
        with self.assertRaisesRegex(ValueError, "missing"):
            verify_files({k: v for k, v in self.files.items() if k != verify.V8_INDEX})
        with self.assertRaisesRegex(ValueError, "missing"):
            verify_files({k: v for k, v in self.files.items() if k != verify.POST_V8_SOURCE})
        with self.assertRaisesRegex(ValueError, "unexpected v8"):
            verify_files({**previous_v8(self.files), verify.POST_V8_SOURCE: self.files[verify.POST_V8_SOURCE]})
        for field in ("source", "current", "measured_sha256", "current_sha256"):
            index = json.loads(self.files[verify.V8_INDEX])
            index["sources"]["app/knowledge/service.py"][field] = "../elsewhere"
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "source index mismatch"):
                verify_files({**self.files, verify.V8_INDEX: encoded(index)})

    def test_missing_v7_or_v8_cannot_downgrade_to_legacy(self):
        for path in verify.SUPPORT_FILES:
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "incomplete"):
                verify_files({k: v for k, v in self.files.items() if k != path})
        with self.assertRaisesRegex(ValueError, "missing"):
            verify_files({k: v for k, v in self.files.items() if not k.endswith("result_v6.json")})

    def test_new_manifest_cannot_mask_swapped_checks_or_changed_labels(self):
        for key, replacement in (
            ("checks/retrieval_support_v8.json", self.files["checks/retrieval_support_v7.json"]),
            ("checks/retrieval_v8.json", self.files["checks/retrieval_v7.json"]),
            ("checks/retrieval_v7.json", b"{}"),
            (verify.RETRIEVAL + "result_v7.json", self.files[verify.RETRIEVAL + "result_v8.json"]),
            (verify.RETRIEVAL + "support_v1.json", b"{}"),
            (verify.RETRIEVAL + "dining.json", b"{}"),
            ("apps/api/app/retrieval/dietary.py", b"# another implementation"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_files({**self.files, key: replacement})
        for n in (7, 8):
            key = f"checks/retrieval_support_v{n}.json"
            changed = json.loads(self.files[key])
            changed["methods"]["adaptive"]["ranks"]["3"]["supported_covered"] += 1
            with self.assertRaisesRegex(ValueError, "coverage"):
                verify_files({**self.files, key: encoded(changed)})

    def test_checkout_newlines_do_not_allow_source_edits(self):
        name = "apps/api/app/retrieval/dietary.py"
        lf = self.files[name].replace(b"\r\n", b"\n")
        crlf = lf.replace(b"\n", b"\r\n")
        for version in (lf, crlf):
            verify_files(with_index({**self.files, name: version}))
        for altered in (lf.replace(b"\n", b"\r\n", 1), lf + b"\n", crlf + b"# added code\r\n"):
            with self.assertRaisesRegex(ValueError, "source mismatch"):
                verify_files({**self.files, name: altered})
        self.assertFalse(verify.source_matches({name: "wrong"}, {name: lf}.__getitem__, name, verify.digest(lf)))

    def test_outer_archive_binds_inner_study_and_blocks_downgrade(self):
        # Minimal synthetic in-memory envelopes for format validation only.
        def study(data):
            payload = {**data, "逐题核查.html": b"mock"}
            for name in ("diagnosis_before", "diagnosis_after", "diagnosis_combined", "pilot", "local_llm"):
                payload[f"checks/{name}.json"] = b"{}"
            payload["checks/synthetic.json"] = encoded(dict(mode="synthetic", verified=True,
                                                             model_calls=0, reproduction_hash="test"))
            payload["research/local/synthetic/manifest.json"] = encoded(dict(reproduction_hash="test"))
            return as_zip(payload)

        members = {"project/" + k: v for k, v in hashes(self.files).items() if not k.startswith("checks/")}
        members["05-逐题核查.html"] = verify.digest(b"mock")
        with zipfile.ZipFile(BytesIO(as_zip({"03-实验复算.zip": study(self.files)}))) as outer:
            self.assertGreater(verify.check_study(outer, members), 0)
            for path in ("apps/api/app/retrieval/dietary.py", "apps/api/app/knowledge/service.py",
                         verify.V8_COPY_ROOT + "app/knowledge/service.py"):
                changed = {**members, "project/" + path: verify.digest(b"changed")}
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "application differ"):
                    verify.check_study(outer, changed)
        with zipfile.ZipFile(BytesIO(as_zip({"03-实验复算.zip": study(previous_v8(self.files))}))) as outer:
            with self.assertRaisesRegex(ValueError, "unexpected v8"):
                verify.check_study(outer, members)
        with zipfile.ZipFile(BytesIO(as_zip({"03-实验复算.zip": study(fixture(False))}))) as outer:
            with self.assertRaisesRegex(ValueError, "incomplete"):
                verify.check_study(outer, members)


if __name__ == "__main__":
    unittest.main()
