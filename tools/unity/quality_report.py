"""Offline quality report. Render only recorded measurements, never inferred passes."""
from html import escape
import json
from pathlib import Path


STYLE = """
body{margin:0;background:#f2f5fa;color:#172d45;font:15px/1.65 system-ui,sans-serif}
main{max-width:1080px;margin:auto;padding:36px 4%}h1{font-size:28px;margin:4px 0}h2{font-size:18px;margin:0 0 14px}
section{background:white;padding:22px;margin:18px 0;border:1px solid #d9e2ed;border-radius:12px;overflow:auto}
header,nav,.stats{display:flex;gap:20px;align-items:center;justify-content:space-between;flex-wrap:wrap}
a{color:#145f99;text-decoration:none}a:hover{text-decoration:underline}
.stats div{min-width:120px;flex:1}b{display:block;font-size:25px;font-variant-numeric:tabular-nums}
.ok{color:#04705c}.bad{color:#ad3a25}.muted,small{color:#52677b}table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:9px 10px;vertical-align:top;border-bottom:1px solid #e5ebf3}
th{background:#f2f6fa}small{display:block}details{padding:8px 0}summary{cursor:pointer}
pre{white-space:pre-wrap;word-break:break-word;font:13px/1.55 Consolas,monospace}
.src span{display:block}.miss{background:#ffebe5}.partial{background:#fff3cc}
code{word-break:break-all}p{margin:9px 0}
"""


def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def metric(data):
    if not data["total"]:
        return "—"
    return f'{100*data["hit"]/data["total"]:.2f}%<small>{data["hit"]} / {data["total"]}</small>'


def section_coverage(report, gen):
    rows = []
    for name, stats in report["modules"].items():
        cells = "".join(f"<td>{metric(stats[k])}</td>" for k in ("lines", "branches", "functions"))
        rows.append(f"<tr><td>{escape(name.upper())}</td>{cells}</tr>")
    output = ["<section><h2>Runtime code coverage</h2><table><tr><th>Module</th><th>Lines</th><th>Branches</th><th>Functions</th></tr>",
              *rows, "</table><p>Coverage includes the selected C source files. OS coverage includes the periodic entry point and runtime framework. It excludes the kernel, hardware port and test code.</p>"]
    if report["board"] == "mcm7":
        output.append("<p>Four cores share the counters. Non-atomic updates may lose counts, so use these results as a guide.</p>")
    output.append('<p class="muted">Expand a source file to see unexecuted lines in red and lines with missed branches in yellow. Unmarked lines may include non-executable code.</p>')
    for name, row in sorted(report["files"].items()):
        path = gen / name
        if not path.resolve().is_relative_to(gen.resolve()):
            raise ValueError(name)
        missing = set(row["missedLines"])
        partial = set(row["missedBranches"])
        output.append(f'<details><summary>{escape(name)} · Unexecuted lines {len(missing)}</summary>')
        if row["missedFunctions"]:
            output.append("<p>Uncalled functions &mdash; " + escape(", ".join(row["missedFunctions"])) + "</p>")
        output.append('<pre class="src">')
        for i, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            kind = "miss" if i in missing else "partial" if i in partial else ""
            output.append(f'<span class="{kind}">{i:4}    {escape(line)}</span>')
        output.append("</pre></details>")
    return "".join(output) + "</section>"


def section_mutations(work, report):
    out = ['<section><h2>Mutation testing</h2><p>A detected fault means the expected test caught the injected fault. '
           'Failures in the corresponding logs are expected. Only predefined faults are counted.</p>'
           '<a href="mutations/control/log.html">View the control run without injected faults</a>'
           '<table><tr><th>Fault</th><th>Expected check</th><th>Result</th></tr>']
    labels = {"detected": "Detected", "survived": "Survived", "error": "Execution error"}
    for entry in report["results"]:
        key = escape(entry["id"])
        status = entry["status"]
        link = f"mutations/{key}/log.html"
        name = f'<a href="{link}">{key}</a>' if (work / link).exists() else key
        details = escape(entry["find"] + " → " + entry["replace"] + "\n" + entry["reason"])
        style = "ok" if status == "detected" else "bad"
        out.append(f'<tr><td>{name}<details><summary>Changes and diagnostics</summary><pre>{details}</pre></details></td>'
                   f'<td>{escape(entry["expect"])}</td><td class="{style}">{labels[status]}</td></tr>')
    return "".join(out) + "</table></section>"


def render(work, error=""):
    config = read(work / "target.json")
    summary = read(work / "summary.json")
    coverage = read(work / "coverage.json")
    faults = read(work / "mutations.json")
    board = escape(work.name.upper())
    ok = (not error and summary.get("complete") and summary["passed"] == summary["expected"]
          and (not faults or faults["detected"] == faults["total"]))
    label = '<b class="ok">Passed</b>' if ok else '<b class="bad">Failed</b>'
    out = [f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
           f'<title>{board} module validation</title><style>{STYLE}</style><main>'
           f'<header><h1>{board} module validation</h1>{label}</header>']
    out.append('<nav>' + " ".join(f'<a href="{p}">{title}</a>' for p, title in [
        ("report.html", "Test report"), ("log.html", "Execution log"), ("junit.xml", "JUnit"),
        ("coverage.json", "Coverage data"), ("mutations.json", "Mutation data")] if (work/p).exists()) + '</nav>')
    if error:
        out.append('<section class="bad">' + escape(error) + '</section>')
    if summary:
        out.append(f'<section class="stats"><div>Tests passed<b>{summary["passed"]} / {summary["expected"]}</b></div>')
        if coverage:
            for key, title in (("lines", "Line coverage"), ("branches", "Branch coverage")):
                out.append(f'<div>{title}<b>{metric(coverage["total"][key])}</b></div>')
        if faults:
            out.append(f'<div>Faults detected<b>{faults["detected"]} / {faults["total"]}</b></div>')
        out.append('</section>')
        for test in summary["results"]:
            if test["status"] != "PASS":
                out.append(f'<pre class="bad">{escape(test["name"])}  {escape(test["message"])}</pre>')
    if coverage:
        out.append(section_coverage(coverage, Path(config["manifest"]).parent))
    if faults:
        out.append(section_mutations(work, faults))
    if config:
        out.append('<small>' + ' · '.join(f'{escape(k)} {escape(v)}' for k, v in config["modules"].items())
                   + '<br>ELF SHA-256 <code>' + config["elfSha256"] + '</code></small>')
    out.append('</main></html>')
    (work / "quality.html").write_text("".join(out), encoding="utf-8")
