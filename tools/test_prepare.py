"""Offline contributor workflow checks against isolated module copies."""
import base64
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from module_signature import module_digest
import prepare
import release


class PrepareTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.enterContext(patch.object(prepare, "ROOT", self.root))
        self.enterContext(patch.object(release, "ROOT", self.root))
        (self.root / "LICENSE").write_bytes(b"Project license")
        (self.root / "contracts").mkdir()
        (self.root / "contracts/api-version.txt").write_bytes(b"1\n")
        self.profile = self.root / "tools/unity/modules.json"
        self.profile.parent.mkdir(parents=True)
        self.profile.write_bytes(b'{"packages":{"Can":"CAN_0.2.0"}}')
        self.base = self.root / "modules/CAN_0.2.0"
        (self.base / "src").mkdir(parents=True)
        self.manifest = self.base / "module.json"
        self.signature = self.base / "module.sig"
        self.assets = {"Can.arxml": b"<definition/>", "src/Can.c": b"/* Driver */\r\n"}
        for name, data in self.assets.items():
            (self.base / name).write_bytes(data)
        (self.base / "rules.json").write_bytes(b"[]")
        (self.base / "check.rhai").write_bytes(b"fn validate(ctx) { [] }")
        self.spec = {
            "name": "Can", "version": "0.2.0", "apiVersion": 1, "definition": "Can.arxml",
            "runtime": {"src/Can.c": "runtime/Can.c"}, "rules": "rules.json", "scripts": ["check.rhai"],
            "files": {name: sha256(data).hexdigest() for name, data in self.assets.items()},
        }
        self.manifest.write_bytes((json.dumps(self.spec, indent=2) + "\n").replace("\n", "\r\n").encode("utf-8-sig"))

    def sign_fixture(self):
        key = Ed25519PrivateKey.generate()
        public = base64.b64encode(key.public_key().public_bytes_raw())
        (self.root / "contracts/module-signing.pub").write_bytes(public)
        digest = module_digest(release.contents(self.base, 1))
        self.signature.write_bytes(base64.b64encode(key.sign(f"autobsw-free-module-v1\n{digest}\n".encode())))

    def test_refreshes_only_declared_assets_in_the_selected_version(self):
        other = self.root / "modules/CAN_0.1.0/module.json"
        other.parent.mkdir()
        other.write_bytes(b"untouched")
        (self.base / "src/scratch.c").write_bytes(b"private work")
        for name, data in self.assets.items():
            (self.base / name).write_bytes(data + b"\n")
            self.spec["files"][name] = sha256(data + b"\n").hexdigest()
        result = prepare.prepare("Can")
        self.assertEqual(result, {"package": self.base.name, "signed": False, "updated": list(self.assets)})
        expected = (json.dumps(self.spec, indent=2) + "\n").replace("\n", "\r\n").encode("utf-8-sig")
        self.assertEqual(self.manifest.read_bytes(), expected)
        self.assertFalse(self.signature.exists())
        self.assertEqual(other.read_bytes(), b"untouched")
        self.assertEqual(prepare.prepare("Can")["updated"], [])

    def test_signature_protects_unchanged_and_modified_modules(self):
        self.sign_fixture()
        original, signature = self.manifest.read_bytes(), self.signature.read_bytes()
        self.assertTrue(prepare.prepare("Can")["signed"])
        for relative in ("rules.json", "check.rhai", "src/Can.c"):
            with self.subTest(path=relative):
                path = self.base / relative
                data = path.read_bytes()
                path.write_bytes(data + b"\n")
                with self.assertRaisesRegex(ValueError, "manually remove modules/CAN_0.2.0/module.sig"):
                    prepare.prepare("Can")
                self.assertEqual(self.manifest.read_bytes(), original)
                self.assertEqual(self.signature.read_bytes(), signature)
                path.write_bytes(data)

    def test_rejects_unlisted_and_redirected_packages(self):
        for name in ("../Can", "Os", "CAN_0.2.0"):
            with self.assertRaisesRegex(ValueError, "Unknown public module"):
                prepare.prepare(name)
        for folder in ("../CAN_0.2.0", "OS_0.2.0", "C:/CAN_0.2.0"):
            self.profile.write_bytes(json.dumps({"packages": {"Can": folder}}).encode())
            with self.assertRaisesRegex(ValueError, "Invalid package directory"):
                prepare.prepare("Can")

    def test_invalid_asset_or_validator_cannot_partially_update_manifest(self):
        (self.base / "Can.arxml").write_bytes(b"new")
        for name in ("../outside.c", "src/missing.c", "src/secret.key", "src/CAN.c"):
            with self.subTest(name=name):
                spec = {**self.spec, "files": {**self.spec["files"], name: ""}}
                original = json.dumps(spec).encode()
                self.manifest.write_bytes(original)
                with self.assertRaises((ValueError, OSError)):
                    prepare.prepare("Can")
                self.assertEqual(self.manifest.read_bytes(), original)
        self.manifest.write_bytes(json.dumps(self.spec).encode())
        (self.base / "check.rhai").write_bytes(b"")
        with self.assertRaisesRegex(ValueError, "validation script"):
            prepare.prepare("Can")
        self.assertEqual(json.loads(self.manifest.read_bytes()), self.spec)

    def test_concurrent_signing_stops_replacement(self):
        original = self.manifest.read_bytes()
        (self.base / "src/Can.c").write_bytes(b"changed")

        def sign_during_check(files):
            self.signature.write_bytes(b"concurrent signature")
            return module_digest(files)

        with patch.object(prepare, "module_digest", side_effect=sign_during_check):
            with self.assertRaisesRegex(ValueError, "changed during preparation"):
                prepare.prepare("Can")
        self.assertEqual(self.manifest.read_bytes(), original)
        self.assertEqual(self.signature.read_bytes(), b"concurrent signature")


if __name__ == "__main__":
    unittest.main()
