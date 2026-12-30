"""Exercise the public release command without Git, AutoBsw or external modules."""
import base64
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def sign(base, private_key):
    """Construct an independent test vector using the package's original file bytes."""
    manifest = (base / "module.json").read_bytes()
    spec = json.loads(manifest)
    digest = hashlib.sha256(manifest).hexdigest()
    if spec.get("rules") or spec.get("scripts"):
        rules = (base / spec["rules"]).read_bytes() if spec.get("rules") else b"[]"
        rule_hash = hashlib.sha256(rules).hexdigest()
        for path in spec.get("scripts", []):
            script = hashlib.sha256((base / path).read_bytes()).hexdigest()
            rule_hash = hashlib.sha256(f"{rule_hash}:{path}:{script}".encode()).hexdigest()
        digest = hashlib.sha256(f"{digest}:{rule_hash}".encode()).hexdigest()
    signature = private_key.sign(b"autobsw-free-module-v1\n" + digest.encode("ascii") + b"\n")
    write(base / "module.sig", base64.b64encode(signature) + b"\n")


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dist = self.root / "dist"
        (self.root / "tools").mkdir()
        for script in ("release.py", "module_signature.py"):
            shutil.copyfile(Path(__file__).with_name(script), self.root / "tools" / script)
        self.key = Ed25519PrivateKey.generate()
        public = self.key.public_key().public_bytes_raw()
        write(self.root / "contracts/module-signing.pub", base64.b64encode(public) + b"\n")
        write(self.root / "contracts/api-version.txt", b"1\n")
        write(self.root / "LICENSE", b"Project license")
        self.base = self.module("Os", "0.1.0")
        self.spec = json.loads((self.base / "module.json").read_bytes())

    def module(self, name, version):
        base = self.root / "modules" / f"{name.upper()}_{version}"
        assets = {"def.arxml": b"<AR-PACKAGE/>", "src/main.c": b"void start(void) {}\n",
                  "templates/config.j2": b"/* Config */\n"}
        spec = {
            "name": name, "version": version, "apiVersion": 1, "definition": "def.arxml",
            "files": {k: hashlib.sha256(v).hexdigest() for k, v in assets.items()},
            "templates": {"templates/config.j2": "generated/{instance}.h"},
            "runtime": {"src/main.c": "runtime/main.c"},
            "rules": "rules.json", "scripts": ["validation/check.rhai"],
        }
        for key, data in assets.items():
            write(base / key, data)
        write(base / "module.json", json.dumps(spec).encode())
        write(base / "rules.json", b"[]")
        write(base / "validation/check.rhai", b"fn validate(ctx) { [] }")
        sign(base, self.key)
        return base

    def release(self, *args, error=None):
        result = subprocess.run([sys.executable, "-B", "tools/release.py", *args],
                                cwd=self.root, capture_output=True, text=True)
        if error is None:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn(error, result.stderr)
            self.assertEqual(list(self.dist.glob("*")), [])
        return result.stdout

    def test_unsigned_worktree_is_checkable_but_not_releasable(self):
        (self.base / "module.sig").unlink()
        report = json.loads(self.release("--check"))
        self.assertEqual(report, {"checked": 1, "signed": False, "unverified": ["OS_0.1.0"]})
        self.assertFalse(self.dist.exists())
        self.release(error="Missing module.sig")
        self.release("--tag", "bsw-OS-v0.1.0", error="Missing module.sig")
        write(self.base / "src/main.c", b"changed")
        self.release("--check", error="Incorrect digest")

    def test_wrong_signer_and_signature_from_another_version(self):
        newer = self.module("Os", "0.2.0")
        sign(self.base, Ed25519PrivateKey.generate())
        self.release(error="Invalid module signature")
        write(self.base / "module.sig", (newer / "module.sig").read_bytes())
        self.release("--tag", "bsw-OS-v0.1.0", error="Invalid module signature")
        self.release("--tag", "bsw-OS-v0.2.0")
        self.assertTrue((self.dist / "OS_0.2.0.zip").is_file())

    def test_rules_scripts_and_updated_asset_digests_invalidate_signature(self):
        write(self.base / "rules.json", b"[]\r\n")
        self.assertFalse(json.loads(self.release("--check"))["signed"])
        self.release(error="Invalid module signature")
        write(self.base / "rules.json", b"[]")
        script = self.base / "validation/check.rhai"
        original = script.read_bytes()
        write(script, original + b"\n")
        self.release(error="Invalid module signature")
        write(script, original)
        write(self.base / "src/main.c", b"changed")
        self.spec["files"]["src/main.c"] = hashlib.sha256(b"changed").hexdigest()
        write(self.base / "module.json", json.dumps(self.spec).encode())
        self.release(error="Invalid module signature")

    def test_raw_bytes_and_optional_validators(self):
        for version, validators in [
            ("0.2.0", {}), ("0.3.0", {"rules": "rules.json"}),
            ("0.4.0", {"scripts": ["validation/second.rhai", "validation/check.rhai"]}),
        ]:
            base = self.module("Os", version)
            spec = json.loads((base / "module.json").read_bytes())
            del spec["rules"], spec["scripts"]
            spec.update(validators)
            write(base / "module.json", json.dumps(spec).encode("utf-8-sig") + b"\r\n")
            write(base / "rules.json", "[]".encode("utf-8-sig") + b"\r\n")
            write(base / "validation/second.rhai", b"fn validate(ctx) { return []; }\n")
            sign(base, self.key)
        self.assertEqual(json.loads(self.release("--check")), {"checked": 4, "signed": True, "unverified": []})
        self.release()

    def test_canonical_base64_and_optional_single_lf(self):
        path = self.base / "module.sig"
        encoded = path.read_bytes().removesuffix(b"\n")
        for data in (encoded + b"\n\n", encoded + b"\r\n", b" " + encoded, b"not-a-signature"):
            with self.subTest(data=data):
                write(path, data)
                self.release(error="Invalid module signature")
        write(path, encoded)
        self.release()
        with zipfile.ZipFile(self.dist / "OS_0.1.0.zip") as archive:
            self.assertEqual(archive.read("OS_0.1.0/module.sig"), encoded)

    def test_all_versions_and_reproducible_public_assets(self):
        self.module("Mem_Spi", "1.2.3")
        self.module("Os", "0.2.0")
        for key in ("README.md", "licenses/LICENSE", "licenses/lib/NOTICE.txt", "examples/scm7/AutoBsw.abp",
                    "tests/quality.json", "tests/test.c"):
            write(self.base / key, b"example")
        expected = {f.relative_to(self.base.parent).as_posix(): f.read_bytes()
                    for f in self.base.rglob("*") if f.is_file()}
        expected["OS_0.1.0/LICENSE"] = b"Project license"
        for key in (".git/config", "customer.lic", "auth.dat", "examples/.git/config.py",
                    "examples/out/generated/main.c", "examples/build/app.elf", "tests/token.key",
                    "tests/auth.json", "tests/.env", "tests/.local/secret.py", "src/scratch.c"):
            write(self.base / key, b"local")
        self.release()
        self.assertEqual(sorted(p.name for p in self.dist.glob("*.zip")),
                         ["MEM_SPI_1.2.3.zip", "OS_0.1.0.zip", "OS_0.2.0.zip"])
        for path in self.dist.glob("*.zip"):
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(path.with_suffix(".zip.sha256").read_bytes(),
                             f"{digest}  {path.name}\n".encode())
        package = self.dist / "OS_0.1.0.zip"
        with zipfile.ZipFile(package) as archive:
            self.assertEqual(archive.namelist(), sorted(expected))
            for key, data in expected.items():
                self.assertEqual(archive.read(key), data)
        write(self.base / "src/main.c", b"void start(void) {}\n")
        self.release("--tag", "bsw-OS-v0.1.0", "--out", "selected")
        selected = self.root / "selected"
        self.assertEqual(sorted(p.name for p in selected.iterdir()), ["OS_0.1.0.zip", "OS_0.1.0.zip.sha256"])
        self.assertEqual(package.read_bytes(), (selected / package.name).read_bytes())

    def test_explicit_module_license_is_preserved(self):
        write(self.base / "LICENSE", b"Module terms")
        self.release()
        with zipfile.ZipFile(self.dist / "OS_0.1.0.zip") as archive:
            self.assertEqual(archive.read("OS_0.1.0/LICENSE"), b"Module terms")

    def test_tag_requires_exact_module_and_version(self):
        self.release("--tag", "tool-v0.1.0", error="Invalid release tag")
        self.release("--tag", "bsw-OS-v9.0.0", error="No matching module")
        write(self.base / "module.json", json.dumps({**self.spec, "version": "0.2.0"}).encode())
        self.release("--tag", "bsw-OS-v0.1.0", error="Invalid module identity")

    def test_failed_batch_does_not_publish_partial_archives(self):
        self.module("Can", "0.1.0")
        write(self.base / "src/main.c", b"modified")
        self.release(error="Incorrect digest")
        self.release("--tag", "bsw-CAN-v0.1.0")
        self.assertEqual(sorted(p.name for p in self.dist.iterdir()), ["CAN_0.1.0.zip", "CAN_0.1.0.zip.sha256"])

    def test_manifest_checks(self):
        cases = [
            ({"apiVersion": 2}, "Expected module API"),
            ({"definition": "missing.arxml"}, "Missing digest"),
            ({"include": ["C:/outside"]}, "Unsafe module path"),
            ({"runtime": {"src/main.c": "runtime/../escape.c"}}, "Unsafe module path"),
            ({"files": {**self.spec["files"], "../outside.c": ""}}, "Unsafe module path"),
            ({"files": {**self.spec["files"], "private.key": ""}}, "Unsupported module asset"),
            ({"rules": "../rules.json"}, "Unsafe module path"),
            ({"scripts": ["check.py"]}, "Invalid validation script"),
            ({"scripts": ["validation/check.rhai", "validation/CHECK.rhai"]}, "Duplicate module path"),
        ]
        for fields, error in cases:
            with self.subTest(fields=fields):
                write(self.base / "module.json", json.dumps({**self.spec, **fields}).encode())
                self.release(error=error)

    def test_invalid_validators(self):
        write(self.base / "rules.json", b"{}")
        self.release(error="Expected an array")
        rule = {"id": "OS_EVENT", "message": "Check the mask", "pointer": "/Mask", "assert": "value > 0"}
        write(self.base / "rules.json", json.dumps([rule, rule]).encode())
        self.release(error="Invalid or duplicate rule")
        write(self.base / "rules.json", b"[]")
        write(self.base / "validation/check.rhai", b"x" * (256 * 1024 + 1))
        self.release(error="oversized validation script")

    def test_linked_directory_is_rejected(self):
        if sys.platform == "win32":
            # A junction does not require the Windows symbolic-link privilege.
            result = subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", "examples", r"..\..\tools"],
                                    cwd=self.base, capture_output=True)
            if result.returncode:
                self.skipTest(f"Directory junctions unavailable: {result.stderr!r}")
        else:
            (self.base / "examples").symlink_to(self.root / "tools", target_is_directory=True)
        self.release(error="Linked module path")


if __name__ == "__main__":
    unittest.main()
