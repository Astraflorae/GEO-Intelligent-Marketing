"""Fresh installer contracts, using tiny in-memory packages and no network."""
import base64
import hashlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "apps/api/scripts"))
import reproduce_uncached as install


class UncachedTests(unittest.TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory(prefix="uncached-test-")
        self.addCleanup(sandbox.cleanup)
        self.root = Path(sandbox.name).resolve()
        self.payload = b"fake wheel"
        self.alias = "example-1.2.3-py3-none-any.whl"
        self.name = "example-1.2.3-py3-none-win_amd64.whl"
        self.checksum = hashlib.sha256(self.payload).hexdigest()
        self.row = dict(filename=self.name, packagetype="bdist_wheel",
                        url="https://files.pythonhosted.org/packages/" + self.name,
                        digests={"sha256": self.checksum}, yanked=False, size=len(self.payload))

    def acquire(self, payload):
        with patch.object(install.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = [io.BytesIO(json.dumps({"urls": [self.row]}).encode()),
                                                    io.BytesIO(payload)]
            return install.download(self.root, (self.checksum, self.alias))

    def test_cache_alias_resolves_by_bytes_and_release(self):
        receipt = self.acquire(self.payload)
        self.assertEqual(receipt["file"], self.name)
        self.assertEqual(receipt["cache_alias"], self.alias)
        self.assertEqual((self.root / self.name).read_bytes(), self.payload)
        self.assertFalse((self.root / self.alias).exists())

    def test_stale_published_metadata_or_ambiguous_wheel(self):
        for row in [dict(yanked=True), dict(filename="not_the_package-1.2.3-py3-none-any.whl"),
                    dict(filename="../" + self.name), dict(digests={"sha256": "0" * 64}),
                    dict(size=0), dict(packagetype="sdist"), dict(url="https://files.pythonhosted.org/other")]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                install.release_wheel({"urls": [{**self.row, **row}]}, self.alias, self.checksum)
        with self.assertRaises(ValueError):
            install.release_wheel({"urls": [self.row, self.row]}, self.alias, self.checksum)

    def test_reject_unexpected_origins(self):
        for url in ("http://registry.npmjs.org/a", "https://registry.npmjs.org.example/a",
                    "https://registry.npmjs.org/a?private", "https://registry.npmjs.org/a#x",
                    "https://registry.npmjs.org/../a"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                install.public_url(url, "registry.npmjs.org")
        with self.assertRaises(ValueError):
            install.NoRedirect().redirect_request(None)

    def test_payload_size_and_content_verified_before_write(self):
        for payload in (b"x", b"x" * len(self.payload), self.payload + b"x"):
            with self.assertRaisesRegex(ValueError, "wheel_content"):
                self.acquire(payload)
            self.assertEqual(list(self.root.iterdir()), [])

    def test_whitelist_rejects_contaminated_or_changed_snapshot(self):
        with patch.object(install.clean, "SOURCES", {"sub": "entry.py"}):
            path = self.root / "sub/entry.py"
            path.parent.mkdir()
            path.write_bytes(b"pass")
            records = {"sub/entry.py": install.clean.digest(path)}
            manifest = self.root / "sources.json"
            install.clean.save(manifest, records)
            expected = install.clean.digest(manifest)
            self.assertEqual(install.validate_sources(self.root, expected), records)
            with self.assertRaisesRegex(ValueError, "snapshot_digest"):
                install.validate_sources(self.root, "invalid")
            path.write_bytes(b"drift")
            with self.assertRaisesRegex(ValueError, "snapshot_content"):
                install.validate_sources(self.root, expected)
            (self.root / ".env").touch()
            with self.assertRaisesRegex(ValueError, "unexpected_files"):
                install.validate_sources(self.root, expected)

    def test_npm_fresh_cache_checked_against_independent_lock(self):
        sha = hashlib.sha512(self.payload)
        encoded = base64.b64encode(sha.digest()).decode("ascii")
        item = dict(version="1", integrity="sha512-" + encoded, resolved=install.NPM + "example/-/example-1.tgz")
        deps = {"node_modules/example": item}
        modules = self.root / "node_modules"
        (modules / "example").mkdir(parents=True)
        (modules / "example/package.json").write_text("{}", encoding="utf8")
        for path in (self.root / "package-lock.json", modules / ".package-lock.json"):
            install.clean.save(path, {"packages": deps})
        lock = install.registry(self.root)
        key = sha.hexdigest()
        archive = self.root / "_cacache/content-v2/sha512" / key[:2] / key[2:4] / key[4:]
        archive.parent.mkdir(parents=True)
        archive.write_bytes(self.payload)
        report = install.installed_web({"": {}, **lock}, self.root, self.root)
        self.assertEqual(report["verified_tarballs"], 1)
        with self.assertRaisesRegex(ValueError, "npm_missing_package"):
            install.installed_web({**lock, "node_modules/missing": item}, self.root, self.root)
        with self.assertRaisesRegex(ValueError, "npm_version"):
            install.installed_web({"node_modules/example": {**item, "version": "2"}}, self.root, self.root)
        archive.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "npm_tarball"):
            install.installed_web(lock, self.root, self.root)


if __name__ == "__main__":
    unittest.main()
