"""Build isolated test ELFs and run the module-owned Robot/Unity suites."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

import arm_gcov
import mutations
import quality_report

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROFILE = json.loads((HERE / "modules.json").read_text(encoding="utf-8"))
VERSIONS = PROFILE["packages"]
PACKAGES = {name: VERSIONS[name] for name in PROFILE["suites"]}
OS = VERSIONS["Os"]
EXE = Path(os.getenv("AUTOBSW_EXE") or ROOT / ("autobsw.exe" if os.name == "nt" else "autobsw")).resolve()
MODULES = Path(os.getenv("AUTOBSW_MODULES") or ROOT / "modules").resolve()


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def quality(pkg):
    path = MODULES / pkg / "tests/quality.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def coverage_files(packages, gen):
    files = {}
    for pkg in packages:
        specs = quality(pkg).get("coverage")
        if not specs:
            raise ValueError(f"No coverage scope for {pkg}")
        for owner, patterns in specs.items():
            for pattern in patterns:
                matches = sorted(gen.glob(pattern))
                if not matches:
                    raise ValueError(f"No match for {pattern}")
                for path in matches:
                    if path.suffix != ".c" or not path.resolve().is_relative_to(gen.resolve()):
                        raise ValueError(path)
                    files[path.relative_to(gen).as_posix()] = owner
    return files


def generate(board, packages, work, coverage=False, source=False, compare_source=False):
    project = work / "project"
    project.mkdir(exist_ok=True)
    configs = {"Os": (OS, MODULES / OS / "tests/Os.abc"), "Build": (VERSIONS["Build"], HERE / "Build.abc")}
    sources, suites, cases = [], [], []
    for pkg in packages:
        tests = MODULES / pkg / "tests"
        for path in sorted(tests.glob("*.abc")):
            configs[path.stem] = (VERSIONS[path.stem], path)
        files = sorted(tests.glob("test_*.c"))
        robots = sorted(tests.glob("*.robot"))
        if not files or not robots:
            raise RuntimeError(f"Missing C or Robot cases in {tests}")
        sources.extend(files)
        suites.extend(robots)
    for path in sources:
        cases += re.findall(r'^TEST_CASE\("([^"]+)"', path.read_text(encoding="utf-8"), re.M)
    if not cases or len(set(cases)) != len(cases):
        raise RuntimeError("Missing or duplicate Unity test names")
    modules = {}
    for name, (owner, src) in configs.items():
        spec = json.loads((MODULES / owner / "module.json").read_text(encoding="utf-8-sig"))
        if spec["name"] != name:
            raise RuntimeError(f"Unexpected module {owner} for {name}")
        shutil.copyfile(src, project / src.name)
        modules[name] = dict(version=spec["version"], root="/AutoBsw/" + name, config=src.name)
    save(project / "AutoBsw.abp", dict(formatVersion=2, platform=board, modules=modules, variants={"Test": {}}))
    if source or compare_source:
        if set(modules) != set(VERSIONS):
            raise RuntimeError("The source fixture requires all modules")
        fixture = [sys.executable, "-B", ROOT / "tools/board_fixture.py", board, work / "fixture",
                   "--modules", MODULES]
    if source:
        subprocess.run(fixture, check=True)
        manifest = work / "fixture/manifest.json"
    else:
        args = [EXE, "generate", "--modules", MODULES, "--project", project / "AutoBsw.abp",
                "--variant", "Test", "--out", work / "generated"]
        result = subprocess.run(args, capture_output=True, encoding="utf-8")
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        manifest = Path(json.loads(result.stdout)["manifest"])
        if compare_source:
            subprocess.run([*fixture, "--compare", manifest], check=True)
    scope = coverage_files(packages, manifest.parent) if coverage else {}
    elf = build_target(work, manifest, sources, scope)
    # Robot needs the same package directories to load the peripheral models.
    config = dict(board=board, manifest=str(manifest), elf=str(elf), cases=cases,
                  packages=[str(MODULES / pkg) for pkg in packages],
                  modules={name: entry["version"] for name, entry in modules.items()},
                  coverage=scope, sources=[str(p) for p in sources],
                  elfSha256=hashlib.sha256(elf.read_bytes()).hexdigest())
    save(work / "target.json", config)
    return suites


def build_target(work, manifest, sources, scope):
    build = work / "build"
    cmake = ["cmake", "-S", manifest.parent / "generated/build", "-B", build, "-G", "Ninja",
             "-DBSW_APP:FILEPATH=" + (HERE / "test_port.c").as_posix(),
             "-DCMAKE_PROJECT_AutoBsw_INCLUDE:FILEPATH=" + (HERE / "suite.cmake").as_posix(),
             "-DUNITY_CASE_FILES:STRING=" + ";".join(p.as_posix() for p in sources)]
    if scope:
        cmake.append("-DUNITY_COVERAGE_FILES:STRING=" + ";".join(
            f"{owner}|{(manifest.parent / path).as_posix()}" for path, owner in scope.items()))
    with (work / "build.log").open("w", encoding="utf-8") as log:
        for command in (cmake, ["cmake", "--build", build, "--parallel", "10"]):
            if subprocess.run(command, stdout=log, stderr=subprocess.STDOUT).returncode:
                raise RuntimeError(f"Build failed. See {log.name}")
    return build / "os.elf"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", choices=["scm7", "mcm7", "all"], default="all")
    parser.add_argument("--module", type=str.capitalize, choices=[*PACKAGES, "All"], default="all")
    parser.add_argument("--out", type=Path, default=ROOT / "out" / "unity" / str(time.time_ns()))
    parser.add_argument("--coverage", action="store_true", help="Collect GCC 10 line and branch counts")
    parser.add_argument("--mutations", action="store_true", help="Run module fault checks against a clean control")
    parser.add_argument("--quality", action="store_true", help="Collect coverage and run mutation checks")
    parser.add_argument("--baseline", type=Path, help="Prior report root containing <board>/coverage.json")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--source", action="store_true", help="Run all suites on the fixed public test vector")
    mode.add_argument("--compare-source", action="store_true", help="Check fixture output against the CLI")
    args = parser.parse_args()
    if (args.source or args.compare_source) and args.module != "All":
        parser.error("Source fixture checks require all suites")
    if not args.source and not EXE.is_file():
        parser.error(f"AutoBsw executable not found at {EXE}. Set AUTOBSW_EXE to the executable path.")
    if not MODULES.is_dir():
        parser.error(f"Module directory not found at {MODULES}. Set AUTOBSW_MODULES to the modules directory.")
    packages = list(PACKAGES.values()) if args.module == "All" else [PACKAGES[args.module]]
    boards = ["scm7", "mcm7"] if args.board == "all" else [args.board]
    for board in boards:
        work = args.out.resolve() / board
        work.mkdir(parents=True, exist_ok=False)
        print(f"{board}: {work}", flush=True)
        try:
            measure = args.coverage or args.quality or args.baseline is not None
            suites = generate(board, packages, work, measure, args.source, args.compare_source)
            run_tests(work, suites)
            config = json.loads((work / "target.json").read_text(encoding="utf-8"))
            errors = []
            if measure:
                coverage = arm_gcov.collect(work, config)
                if args.baseline is not None:
                    previous = args.baseline / board / "coverage.json"
                    errors.extend(arm_gcov.regressions(coverage, json.loads(previous.read_text(encoding="utf-8"))))
            if args.quality or args.mutations:
                report = mutations.execute(work, config, suites, {pkg: quality(pkg) for pkg in packages},
                                           build_target, run_tests)
                if report["detected"] != report["total"]:
                    errors.append(f"Mutation checks failed. See {work / 'mutations.json'}")
            if errors:
                raise RuntimeError(" | ".join(errors))
        except Exception as exc:
            quality_report.render(work, str(exc))
            raise
        quality_report.render(work)
        print(work / "quality.html", flush=True)


def check_results(work, subset=None, code=0):
    config = json.loads((work / "target.json").read_text(encoding="utf-8"))
    expected = config["cases"] if subset is None else subset
    root = ET.parse(work / "output.xml")
    results = []
    failures = 0
    for test in root.findall(".//test"):
        name = test.attrib["name"]
        state = test.find("status")
        status = state.attrib["status"]
        message = state.text or ""
        failures += int(status == "FAIL")
        if status == "PASS":
            markers = [msg.text for msg in test.iter("msg") if (msg.text or "").startswith("UNITY_PASS [")]
            if (len(markers) != 1 or not markers[0].startswith(f"UNITY_PASS [{name}]\n")
                    or markers[0].count("1 Tests 0 Failures 0 Ignored") != 1):
                status = "ERROR"
                message = "Missing or duplicate target pass record"
        results.append(dict(name=name, status=status, message=message))
    complete = (bool(expected) and len(set(expected)) == len(expected)
                and sorted(t["name"] for t in results) == sorted(expected)
                and all(t["status"] in ("PASS", "FAIL") for t in results)
                and code == failures and not root.findall("./errors/msg[@level='ERROR']")
                and not root.findall(".//kw[@type='TEARDOWN']/status[@status='FAIL']"))
    summary = {key: config[key] for key in ("board", "modules", "elfSha256")}
    summary.update(passed=sum(t["status"] == "PASS" for t in results), expected=len(expected),
                   complete=complete, results=results)
    save(work / "summary.json", summary)
    if subset is None and (not complete or failures):
        raise RuntimeError(f"Missing, duplicate, skipped or failed test. See {work / 'summary.json'}")
    return summary


def run_tests(work, suites, subset=None):
    filters = [arg for name in (subset or []) for arg in ("--test", name)]
    output = work / "output.xml"
    if output.exists():
        raise FileExistsError(output)
    cmd = [sys.executable, "-B", "-m", "robot", "--pythonpath", HERE,
           "--variable", f"TARGET:{work / 'target.json'}", "--outputdir", work,
           "--xunit", "junit.xml", *filters, *suites]
    if subset is None:
        result = subprocess.run(cmd)
    else:
        with (work / "run.log").open("w") as log:
            result = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT)
    return check_results(work, subset, result.returncode)


if __name__ == "__main__":
    main()
