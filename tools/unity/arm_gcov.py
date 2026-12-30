"""Read paused GCC 10 Arm gcov chains and let the matching gcov solve the graphs."""
import json
from pathlib import Path
import struct
import subprocess
import xml.etree.ElementTree as ET

RAM = 0x20000000


def unpack_snapshot(folder, notes):
    flash = (folder / "flash.bin").read_bytes()
    ram = (folder / "ram.bin").read_bytes()

    def words(address, count, kind="I"):
        buf, offset = (ram, address - RAM) if address >= RAM else (flash, address)
        if count > len(buf) // 4 or address % 4:
            raise ValueError("Invalid coverage pointer or record size")
        return struct.unpack_from(f"<{count}{kind}", buf, offset)

    head = int((folder / "head.txt").read_text())
    units = {}
    while head:
        # GCC 10 gcov_info has eight merge slots. Only arc counters are enabled.
        version, next_unit, stamp, filename, *merge, count, table = words(head, 14)
        if not merge[0] or any(merge[1:]) or filename >= len(flash):
            raise ValueError("Unexpected gcov ABI or counter kind")
        name = Path(flash[filename:flash.index(0, filename)].decode()).resolve()
        # Never write to an arbitrary path supplied by a target.
        if name not in notes or name in units:
            raise ValueError(f"Unexpected or repeated gcov unit {name}")
        if notes[name] != (0x67636E6F, version, stamp):
            raise ValueError(f"Graph and counter versions differ for {name}")
        records = {}
        for ptr in words(table, count):
            owner, ident, line_crc, cfg_crc, size, counters = words(ptr, 6)
            if owner != head or ident in records or counters < RAM:
                raise ValueError(f"Invalid gcov function in {name}")
            records[ident] = (line_crc, cfg_crc, words(counters, size, "Q"))
        units[name] = records
        head = next_unit
    if set(units) != set(notes):
        raise ValueError(f"Missing coverage units in {folder}")
    return units


def write_counts(work, snapshots):
    notes = {p.with_suffix(".gcda").resolve(): struct.unpack_from("<3I", p.read_bytes())
             for p in (work / "build").rglob("*.gcno")}
    if not notes or not snapshots:
        raise ValueError("Missing gcov graphs or snapshots")
    runs = [unpack_snapshot(folder, notes) for folder in snapshots]
    for path, (_, version, stamp) in notes.items():
        data = bytearray(struct.pack("<3I", 0x67636461, version, stamp))
        if any(run[path].keys() != runs[0][path].keys() for run in runs):
            raise ValueError(f"Coverage functions changed for {path}")
        for ident, (line_crc, cfg_crc, counters) in runs[0][path].items():
            counts = []
            for run in runs:
                a, b, values = run[path][ident]
                if (a, b, len(values)) != (line_crc, cfg_crc, len(counters)):
                    raise ValueError(f"Counter layout changed for {path}")
                counts.append(values)
            totals = [sum(group) for group in zip(*counts)]
            data.extend(struct.pack("<7I", 0x01000000, 3, ident, line_crc, cfg_crc,
                                    0x01A10000, len(totals) * 2))
            data.extend(struct.pack(f"<{len(totals)}Q", *totals))
        path.write_bytes(data)
    return notes


def stats(rows):
    result = {}
    for metric in ("lines", "branches", "functions"):
        hit = sum(row[metric]["hit"] for row in rows)
        total = sum(row[metric]["total"] for row in rows)
        result[metric] = dict(hit=hit, total=total, percent=round(100*hit/total, 2) if total else None)
    return result


def collect(work, config):
    gen = Path(config["manifest"]).parent
    scope = config["coverage"]
    snapshots = sorted(work.glob("*/snapshot-*"))
    commands = ET.parse(work / "output.xml").findall(".//kw")
    sessions = sum(kw.get("name") in ("Boot Unity Session", "Restart Unity Session") for kw in commands)
    if not sessions or sessions != len(snapshots):
        raise ValueError(f"Expected {sessions} coverage snapshots, found {len(snapshots)}")
    notes = write_counts(work, snapshots)
    rows = {}
    for gcda in notes:
        result = subprocess.run(["arm-none-eabi-gcov", "-b", "-c", "-i", "-t", gcda.with_suffix(".gcno")],
                                capture_output=True, text=True, check=True)
        if result.stderr.strip():
            raise RuntimeError(result.stderr)
        doc = json.loads(result.stdout)
        for item in doc["files"]:
            path = Path(item["file"]).resolve()
            if not path.is_relative_to(gen):
                continue
            rel = path.relative_to(gen).as_posix()
            if rel not in scope:
                continue
            lines = item["lines"]
            branches = [b for line in lines for b in line["branches"]]
            functions = item["functions"]
            if rel in rows or not lines:
                raise ValueError(f"Repeated or empty coverage source {rel}")
            rows[rel] = dict(owner=scope[rel],
                             lines=dict(hit=sum(line["count"] > 0 for line in lines), total=len(lines)),
                             branches=dict(hit=sum(b["count"] > 0 for b in branches), total=len(branches)),
                             functions=dict(hit=sum(f["execution_count"] > 0 for f in functions), total=len(functions)),
                             missedLines=[line["line_number"] for line in lines if line["count"] <= 0],
                             missedBranches=[line["line_number"] for line in lines
                                             if any(b["count"] <= 0 for b in line["branches"])],
                             missedFunctions=[f["name"] for f in functions if f["execution_count"] <= 0])
    if set(rows) != set(scope):
        raise ValueError(f"Incomplete coverage scope: {set(scope) - set(rows)}")
    groups = {name: stats([r for r in rows.values() if r["owner"] == name]) for name in sorted(set(scope.values()))}
    if any(not group["lines"]["hit"] for group in groups.values()):
        raise ValueError("No executed lines in a requested module")
    report = dict(board=config["board"], elfSha256=config["elfSha256"], snapshots=len(snapshots),
                  modules=groups, total=stats(rows.values()), files=rows)
    (work / "coverage.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def regressions(current, previous):
    """Compare actual fractions, never rounded percentages. Do not silently drop a file."""
    if current["board"] != previous["board"] or set(current["modules"]) != set(previous["modules"]):
        raise ValueError("Baseline board or module set differs")
    missing = set(previous["files"]) - set(current["files"])
    if missing:
        raise ValueError(f"Baseline includes missing sources: {sorted(missing)}")
    failures = []
    for owner, stats_now in current["modules"].items():
        for metric in ("lines", "branches", "functions"):
            old = previous["modules"][owner][metric]
            new = stats_now[metric]
            if old["total"] and (not new["total"] or new["hit"] * old["total"] < old["hit"] * new["total"]):
                failures.append(f'{owner} {metric}: {old["hit"]}/{old["total"]} -> {new["hit"]}/{new["total"]}')
    return failures
