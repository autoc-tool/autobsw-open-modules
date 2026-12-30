"""Install a signed release side by side and optionally switch one project instance."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
from urllib.request import HTTPRedirectHandler, build_opener
import zipfile

from module_signature import check_path, read_manifest, unique_object, verify_module

ROOT = Path(__file__).resolve().parents[1]
MAX_ARCHIVE = 128 * 1024 * 1024
MAX_EXPANDED = 512 * 1024 * 1024
VERSION = r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}"


class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("Refusing insecure release redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def check_repository(repository):
    if not re.fullmatch(r"[A-Za-z0-9_-]+/[A-Za-z0-9_-][A-Za-z0-9_.-]*", repository):
        raise ValueError("Expected a GitHub repository in owner/name format")


def version_number(version):
    if not re.fullmatch(VERSION, version):
        raise ValueError("Expected a stable three-part version")
    return tuple(map(int, version.split(".")))


def latest_release(repository, name):
    """Use stable releases of the requested package, independent of the latest tool tag."""
    check_repository(repository)
    pattern = re.compile(rf"bsw-{name.upper()}-v({VERSION})")
    candidates = []
    opener = build_opener(SecureRedirect())
    for page in range(1, 51):
        url = f"https://api.github.com/repos/{repository}/releases?per_page=100&page={page}"
        with opener.open(url, timeout=60) as response:
            releases = json.loads(response.read(16 * 1024 * 1024))
        if not isinstance(releases, list):
            raise ValueError("Expected a list of releases")
        for release in releases:
            match = pattern.fullmatch(release["tag_name"])
            if match and not release["draft"] and not release["prerelease"]:
                version = match[1]
                expected = f"{name.upper()}_{version}.zip"
                if any(asset["name"] == expected for asset in release["assets"]):
                    candidates.append(version)
        if len(releases) < 100:
            break
    else:
        raise ValueError("Too many releases. Select an exact version")
    if not candidates:
        raise ValueError(f"No published release for {name}")
    return max(candidates, key=version_number)


def download(repository, name, version):
    check_repository(repository)
    url = (f"https://github.com/{repository}/releases/download/"
           f"bsw-{name.upper()}-v{version}/{name.upper()}_{version}.zip")
    with build_opener(SecureRedirect()).open(url, timeout=60) as response:
        return response.read(MAX_ARCHIVE + 1)


def payload(data, name, version):
    if len(data) > MAX_ARCHIVE:
        raise ValueError("Module ZIP is too large")
    prefix = f"{name.upper()}_{version}/"
    with zipfile.ZipFile(BytesIO(data)) as archive:
        paths = {}
        size = 0
        for item in archive.infolist():
            if (not item.filename.startswith(prefix) or item.orig_filename != item.filename
                    or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)):
                raise ValueError(f"Unexpected ZIP entry {item.filename}")
            relative = item.filename[len(prefix):]
            check_path(relative)
            if relative.lower() in paths:
                raise ValueError(f"Duplicate ZIP entry {relative}")
            paths[relative.lower()] = item
            size += item.file_size
            if size > MAX_EXPANDED:
                raise ValueError("Expanded module is too large")
        manifest = archive.read(prefix + "module.json")
        spec = read_manifest(manifest)
        if spec["name"] != name or spec["version"] != version:
            raise ValueError("Release identity mismatch")
        api = int((ROOT / "contracts/api-version.txt").read_text("ascii"))
        if type(spec["apiVersion"]) is not int or spec["apiVersion"] != api:
            raise ValueError("Incompatible module API")
        # Never extract arbitrary ZIP entries. Documentation, examples and test
        # harnesses outside the engine's signed input set stay in the source ZIP.
        required = ["module.sig", *spec["files"], *spec.get("scripts", [])]
        if spec.get("rules"):
            required.append(spec["rules"])
        files = {key: archive.read(prefix + key) for key in required}
        files["module.json"] = manifest
    digest = verify_module(files, (ROOT / "contracts/module-signing.pub").read_bytes())
    if not any(path.lower() == "license" for path in files):
        files["LICENSE"] = (ROOT / "LICENSE").read_bytes()
    return files, digest


def install(destination, files):
    if destination.exists() or destination.is_symlink():
        if destination.resolve(strict=True) != destination or not destination.is_dir():
            raise ValueError("Invalid existing module directory")
        for relative, data in files.items():
            path = destination / relative
            if relative == "LICENSE" and not path.exists():
                continue
            if path.resolve(strict=True) != path or path.read_bytes() != data:
                raise ValueError("Refusing to overwrite a different build of the same version")
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        ready = Path(temp) / "package"
        for relative, data in files.items():
            path = ready / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as output:
                output.write(data)
        ready.rename(destination)


def switch(project, instance, name, version, digest, modules, exe, automatic=False):
    if project.is_symlink() or project.suffix.lower() != ".abp":
        raise ValueError("Expected a regular .abp project")
    original = project.read_bytes()
    entry = json.loads(original.decode("utf-8-sig"), object_pairs_hook=unique_object)
    matches = [pin for key, pin in entry["modules"].items()
               if pin.get("package", key) == name and (instance is None or instance == key)]
    if len(matches) != 1:
        raise ValueError("Select one matching project instance with --instance")
    pin = matches[0]
    if automatic and version_number(version) < version_number(pin["version"]):
        raise ValueError("Automatic updates cannot downgrade a project")
    if version == pin["version"] and pin.get("sha256", digest) != digest:
        raise ValueError("The release conflicts with the current project lock")
    pin["version"] = version
    if "sha256" in pin:
        pin["sha256"] = digest
    with tempfile.NamedTemporaryFile(dir=project.parent, prefix="update_", suffix=".abp",
                                     delete=False) as f:
        candidate = Path(f.name)
    try:
        candidate.write_bytes((json.dumps(entry, ensure_ascii=False, indent=2) + "\n").encode())
        shutil.copymode(project, candidate)
        subprocess.run([exe.resolve(strict=True), "verify", "--project", candidate, "--all",
                        "--modules", modules], check=True)
        if project.read_bytes() != original:
            raise ValueError("Project changed during verification")
        candidate.replace(project)
    finally:
        candidate.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="Exact package name, e.g. Os")
    parser.add_argument("version", help="Exact version, e.g. 0.2.0, or latest with --repository")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path)
    source.add_argument("--repository", help="GitHub owner/repo hosting the release")
    parser.add_argument("--modules", type=Path, default=os.getenv("AUTOBSW_MODULES") or ROOT / "modules")
    parser.add_argument("--project", type=Path, help="Switch a project only after successful verification")
    parser.add_argument("--instance")
    parser.add_argument("--exe", type=Path, default=os.getenv("AUTOBSW_EXE") or
                        ROOT / ("autobsw.exe" if os.name == "nt" else "autobsw"))
    args = parser.parse_args()
    automatic = args.version == "latest" and args.repository is not None
    if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", args.name)
            or not (automatic or re.fullmatch(VERSION, args.version))):
        parser.error("Invalid package name or version")
    if args.instance and not args.project:
        parser.error("--instance requires --project")
    try:
        if automatic:
            args.version = latest_release(args.repository, args.name)
        if args.archive:
            with args.archive.open("rb") as source_file:
                data = source_file.read(MAX_ARCHIVE + 1)
        else:
            data = download(args.repository, args.name, args.version)
        files, digest = payload(data, args.name, args.version)
        modules = args.modules.resolve()
        dest = modules / f"{args.name.upper()}_{args.version}"
        install(dest, files)
        if args.project:
            switch(args.project, args.instance, args.name, args.version, digest, modules, args.exe, automatic)
        print(json.dumps({"installed": str(dest), "sha256": digest, "switched": bool(args.project)}))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, zipfile.BadZipFile,
            subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
