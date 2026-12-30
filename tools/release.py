"""Package public AutoBsw modules directly from the working tree (Python 3.11+)."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile
import zipfile

from module_signature import SignatureError, check_path, read_manifest, verify_module

ROOT = Path(__file__).resolve().parents[1]
VERSION = r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}"
SOURCE = {".arxml", ".c", ".cc", ".cpp", ".cs", ".h", ".hpp", ".inc", ".s", ".ld", ".cmake", ".j2"}
EXAMPLE = SOURCE | {".abc", ".abp", ".ps1", ".py", ".repl", ".resc", ".robot", ".md"}
NOTICES = {"AUTHORS", "COPYING", "LICENSE", "NOTICE"}


def check_source(path):
    # Reject links in any component, including Windows directory junctions.
    if path.resolve(strict=True) != path:
        raise ValueError(f"Linked module path: {path}")


def extras(directory, suffixes, names):
    """Only include public documentation, test sources and examples outside the manifest."""
    for path in directory.iterdir():
        if path.name.startswith("."):
            continue
        if path.is_dir():
            if path.name.lower() not in {"build", "dist", "out", "target", "__pycache__", "cmakefiles"}:
                check_source(path)
                yield from extras(path, suffixes, names)
        elif path.suffix.lower() in suffixes or path.name in names:
            yield path


def check_mappings(spec):
    files = spec["files"]
    if not isinstance(spec.get("include", []), list):
        raise ValueError("Expected an include array")
    inputs = {spec["definition"]}
    if spec.get("derive") is not None:
        inputs.add(spec["derive"])
    outputs = set()
    for key, prefix in (("templates", "generated/"), ("runtime", "runtime/")):
        for source, target in spec.get(key, {}).items():
            if key == "runtime":
                if source in inputs or not source.startswith(("src/", "include/", "licenses/")):
                    raise ValueError(f"Invalid runtime source: {source}")
            else:
                target = target.replace("{instance}", spec["name"])
            check_path(target)
            if not target.startswith(prefix) or target.lower() in outputs or target in files:
                raise ValueError(f"Invalid or duplicate output: {target}")
            inputs.add(source)
            outputs.add(target.lower())
    for name in spec.get("include", []):
        check_path(name)


def check_rules(data):
    items = json.loads(data.decode("utf-8-sig"))
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("Expected an array of rules")
    seen = set()
    for item in items:
        key = item["id"], item["pointer"]
        unique = item.get("unique", False)
        if (not item["id"].strip() or not item["message"].strip() or key in seen
                or not isinstance(item["pointer"], str) or type(unique) is not bool
                or unique == ("assert" in item) or not isinstance(item.get("assert", ""), str)):
            raise ValueError(f"Invalid or duplicate rule: {key}")
        seen.add(key)


def contents(base, api):
    entries = {}
    seen = set()

    def add(name):
        check_path(name)
        if name.lower() in seen:
            raise ValueError(f"Duplicate module path: {name}")
        path = base / name
        check_source(path)
        if not path.is_file():
            raise ValueError(f"Expected a file: {path}")
        seen.add(name.lower())
        entries[name] = path.read_bytes()
        return entries[name]

    spec = read_manifest(add("module.json"))
    name, version = spec["name"], spec["version"]
    if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) or not re.fullmatch(VERSION, version)
            or (spec.get("moduleType") is not None and not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", spec["moduleType"]))
            or base.name != f"{name.upper()}_{version}"):
        raise ValueError(f"Invalid module identity in {base}")
    if type(spec["apiVersion"]) is not int or spec["apiVersion"] != api:
        raise ValueError(f"Expected module API {api} in {base}")
    check_mappings(spec)
    for key in spec["files"]:
        if Path(key).suffix.lower() not in SOURCE | {".txt", ".md"} and Path(key).name not in NOTICES:
            raise ValueError(f"Unsupported module asset: {key}")
        add(key)

    # Editable validators are deliberately separate from the files digest map.
    if spec.get("rules") is not None:
        check_rules(add(spec["rules"]))
    for script in spec.get("scripts", []):
        add(script)
    if (base / "module.sig").is_file():
        add("module.sig")

    for key in ("README.md", *sorted(NOTICES)):
        if (base / key).is_file() and key not in entries:
            add(key)
    for directory, suffixes, names in (
        ("examples", EXAMPLE, {"CMakeLists.txt"}),
        ("tests", EXAMPLE, {"CMakeLists.txt", "quality.json", "peripherals.json"}),
        ("licenses", {".txt", ".md"}, NOTICES),
    ):
        if (base / directory).is_dir():
            check_source(base / directory)
            for path in extras(base / directory, suffixes, names):
                key = path.relative_to(base).as_posix()
                if key not in entries:
                    add(key)
    if "license" not in seen:
        check_source(ROOT / "LICENSE")
        entries["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    return entries


def build(out, tag, check):
    api = int((ROOT / "contracts/api-version.txt").read_text("ascii"))
    packages = sorted(path.parent for path in (ROOT / "modules").glob("*/module.json"))
    if tag is not None:
        match = re.fullmatch(rf"bsw-([A-Z][A-Z0-9_]*)-v({VERSION})", tag)
        if not match:
            raise ValueError(f"Invalid release tag: {tag}")
        packages = [p for p in packages if p.name == "_".join(match.groups())]
    if not packages:
        raise ValueError(f"No matching module for {tag}" if tag else "No modules found")

    key_path = ROOT / "contracts/module-signing.pub"
    check_source(key_path)
    public_key = key_path.read_bytes()
    if check:
        unverified = []
        for base in packages:
            try:
                verify_module(contents(base, api), public_key)
            except SignatureError:
                unverified.append(base.name)
        print(json.dumps({"checked": len(packages), "signed": not unverified, "unverified": unverified}))
        return

    # Validate all selected modules before publishing any output.
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        for base in packages:
            path = Path(tmp) / f"{base.name}.zip"
            files = contents(base, api)
            try:
                verify_module(files, public_key)
            except ValueError as error:
                raise ValueError(f"{base.name}: {error}") from error
            with zipfile.ZipFile(path, "w") as archive:
                for key, data in sorted(files.items()):
                    info = zipfile.ZipInfo(f"{base.name}/{key}")
                    info.create_system = 3
                    info.external_attr = 0o100644 << 16
                    archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            path.with_suffix(".zip.sha256").write_bytes(f"{digest}  {path.name}\n".encode("ascii"))
        for path in sorted(Path(tmp).iterdir()):
            path.replace(out / path.name)
            print(path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Check worktree files, report unsigned changes and write no artifacts")
    parser.add_argument("--tag", help="Package a single release, e.g. bsw-OS-v0.1.0")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    try:
        build(args.out, args.tag, args.check)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
