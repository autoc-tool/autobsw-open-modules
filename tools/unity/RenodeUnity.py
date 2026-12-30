"""Robot Framework transport for the common AutoBsw test executable."""
import base64
import hashlib
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time

from robot.api.deco import keyword, library
from robot.libraries.BuiltIn import BuiltIn
from robot.libraries.Remote import Remote


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@library(scope="SUITE")
class RenodeUnity:
    def __init__(self, target):
        self.work = Path(target).parent
        self.config = json.loads(Path(target).read_text(encoding="utf-8"))
        self.board = self.config["board"]
        self.elf = Path(self.config["elf"])
        self.gen = Path(self.config["manifest"]).parent
        self.process = None
        self.symbols = {}
        self.ready = False
        self.pending = None
        nm = subprocess.check_output(["arm-none-eabi-nm", self.elf], text=True)
        for line in nm.splitlines():
            m = re.fullmatch(r"([0-9a-fA-F]+) . (Unity\w+|_ebss|_etext)", line)
            if m:
                self.symbols[m[2]] = int(m[1], 16)

    def _remote(self, method, *args):
        return self.client.run_keyword(method, list(args), {})

    @keyword
    def execute_command(self, command):
        return self._remote("ExecuteCommand", command)

    def _advance(self, ms):
        self.execute_command(f'emulation RunFor "{ms/1000:.3f}"')

    def _read(self, symbol, delta=0):
        address = self.symbols[symbol] + delta
        return int(self.execute_command(f"sysbus ReadDoubleWord {address:#x}").strip(), 0)

    def _write(self, symbol, value, delta=0):
        address = self.symbols[symbol] + delta
        self.execute_command(f"sysbus WriteDoubleWord {address:#x} {value:#x}")

    def _path(self, path):
        return "@" + path.as_posix().replace(" ", "\\ ")

    def _configure(self, external_port):
        platform = (HERE.parent / "target" / (self.board + ".repl")).read_text()
        tests = [ROOT / "modules" / p / "tests" for p in self.config["packages"]]
        self.execute_command(f'mach create "{self.board}"')
        for folder in tests:
            for src in sorted(folder.glob("*.cs")):
                self.execute_command("include " + self._path(src))
            if (folder / "test.repl").exists():
                platform += "\n" + (folder / "test.repl").read_text()
            peripherals = folder / "peripherals.json"
            if peripherals.exists():
                assets = json.loads(peripherals.read_text(encoding="utf-8"))
                for src in assets.get("include", []):
                    self.execute_command("include " + self._path(self.gen / src))
                for pattern in assets.get("repl", []):
                    fragments = sorted(self.gen.glob(pattern))
                    if not fragments:
                        raise FileNotFoundError(pattern)
                    for fragment in fragments:
                        platform += "\n" + fragment.read_text()
        repl = self.session / "board.repl"
        repl.write_text(platform.replace("@NVIC@", "nvic0" if self.board == "mcm7" else "nvic"), encoding="ascii")
        self.execute_command("machine LoadPlatformDescription " + self._path(repl))
        self.execute_command("sysbus LoadELF " + self._path(self.elf))
        if self.board == "mcm7":
            self.execute_command("include " + self._path(HERE.parent / "target/autoc_core_release.py"))
            for i in range(4):
                self.execute_command(f"sysbus.coreid{i} WriteDoubleWord 0 {i}")
                self.execute_command(f"sysbus.cpu{i} Reset")
                if i:
                    self.execute_command(f"sysbus.cpu{i} IsHalted true")
            self.execute_command("autoc_core_release")
        for folder in tests:
            setup = folder / "connect.resc"
            if setup.exists():
                for command in setup.read_text().splitlines():
                    if command.strip():
                        self.execute_command(command.replace("@PORT@", str(external_port))
                                             .replace("@WORK@", self.session.as_posix()))
        self._advance(450)
        count = self._read("UnityCases")
        for core in range(4 if self.board == "mcm7" else 1):
            delta = core * 4
            if self._read("UnityCycles", delta):
                continue
            reads = self._read("UnityEventReads", delta)
            mask = self._read("UnityEventMask", delta)
            rc = self._read("UnityEventStatus", delta)
            expected = self._read("UnityExpectedEvent")
            code = "BOOT_NO_CALLBACK"
            if reads and rc == 0 and not (mask & expected):
                code = "BOOT_EVENT_MASK"
            raise AssertionError(f"{code} core={core} callbacks=0 GetEvent calls={reads} "
                                 f"rc={rc} mask={mask:#x} expected={expected:#x}")
        if count != len(self.config["cases"]):
            raise AssertionError(f"Unity registered {count} cases, expected {len(self.config['cases'])}")

    @keyword
    def boot_unity_session(self):
        name = BuiltIn().get_variable_value("${SUITE NAME}").split(".")[-1]
        self.session = Path(tempfile.mkdtemp(prefix=name + "-", dir=self.work))
        return self._start()

    def _start(self):
        if hashlib.sha256(self.elf.read_bytes()).hexdigest() != self.config["elfSha256"]:
            raise RuntimeError("Test ELF changed")
        # Retry only the transport handshake. Never retry firmware setup or a test.
        for attempt in range(1, 4):
            try:
                self._launch(attempt)
                break
            except TimeoutError:
                self.stop_unity_session()
                if attempt == 3:
                    raise
        external_port = free_port()
        self._configure(external_port)
        self.ready = True
        return self.board, external_port

    def _launch(self, attempt):
        port = free_port()
        with (self.session / "renode.log").open("a") as log:
            print(f"Startup attempt {attempt}, port {port}", file=log, flush=True)
            self.process = subprocess.Popen(
                [shutil.which("renode.exe"), "--disable-gui", "--hide-log", "--robot-server-port", str(port)],
                cwd=self.session, stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic() + 25
        error = None
        while True:
            if self.process.poll() is not None or time.monotonic() >= deadline:
                with (self.session / "renode.log").open("a") as log:
                    print(f"Exit={self.process.poll()}, transport error={error}", file=log)
                raise TimeoutError(f"Renode did not start. See {self.session / 'renode.log'}") from error
            try:
                self.client = Remote(f"http://localhost:{port}/", timeout="20s")
                if "ExecuteCommand" in self.client.get_keyword_names():
                    break
            except (RuntimeError, OSError) as exc:
                error = exc
            time.sleep(0.1)

    def _snapshot(self):
        self.execute_command("include " + self._path(HERE / "snapshot.py"))
        def read_region(address, size):
            reply = self.execute_command(f"unity_snapshot {address} {size}")
            data = base64.b64decode(reply.strip(), validate=True)
            if len(data) != size:
                raise ValueError("Incomplete coverage snapshot")
            return data

        segment = self.session / f"snapshot-{len(list(self.session.glob('snapshot-*')))}"
        segment.mkdir()
        (segment / "flash.bin").write_bytes(read_region(0, self.symbols["_etext"]))
        (segment / "ram.bin").write_bytes(read_region(0x20000000, self.symbols["_ebss"] - 0x20000000))
        (segment / "head.txt").write_text(str(self._read("UnityGcovHead")))

    @keyword
    def stop_unity_session(self):
        try:
            if self.ready and self.config.get("coverage"):
                self._snapshot()
        finally:
            self.ready = False
            if self.process is not None and self.process.poll() is None:
                self.process.terminate()
                self.process.wait(timeout=10)
            self.process = None

    @keyword
    def restart_unity_session(self):
        self.stop_unity_session()
        self._start()

    def _log(self):
        text = bytearray()
        for i in range(0, 512, 4):
            word = self._read("UnityLog", i).to_bytes(4, "little")
            text.extend(word)
            if 0 in word:
                break
        return text.split(b"\0")[0].decode("utf-8", "replace")

    @keyword
    def start_unity_case(self, wait_input=False):
        name = BuiltIn().get_variable_value("${TEST NAME}")
        if name not in self.config["cases"]:
            raise AssertionError(f"Unknown Unity test {name}")
        buf = name.encode("ascii") + b"\0"
        if len(buf) > 96:
            raise ValueError("Test name too long")
        if self._read("UnityState") in (1, 2, 3):
            raise AssertionError("Previous Unity case is still active")
        for i in range(0, len(buf), 4):
            self._write("UnityRequest", int.from_bytes(buf[i:i+4], "little"), i)
        self.pending = name
        self._write("UnityState", 1)
        if wait_input:
            for _ in range(30):
                self._advance(1)
                if self._read("UnityState") == 3:
                    return
            raise AssertionError("Missing ready signal: " + self._log())

    @keyword
    def expect_unity_pass(self):
        name = BuiltIn().get_variable_value("${TEST NAME}")
        if not name or self.pending != name:
            raise AssertionError("Missing request for " + str(name))
        self.pending = None
        for _ in range(15):
            self._advance(15)
            state = self._read("UnityState")
            if state >= 4:
                break
        log = self._log()
        if state == 5:
            raise AssertionError(f"UNITY_ASSERT [{name}] {log}")
        if state != 4:
            raise AssertionError(f"Unity state {state} for {name}: {log}")
        print(f"UNITY_PASS [{name}]\n{log}")

    @keyword
    def run_unity_case(self):
        self.start_unity_case()
        self.expect_unity_pass()

    @keyword
    def check_periodic_callbacks(self, period_ms: int, window_ms: int):
        if period_ms <= 0 or window_ms < period_ms or window_ms % period_ms:
            raise ValueError("The observation window must contain whole periods")
        expected = window_ms // period_ms
        cores = 4 if self.board == "mcm7" else 1
        def counts():
            return [self._read("UnityCycles", 4*i) for i in range(cores)]
        before = counts()
        for _ in range(2):
            self._advance(window_ms)
            after = counts()
            if any(y - x != expected for x, y in zip(before, after)):
                raise AssertionError(f"Expected {expected} callbacks on each core: {before} -> {after}")
            before = after

    @keyword
    def renode_keyword(self, method, *args):
        return self._remote(method, *args)
