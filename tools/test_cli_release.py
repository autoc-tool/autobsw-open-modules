"""Offline CLI release resolution and installation checks."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from ci import cli_release as cli

TAG = "ci-cli-v1.10.0"
NAME = "autobsw-1.10.0-windows-x64.zip"
URL = f"https://github.com/autoc-tool/autobsw-open-modules/releases/download/{TAG}/{NAME}"


def release(version, **overrides):
    name = f"autobsw-{version}-windows-x64.zip"
    return {"tag_name": "ci-cli-v" + version, "draft": False, "prerelease": False,
            "assets": [{"name": name}, {"name": name + ".sha256"}], **overrides}


def archive(*entries):
    data = BytesIO()
    with zipfile.ZipFile(data, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for entry in entries:
            out.writestr(entry, b"test executable")
    return data.getvalue()


def downloads(data, manifest=None):
    checksum = f"{sha256(data).hexdigest()}  {NAME}\n".encode() if manifest is None else manifest
    return [(checksum, ""), (data, "")]


def command(*args):
    output = StringIO()
    with patch.object(sys, "argv", ["cli_release.py", *args]), redirect_stdout(output):
        cli.main()
    return output.getvalue()


class CliReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name).resolve() / "CLI files"
        self.fetch = self.enterContext(patch.object(cli, "fetch"))

    def test_highest_stable_cli_version_across_all_pages(self):
        other = release("12.0.0", tag_name="bsw-OS-v12.0.0")
        pages = [
            ([other] * 99 + [release("1.9.20")], ""),
            ([release("2.0.0", prerelease=True), release("7.0.0", draft=True),
              release("3.0.0-beta.1"), release("01.20.0"), release("3.0.0+build")],
             '<https://unrelated.invalid>; rel="next"'),
            ([release("1.10.0"), release("0.20.1", assets=[])], '<ignored>; rel="prev"'),
        ]
        self.fetch.side_effect = [(json.dumps(items).encode(), links) for items, links in pages]
        self.assertEqual(command("resolve"), TAG + "\n")
        endpoint = "https://api.github.com/repos/autoc-tool/autobsw-open-modules/releases"
        self.assertEqual([call.args[0] for call in self.fetch.call_args_list],
                         [f"{endpoint}?per_page=100&page={i}" for i in (1, 2, 3)])

    def test_incomplete_latest_release_never_falls_back(self):
        zip_asset = {"name": NAME}
        sidecar = {"name": NAME + ".sha256"}
        for assets in (None, [], [zip_asset], [sidecar], [zip_asset, sidecar, sidecar],
                       [zip_asset, {**sidecar, "state": "starter"}], [{**zip_asset, "size": 0}, sidecar]):
            with self.subTest(assets=assets):
                body = [release("1.9.0"), release("1.10.0", assets=assets)]
                self.fetch.return_value = json.dumps(body).encode(), ""
                with self.assertRaisesRegex(ValueError, TAG):
                    cli.resolve()

    def test_malformed_response_or_no_stable_cli_fails(self):
        for data in (b"not-json", b"{}", b"[]", b"[null]", b'[{"tag_name":"ci-cli-v1.2.0"}]',
                     json.dumps([release("3.0.0", draft=True)]).encode()):
            with self.subTest(data=data):
                self.fetch.return_value = data, ""
                with self.assertRaises(ValueError):
                    cli.resolve()

    def test_install_uses_exact_public_urls_and_prints_only_absolute_path(self):
        self.fetch.side_effect = downloads(archive("autobsw.exe"))
        result = command("install", TAG, str(self.directory))
        path = self.directory / "autobsw.exe"
        self.assertEqual(result, f"{path}\n")
        self.assertEqual(path.read_bytes(), b"test executable")
        self.assertEqual([call.args[0] for call in self.fetch.call_args_list], [URL + ".sha256", URL])
        self.assertEqual(list(self.directory.iterdir()), [path])
        path.write_bytes(b"existing")
        self.fetch.side_effect = downloads(archive("autobsw.exe"))
        with self.assertRaises(FileExistsError):
            cli.install(TAG, self.directory)
        self.assertEqual(path.read_bytes(), b"existing")

    def test_install_rejects_invalid_tag_before_any_request(self):
        for tag in ("bsw-CAN-v1.0.0", "../ci-cli-v1.0.0", "ci-cli-v1.02.3", TAG + "\n"):
            with self.assertRaises(ValueError):
                cli.install(tag, self.directory)
        self.fetch.assert_not_called()

    def test_bad_checksum_fails_before_opening_zip(self):
        self.fetch.side_effect = downloads(b"invalid ZIP", b"0" * 64 + f"  {NAME}\n".encode())
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            cli.install(TAG, self.directory)
        self.assertFalse(self.directory.exists())

    def test_manifest_requires_one_exact_filename_and_line(self):
        line = "a" * 64 + f"  {NAME}\n"
        for value in (line[:-1], line.replace("\n", "\r\n"), line.replace("  ", " "),
                      line.replace(NAME, "other.zip"), line + line, "x" + line[1:]):
            with self.subTest(value=value):
                self.fetch.side_effect = downloads(b"", value.encode())
                with self.assertRaisesRegex(ValueError, "checksum manifest"):
                    cli.install(TAG, self.directory)
        self.assertFalse(self.directory.exists())

    def test_install_rejects_rogue_entries_and_non_regular_files(self):
        symlink = zipfile.ZipInfo("autobsw.exe")
        symlink.external_attr = (stat.S_IFLNK | 0o777) << 16
        directory = zipfile.ZipInfo("autobsw.exe")
        directory.external_attr = stat.FILE_ATTRIBUTE_DIRECTORY
        for entries in ((), ("../autobsw.exe",), ("bin/autobsw.exe",), (r"..\autobsw.exe",),
                        ("/autobsw.exe",), ("autobsw.exe", "unwanted.dll"), (symlink,), (directory,)):
            with self.subTest(entries=entries):
                self.fetch.side_effect = downloads(archive(*entries))
                with self.assertRaises(ValueError):
                    cli.install(TAG, self.directory)
        self.assertFalse(self.directory.exists())
        self.assertFalse((self.directory.parent / "autobsw.exe").exists())

    def test_only_public_api_listing_uses_the_job_token(self):
        with patch.dict(os.environ, {"CLI_DISCOVERY_TOKEN": "test-only"}):
            request = cli.request_for(cli.RELEASES + "?per_page=100")
            self.assertEqual(request.get_header("Authorization"), "Bearer test-only")
            for url in (URL, URL + ".sha256", "https://other.invalid/"):
                self.assertFalse(cli.request_for(url).has_header("Authorization"))
            redirect = cli.SecureRedirect().redirect_request(request, None, 302, "", {}, URL)
            self.assertFalse(redirect.has_header("Authorization"))

    def test_insecure_redirect_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "insecure"):
            cli.SecureRedirect().redirect_request(None, None, 302, "", {}, "http://example.invalid")


if __name__ == "__main__":
    unittest.main()
