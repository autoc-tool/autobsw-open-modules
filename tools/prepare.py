"""Refresh declared SHA-256 hashes in a single unsigned public module."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import tempfile

from module_signature import SignatureError, module_digest, read_manifest, unique_object, verify_module
from release import VERSION, check_source, contents

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    check_source(path)
    return path.read_bytes()


def prepare(name):
    profile = read(ROOT / "tools/unity/modules.json")
    packages = json.loads(profile, object_pairs_hook=unique_object)["packages"]
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) or name not in packages:
        raise ValueError(f"Unknown public module: {name}")
    folder = packages[name]
    if not re.fullmatch(rf"{name.upper()}_{VERSION}", folder):
        raise ValueError(f"Invalid package directory for {name}")
    base = ROOT / "modules" / folder
    api = int(read(ROOT / "contracts/api-version.txt"))
    files = contents(base, api)
    original = files["module.json"]
    spec = read_manifest(original)
    if spec["name"] != name:
        raise ValueError(f"Expected module {name} in {folder}")

    hashes = {key: sha256(files[key]).hexdigest() for key in spec["files"]}
    changed = [key for key, digest in hashes.items() if digest != spec["files"][key]]
    signature = base / "module.sig"
    if "module.sig" in files:
        try:
            if changed:
                raise SignatureError("Declared assets have changed")
            verify_module(files, read(ROOT / "contracts/module-signing.pub"))
        except SignatureError as error:
            raise ValueError(f"{error}. For an intentional change, manually remove "
                             f"modules/{folder}/module.sig in your working copy and rerun.") from error
    elif os.path.lexists(signature):
        raise ValueError(f"Invalid signature path: {signature}")
    else:
        if changed:
            spec["files"] = hashes
            encoding = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
            newline = "\r\n" if b"\r\n" in original else "\n"
            text = json.dumps(spec, ensure_ascii=False, allow_nan=False, indent=2)
            if original.endswith(b"\n"):
                text += "\n"
            files["module.json"] = text.replace("\n", newline).encode(encoding)
        # Check all validators and assets before touching the working copy.
        module_digest(files)
        if changed:
            manifest = base / "module.json"
            with tempfile.TemporaryDirectory(dir=base) as tmp:
                candidate = Path(tmp) / "module.json"
                candidate.write_bytes(files["module.json"])
                if read(manifest) != original or os.path.lexists(signature):
                    raise ValueError(f"Module changed during preparation: {folder}")
                candidate.replace(manifest)
    return {"package": folder, "signed": "module.sig" in files, "updated": changed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module", help="Package name from tools/unity/modules.json, e.g. Can")
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.module)))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
