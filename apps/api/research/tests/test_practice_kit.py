"""Test the transfer kit using isolated, non-executable sample files."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import package_practice as package, practice_launcher as boot


class KitTest(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.temp / "练习"
        self.root.mkdir()
        self.files = {name: b"placeholder" for name in boot.REQUIRED}
        for name, content in self.files.items():
            p = self.root / name
            p.parent.mkdir(exist_ok=True, parents=True)
            p.write_bytes(content)
        self.manifest = self.root / "sources.json"
        self.index = package.hashed(self.files)
        self.manifest.write_text(json.dumps(self.index), encoding="utf-8")
        self.enterContext(patch.object(boot, "ROOT", self.root))
        self.enterContext(patch.object(boot, "STATE", self.root / ".practice"))
        self.enterContext(redirect_stdout(StringIO()))

    def test_clean_and_second_start(self):
        self.assertEqual(boot.verify(), self.index)
        boot.STATE.mkdir()
        (boot.STATE / "other").write_bytes(b"unrelated")
        self.assertEqual(boot.verify(), self.index)
        with patch.object(boot, "postgres", side_effect=AssertionError), patch.object(
                sys, "argv", ["launcher", "--verify-only"]):
            boot.main()

    def test_missing_extra_modified_or_unknown(self):
        target = self.root / "apps/web/dist/index.html"
        target.write_bytes(b"different")
        with self.assertRaises(ValueError):
            boot.verify()
        target.write_bytes(self.files["apps/web/dist/index.html"])
        (self.root / ".env").write_bytes(b"")
        with self.assertRaises(ValueError):
            boot.verify()

    def test_wrong_and_duplicate_keys(self):
        for key in ("../unexpected", "practice_launcher.py"):
            self.manifest.write_text(json.dumps(self.index)[:-1] + ', "' + key + '": "bad"}', encoding="utf8")
            with self.assertRaises(ValueError):
                boot.verify()
        self.manifest.write_text("{}", encoding="utf8")
        with self.assertRaises(ValueError):
            boot.verify()

    def test_locked_file_set_in_build(self):
        with patch.object(package.clean, "SOURCES", {"apps/api": "test.txt"}):
            file = self.root / "apps/api/test.txt"
            file.write_bytes(b"fixture")
            raw = json.dumps({"apps/api/test.txt": boot.digest(file)}).encode()
            self.manifest.write_bytes(raw)
            report = dict(stage="complete", source_drift=[], sources_sha256=boot.digest(self.manifest),
                          checks={name: {"exit_code": 0} for name in ("web_build", "browser_smoke")})
            (self.root / "verification.json").write_text(json.dumps(report), encoding="utf8")
            (self.root / "apps/web/dist/assets").mkdir()
            (self.root / "apps/web/dist/assets/a.js").write_bytes(b"fixture")
            self.assertEqual(len(package.snapshot(self.root)), 3)
            file.write_bytes(b"change")
            with self.assertRaises(ValueError):
                package.snapshot(self.root)
            file.write_bytes(b"fixture")
            (self.root / "apps/web/dist/.env").write_bytes(b"")
            with self.assertRaises(ValueError):
                package.snapshot(self.root)

    def test_pack_reads_back_and_never_replaces(self):
        target = self.temp / "practice.zip"
        package.pack(self.files, target)
        with ZipFile(target) as z:
            self.assertEqual({k: z.read(k) for k in z.namelist()}, self.files)
        with self.assertRaises(ValueError):
            package.pack(self.files, target)

    def test_excludes_secrets(self):
        item = self.temp / "config"
        item.write_bytes(b"api_key = '" + b"z" * 20 + b"'")
        with self.assertRaises(ValueError):
            package.checked(item)
        self.assertTrue(package.checked(Path(package.clean.__file__)))
