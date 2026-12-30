"""Resolve the public Windows CLI once, then install that exact release on each runner."""
import argparse
from hashlib import sha256
from http.client import IncompleteRead
from io import BytesIO
from itertools import count
import json
import os
from pathlib import Path
import re
import stat
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
import zipfile

REPOSITORY = "autoc-tool/autobsw-open-modules"
RELEASES = f"https://api.github.com/repos/{REPOSITORY}/releases"
TAG = re.compile(r"ci-cli-v((?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2})")
EXE = "autobsw.exe"
MAX_ZIP = 64 * 1024 * 1024
MAX_EXE = 128 * 1024 * 1024


class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("Refusing insecure release redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request_for(url):
    request = Request(url)
    # Use the disposable read-only job token on the release listing alone.
    token = os.getenv("CLI_DISCOVERY_TOKEN")
    if token and url.startswith(RELEASES + "?"):
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    return request


def fetch(url, limit):
    opener = build_opener(SecureRedirect())
    for attempt in range(3):
        try:
            with opener.open(request_for(url), timeout=60) as response:
                data = response.read(limit + 1)
                if len(data) > limit:
                    raise ValueError(f"Release response too large: {url}")
                return data, response.headers.get("Link", "")
        except HTTPError as error:
            if error.code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                raise
        except (URLError, TimeoutError, ConnectionError, IncompleteRead):
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def archive_name(tag):
    match = TAG.fullmatch(tag)
    if not match:
        raise ValueError(f"Invalid CLI release tag: {tag}")
    return f"autobsw-{match[1]}-windows-x64.zip"


def resolve():
    latest = None
    for page in count(1):
        url = f"{RELEASES}?per_page=100&page={page}"
        data, links = fetch(url, 16 * 1024 * 1024)
        releases = json.loads(data)
        if not isinstance(releases, list):
            raise ValueError("Expected an array of GitHub releases")
        for release in releases:
            if (not isinstance(release, dict) or not isinstance(release.get("tag_name"), str)
                    or type(release.get("draft")) is not bool or type(release.get("prerelease")) is not bool):
                raise ValueError("Malformed GitHub release")
            match = TAG.fullmatch(release["tag_name"])
            if not match or release["draft"] or release["prerelease"]:
                continue
            version = tuple(map(int, match[1].split(".")))
            if latest is None or version > latest[0]:
                latest = version, release
        # Always construct the next request from the fixed public repository.
        if 'rel="next"' not in links and (links or len(releases) < 100):
            break

    if latest is None:
        raise ValueError("No stable public CLI release found")
    # Check completeness only after selection. Never fall back to an older build.
    release = latest[1]
    tag = release["tag_name"]
    name = archive_name(tag)
    assets = release.get("assets")
    if not isinstance(assets, list) or not all(isinstance(item, dict) for item in assets):
        raise ValueError(f"Missing or malformed assets for {tag}")
    for required in (name, name + ".sha256"):
        matches = [item for item in assets if item.get("name") == required]
        if (len(matches) != 1 or matches[0].get("state", "uploaded") != "uploaded"
                or matches[0].get("size") == 0):
            raise ValueError(f"Expected one uploaded {required} for {tag}")
    return tag


def install(tag, directory):
    name = archive_name(tag)
    url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{name}"
    checksum, _ = fetch(url + ".sha256", 1024)
    if (not re.fullmatch(rb"[0-9a-fA-F]{64}", checksum[:64])
            or checksum[64:] != f"  {name}\n".encode("ascii")):
        raise ValueError(f"Invalid checksum manifest for {name}")
    data, _ = fetch(url, MAX_ZIP)
    if sha256(data).hexdigest().encode("ascii") != checksum[:64].lower():
        raise ValueError(f"SHA-256 mismatch for {name}")

    with zipfile.ZipFile(BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) != 1:
            raise ValueError(f"Expected only {EXE} in {name}")
        entry = entries[0]
        if (entry.orig_filename != EXE or entry.filename != EXE or entry.flag_bits & 1
                or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG)
                or entry.external_attr & (stat.FILE_ATTRIBUTE_DIRECTORY | stat.FILE_ATTRIBUTE_REPARSE_POINT)
                or not 0 < entry.file_size <= MAX_EXE):
            raise ValueError(f"Expected a single regular {EXE} in {name}")
        executable = archive.read(entry)

    directory = directory.absolute()
    if directory.resolve() != directory:
        raise ValueError(f"Expected an unlinked output directory: {directory}")
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / EXE
    with destination.open("xb") as stream:
        stream.write(executable)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("resolve")
    command = commands.add_parser("install")
    command.add_argument("tag")
    command.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        print(resolve() if args.command == "resolve" else install(args.tag, args.directory))
    except (OSError, ValueError, RuntimeError, IncompleteRead, zipfile.BadZipFile) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
