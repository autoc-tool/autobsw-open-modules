"""Run named faults on a disposable generated source tree, behind a clean control."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET


def classify(result, spec):
    """Infrastructure failures and unexpected assertions are not kills."""
    expected = spec["expect"]
    cases = result["results"]
    if cases and result["complete"] and all(t["status"] == "PASS" for t in cases):
        return "survived", "All selected tests passed"
    if not result["complete"]:
        return "error", "Incomplete run or runner failure"
    failed = [t for t in cases if t["status"] != "PASS"]
    if expected == "BOOT_EVENT_MASK":
        if failed and all(re.search(r"BOOT_EVENT_MASK core=\d+ callbacks=0 GetEvent calls=[1-9]\d* "
                                    r"rc=0 mask=0x0 expected=0x[1-9a-f]", t["message"]) for t in failed):
            return "detected", failed[0]["message"]
    elif all(t["message"].startswith(f"UNITY_ASSERT [{t['name']}]") and
             "1 Tests 1 Failures 0 Ignored" in t["message"] for t in failed):
        for test in failed:
            if (test["name"] == expected and spec.get("signature")
                    and test["message"].splitlines()[0].endswith("FAIL: " + spec["signature"])):
                return "detected", test["message"]
    return "error", "Unexpected failure: " + (failed[0]["message"] if failed else "no results")


def inject(root, spec):
    path = (root / spec["source"]).resolve()
    if not path.is_relative_to(root.resolve()) or path.suffix != ".c":
        raise ValueError("Only C files in the disposable tree can be mutated")
    before = path.read_bytes()
    old, new = spec["find"].encode(), spec["replace"].encode()
    if not old or old == new or spec["occurrences"] < 1 or before.count(old) != spec["occurrences"]:
        raise ValueError("Mutation does not match current source")
    path.write_bytes(before.replace(old, new))
    return path, before


def execute(work, config, suites, profiles, build_target, run_tests):
    area = work / "mutations"
    control = area / "control"
    control.mkdir(parents=True)
    tree = area / "src"
    shutil.copytree(Path(config["manifest"]).parent, tree)
    manifest = tree / "manifest.json"
    sources = [Path(p) for p in config["sources"]]
    rules = []
    seen = set()
    for pkg, profile in profiles.items():
        group = [s for s in suites if s.parent.parent.name == pkg]
        items = profile.get("mutations", [])
        if not group or not items:
            raise ValueError(f"No mutation suite in {pkg}")
        for spec in items:
            key = spec["id"]
            if not re.fullmatch("[a-z][a-z0-9-]+", key) or key in seen or key in ("control", "src"):
                raise ValueError(f"Invalid or repeated mutation {key}")
            if spec["expect"] != "BOOT_EVENT_MASK" and not spec.get("signature"):
                raise ValueError(f"Missing assertion signature for {key}")
            seen.add(key)
            rules.append((spec, group))
    elf = build_target(control, manifest, sources, {})
    original = hashlib.sha256(elf.read_bytes()).hexdigest()
    target = dict(config, manifest=str(manifest), elf=str(elf), elfSha256=original, coverage={})
    (control / "target.json").write_text(json.dumps(target), encoding="utf-8")
    print("Checking unmodified control", flush=True)
    run_tests(control, suites)
    results = []
    for spec, group in rules:
        dest = area / spec["id"]
        dest.mkdir()
        entry = dict(spec, status="error")
        try:
            path, before = inject(tree, spec)
            try:
                with (dest / "build.log").open("w") as log:
                    subprocess.run(["cmake", "--build", control / "build", "--parallel", "8"],
                                   stdout=log, stderr=subprocess.STDOUT, check=True, timeout=120)
                binary = dest / "os.elf"
                shutil.copyfile(elf, binary)
                digest = hashlib.sha256(binary.read_bytes()).hexdigest()
                if digest == original:
                    raise ValueError("Unchanged test ELF")
                entry["elfSha256"] = digest
                variant = dict(target, elf=str(binary), elfSha256=digest)
                (dest / "target.json").write_text(json.dumps(variant), encoding="utf-8")
                subset = list(spec.get("prepare", []))
                if spec["expect"] != "BOOT_EVENT_MASK":
                    subset.append(spec["expect"])
                else:
                    subset.append(spec["probe"])
                result = run_tests(dest, group, subset)
                entry["status"], entry["reason"] = classify(result, spec)
            finally:
                path.write_bytes(before)
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError, ET.ParseError) as exc:
            entry["reason"] = str(exc)
        results.append(entry)
        print(f"{spec['id']}  {entry['status']}", flush=True)
        report = dict(board=config["board"], controlSha256=original, total=len(rules),
                      detected=sum(t["status"] == "detected" for t in results),
                      survived=sum(t["status"] == "survived" for t in results),
                      errors=sum(t["status"] == "error" for t in results), results=results)
        (work / "mutations.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    # Restore and verify the control executable as well as its inputs.
    subprocess.run(["cmake", "--build", control / "build", "--parallel", "8"],
                   stdout=subprocess.DEVNULL, check=True, timeout=120)
    if hashlib.sha256(elf.read_bytes()).hexdigest() != original:
        raise RuntimeError("Restored control ELF differs")
    return report
