"""Run the public black-box suite against a prebuilt AutoBsw CLI."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, default=os.getenv("AUTOBSW_EXE") or
                        ROOT / ("autobsw.exe" if os.name == "nt" else "autobsw"))
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, AUTOBSW_EXE=str(exe), AUTOBSW_MODULES=str(ROOT / "modules"),
                   AUTOBSW_HOME=str(Path(temp) / "account"), AUTOBSW_OPEN_MODULES_DIR=str(ROOT))
        env.pop("AUTOBSW_LICENSE", None)
        subprocess.run(["cargo", "test", "--locked"], cwd=ROOT, env=env, check=True)
        projects = sorted(ROOT.glob("examples/*/AutoBsw.abp"))
        projects += sorted(ROOT.glob("modules/*/examples/*/AutoBsw.abp"))
        for index, project in enumerate(projects):
            for op in ("verify", "generate"):
                cmd = [exe, op, "--all", "--project", project]
                if op == "generate":
                    cmd.extend(["--out", Path(temp) / str(index)])
                result = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True)
                if result.returncode:
                    raise RuntimeError(f"{op} {project}: {result.stdout[:1200]!r} {result.stderr[:500]!r}")
        print(f"Verified and generated {len(projects)} examples without credentials")


if __name__ == "__main__":
    main()
