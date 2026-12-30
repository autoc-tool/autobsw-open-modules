"""Update tests use ephemeral signing keys. No repository private key or network access."""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from module_signature import module_digest
import update


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        replace = patch.object(update, "ROOT", self.root)
        replace.start()
        self.addCleanup(replace.stop)
        key = Ed25519PrivateKey.generate()
        (self.root / "contracts").mkdir()
        (self.root / "contracts/api-version.txt").write_bytes(b"1\n")
        (self.root / "contracts/module-signing.pub").write_bytes(base64.b64encode(key.public_key().public_bytes_raw()))
        (self.root / "LICENSE").write_bytes(b"Trusted license")
        self.files = {"Example.arxml": b"input"}
        spec = {"name": "Example", "version": "2.0.0", "apiVersion": 1, "definition": "Example.arxml",
                "files": {"Example.arxml": hashlib.sha256(b"input").hexdigest()}}
        self.files["module.json"] = json.dumps(spec).encode()
        self.digest = module_digest(self.files)
        self.files["module.sig"] = base64.b64encode(key.sign(f"autobsw-free-module-v1\n{self.digest}\n".encode()))
        self.dest = self.root / "modules/EXAMPLE_2.0.0"

    def archive(self, files=None, folder="EXAMPLE_2.0.0"):
        buf = BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for path, contents in (files or self.files).items():
                z.writestr(f"{folder}/{path}", contents)
        return buf.getvalue()

    def test_side_by_side_install_uses_only_authenticated_files_and_local_license(self):
        old = self.dest.parent / "EXAMPLE_1.0.0"
        old.mkdir(parents=True)
        (old / "old").touch()
        data = self.archive({**self.files, "tests/example.py": b"untrusted", "LICENSE": b"wrong"})
        files, digest = update.payload(data, "Example", "2.0.0")
        self.assertEqual(digest, self.digest)
        update.install(self.dest, files)
        update.install(self.dest, files)
        self.assertTrue((old / "old").is_file())
        self.assertFalse((self.dest / "tests").exists())
        self.assertEqual((self.dest / "LICENSE").read_bytes(), b"Trusted license")
        (self.dest / "Example.arxml").write_bytes(b"existing work")
        with self.assertRaises(ValueError):
            update.install(self.dest, files)
        self.assertEqual((self.dest / "Example.arxml").read_bytes(), b"existing work")

    def test_bad_archives_never_install(self):
        unsigned = {k: v for k, v in self.files.items() if k != "module.sig"}
        for files in (unsigned, {**self.files, "module.sig": b"invalid"},
                      {**self.files, "Example.arxml": b"changed"},
                      {**self.files, "../another": b"escape"},
                      {**self.files, "MODULE.JSON": b"shadow"}):
            with self.assertRaises((KeyError, ValueError)):
                update.payload(self.archive(files), "Example", "2.0.0")
        self.assertFalse(self.dest.exists())

    def test_relabeling_archive_does_not_change_signed_identity(self):
        for name, version in (("Example", "3.0.0"), ("Commercial", "2.0.0")):
            data = self.archive(folder=f"{name.upper()}_{version}")
            with self.assertRaisesRegex(ValueError, "identity"):
                update.payload(data, name, version)

    def test_only_explicit_instance_changes_after_validation(self):
        project = self.root / "Demo.abp"
        pins = {"A": {"package": "Example", "version": "1.0.0", "sha256": "old"},
                "B": {"package": "Example", "version": "1.0.0"}}
        before = json.dumps({"modules": pins}).encode()
        project.write_bytes(before)

        def switch(instance):
            update.switch(project, instance, "Example", "2.0.0", self.digest, self.dest.parent, project)

        with self.assertRaisesRegex(ValueError, "instance"):
            switch(None)
        with patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(2, "verify")):
            with self.assertRaises(subprocess.CalledProcessError):
                switch("A")
        self.assertEqual(project.read_bytes(), before)
        with patch.object(subprocess, "run") as cli:
            switch("A")
            self.assertIn("verify", cli.call_args.args[0])
        after = json.loads(project.read_bytes())["modules"]
        self.assertEqual(after["A"], {"package": "Example", "version": "2.0.0", "sha256": self.digest})
        self.assertEqual(after["B"], pins["B"])
        self.assertEqual(list(self.root.glob("*.abp")), [project])

    def test_latest_skips_prereleases_and_unrelated_modules(self):
        def release(name, version, *, draft=False, prerelease=False):
            return {"tag_name": f"bsw-{name}-v{version}", "draft": draft, "prerelease": prerelease,
                    "assets": [{"name": f"{name}_{version}.zip"}]}
        other = release("CAN", "12.1.0")
        pages = [[other] * 99 + [release("OS", "1.9.0")],
                 [release("OS", "1.10.0"), release("OS", "2.0.0", draft=True),
                  release("OS", "3.0.0", prerelease=True), {**release("OS", "4.0.0"), "assets": []}]]
        with patch.object(update, "build_opener") as opener:
            stream = opener.return_value.open.return_value.__enter__.return_value
            stream.read.side_effect = [json.dumps(page).encode() for page in pages]
            self.assertEqual(update.latest_release("owner/modules", "Os"), "1.10.0")

    def test_automatic_updates_never_downgrade_or_replace_pinned_content(self):
        project = self.root / "Demo.abp"
        for current in ("3.0.0", "2.0.0"):
            original = json.dumps({"modules": {"Example": {"version": current, "sha256": "other"}}}).encode()
            project.write_bytes(original)
            with self.assertRaises(ValueError):
                update.switch(project, None, "Example", "2.0.0", self.digest, self.dest.parent,
                              project, automatic=True)
            self.assertEqual(project.read_bytes(), original)

    def test_download_selects_exact_release(self):
        with patch.object(update, "build_opener") as opener:
            update.download("owner/modules", "Example", "2.0.0")
            self.assertEqual(opener.return_value.open.call_args.args[0],
                             "https://github.com/owner/modules/releases/download/bsw-EXAMPLE-v2.0.0/EXAMPLE_2.0.0.zip")
        with self.assertRaises(ValueError):
            update.download("owner/../../elsewhere", "Example", "2.0.0")
        with self.assertRaises(ValueError):
            update.SecureRedirect().redirect_request(None, None, 302, "", {}, "http://untrusted.example")


if __name__ == "__main__":
    unittest.main()
