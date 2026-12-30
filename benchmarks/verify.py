"""Time end-to-end verify calls with a disposable synthetic module.

The unsigned test package requires Mem authorization. It never edits an installed module.
Set AUTOBSW_EXE or place the CLI in the repository root. Examples:
    python benchmarks/verify.py --rows 10000 --rules 200
    python benchmarks/verify.py --rows 1000 --rules 5 --containers
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time



def write(path, data):
    path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")


def fixture(directory, rows, count, containers):
    package = directory / "modules/MEM_0.1.0"
    # Always start with an empty package, without an official module.sig.
    package.mkdir(parents=True)
    fields = ("Id", "Size", "Offset", "Limit")
    params = "".join(
        f"<ECUC-INTEGER-PARAM-DEF><SHORT-NAME>{field}</SHORT-NAME>"
        "<LOWER-MULTIPLICITY>1</LOWER-MULTIPLICITY><UPPER-MULTIPLICITY>1</UPPER-MULTIPLICITY>"
        "<MIN>0</MIN><MAX>10000000</MAX></ECUC-INTEGER-PARAM-DEF>"
        for field in fields
    )
    definition = (
        '<?xml version="1.0" encoding="UTF-8"?><AUTOSAR xmlns="http://autosar.org/schema/r4.0">'
        "<AR-PACKAGES><AR-PACKAGE><SHORT-NAME>AutoBsw</SHORT-NAME><ELEMENTS>"
        "<ECUC-MODULE-DEF><SHORT-NAME>Mem</SHORT-NAME>"
        "<LOWER-MULTIPLICITY>1</LOWER-MULTIPLICITY><UPPER-MULTIPLICITY>1</UPPER-MULTIPLICITY>"
        "<CONTAINERS><ECUC-PARAM-CONF-CONTAINER-DEF><SHORT-NAME>Item</SHORT-NAME>"
        "<LOWER-MULTIPLICITY>1</LOWER-MULTIPLICITY>"
        "<UPPER-MULTIPLICITY-INFINITE>true</UPPER-MULTIPLICITY-INFINITE>"
        f"<PARAMETERS>{params}</PARAMETERS></ECUC-PARAM-CONF-CONTAINER-DEF></CONTAINERS>"
        "</ECUC-MODULE-DEF></ELEMENTS></AR-PACKAGE></AR-PACKAGES></AUTOSAR>"
    ).encode()
    (package / "Mem.arxml").write_bytes(definition)
    version = "0.1.0"
    write(package / "module.json", {
        "name": "Mem", "version": version, "apiVersion": 1,
        "definition": "Mem.arxml", "rules": "rules.json",
        "files": {"Mem.arxml": hashlib.sha256(definition).hexdigest()},
    })
    root = "/AutoBsw/Mem"
    write(directory / "AutoBsw.abp", {"formatVersion": 2, "modules": {
        "Mem": {"version": version, "config": "Mem.abc", "root": root},
    }})
    items = []
    for i in range(rows):
        url = f"{root}/Item{i}"
        item = {"&url": url}
        for field, value in zip(fields, (i, 32, i * 32, 10000000)):
            item[field] = {"&url": f"{url}/{field}", "&leafKind": "var", "value": value}
        items.append(item)
    write(directory / "Mem.abc", {"&url": root, "Item": items})
    rules = []
    for i in range(count):
        field = fields[i % 3]
        rule = {"id": f"Rule{i}", "message": "invalid {{ pointer }}"}
        if containers:
            rule["pointer"] = "/Item/*"
            rule["assert"] = f"value.{field} + {i} < value.Limit and (parent|length) >= 1"
        elif i == 0:
            rule.update(pointer="/Item/*/Id", unique=True)
        else:
            rule["pointer"] = f"/Item/*/{field}"
            rule["assert"] = f"value >= 0 and value + {i} < parent.Limit"
            if i % 5 == 0:
                rule["when"] = "parent.Id % 2 == 0"
        rules.append(rule)
    write(package / "rules.json", rules)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    binary = "autobsw.exe" if os.name == "nt" else "autobsw"
    default = Path(os.getenv("AUTOBSW_EXE") or Path(__file__).resolve().parents[1] / binary)
    parser.add_argument("--exe", type=Path, default=default)
    parser.add_argument("--rows", type=int, default=2000)
    parser.add_argument("--rules", type=int, default=200)
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--containers", action="store_true")
    args = parser.parse_args()
    if not args.exe.is_file():
        parser.error(f"AutoBsw executable not found at {args.exe}. Set AUTOBSW_EXE or use --exe.")
    if min(args.rows, args.rules, args.runs) < 1 or 32 * args.rows + args.rules >= 10000000:
        parser.error("use positive sizes within the module's numeric range")
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        fixture(directory, args.rows, args.rules, args.containers)
        cmd = [args.exe.resolve(), "verify", "--format", "json", "--all",
               "--modules", directory / "modules", "--project", directory / "AutoBsw.abp"]
        samples = []
        for i in range(args.runs + 1):
            start = time.perf_counter()
            result = subprocess.run(cmd, capture_output=True)
            elapsed = (time.perf_counter() - start) * 1000
            if result.returncode or not json.loads(result.stdout)["ok"]:
                raise SystemExit((result.stdout or result.stderr).decode("utf-8", errors="replace"))
            if i:  # warm up once before recording process launch through exit
                samples.append(round(elapsed, 2))
    print(json.dumps({"rows": args.rows, "rules": args.rules, "containers": args.containers,
                      "medianMs": statistics.median(samples), "samplesMs": samples}))


if __name__ == "__main__":
    main()
