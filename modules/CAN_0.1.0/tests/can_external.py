"""Robot library: Renode 1.17 External Control client for can_external.

The wire format matches tools/external_control_client in Renode 1.17.
A background reader acknowledges CAN events immediately so the emulation
does not stall while a frame is queued for the test.
"""

import socket
import struct
import threading
import time

CMD_CHECK_VERSION = 0
CMD_GET_MACHINE = 3
CMD_CAN_BUS = 9
TYPE_REQUEST = 0
TYPE_EVENT = 1
TYPE_SUCCESS = 2
TYPE_ERROR = 4
CLIENT_INITIATED = 0x8000
OP_SEND_FRAME = 0
OP_REGISTER_CALLBACKS = 2
IO_TIMEOUT_S = 3.0

_client = None


def _num(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return int(str(value), 0)


def _message(command, msg_type, extra=b""):
    return struct.pack("<HB", command, msg_type) + extra


def _expect_ok(payload, command):
    if len(payload) < 3:
        raise RuntimeError("short Renode payload")
    got, msg_type = struct.unpack_from("<HB", payload)
    body = payload[3:]
    if got != command or msg_type != TYPE_SUCCESS:
        text = body.decode("utf-8", "replace").replace("\0", "").strip()
        raise RuntimeError(text or f"Renode status {msg_type} on command {got}")
    return body


def _parse_event(body):
    if len(body) < 20:
        return None
    length = struct.unpack_from("<i", body, 12)[0]
    can_id = struct.unpack_from("<I", body, 16)[0]
    if length < 0 or length > 64 or len(body) < 20 + length:
        return None
    return can_id, bytes(body[20 : 20 + length])


def _read_exact(sock, count):
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise ConnectionError("Renode socket closed")
        buf += chunk
    return bytes(buf)


class CanExternalClient:
    def __init__(self, host, port, machine, bus):
        self.host = host
        self.port = int(port)
        self.machine = machine
        self.bus = bus
        self.sock = None
        self._stop = False
        self._next = 0
        self._thread = None
        self._write_lock = threading.Lock()
        self._cv = threading.Condition()
        self._responses = {}
        self._frames = []

    def connect(self):
        self.sock = socket.create_connection((self.host, self.port), IO_TIMEOUT_S)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock.settimeout(None)
        self._thread = threading.Thread(target=self._read_loop, name="can-external", daemon=True)
        self._thread.start()
        version = self._request(_message(CMD_CHECK_VERSION, TYPE_REQUEST, struct.pack("<I", 0)))
        _expect_ok(version, CMD_CHECK_VERSION)
        machine = self._request(
            _message(
                CMD_GET_MACHINE,
                TYPE_REQUEST,
                struct.pack("<I", len(self.machine.encode())) + self.machine.encode(),
            )
        )
        machine_body = _expect_ok(machine, CMD_GET_MACHINE)
        machine_id = struct.unpack_from("<i", machine_body)[0]
        bus = self.bus.encode()
        lookup = struct.pack("<iiI", -1, machine_id, len(bus)) + bus
        can = self._request(_message(CMD_CAN_BUS, TYPE_REQUEST, lookup))
        can_body = _expect_ok(can, CMD_CAN_BUS)
        self.instance_id = struct.unpack_from("<i", can_body)[0]
        if self.instance_id < 0:
            raise RuntimeError(f"Renode CAN instance {self.instance_id}")
        header = struct.pack("<ib", 0, OP_REGISTER_CALLBACKS)
        registered = self._request(
            _message(CMD_CAN_BUS, TYPE_REQUEST, header + struct.pack("<i", 0))
        )
        _expect_ok(registered, CMD_CAN_BUS)

    def close(self):
        self._stop = True
        sock = self.sock
        self.sock = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=1)
            self._thread = None
        with self._cv:
            self._cv.notify_all()

    def clear(self):
        with self._cv:
            self._frames.clear()

    def send(self, can_id, data):
        payload = struct.pack("<ib", self.instance_id, OP_SEND_FRAME)
        payload += struct.pack("<iI", len(data), can_id & 0xFFFFFFFF)
        payload += data
        response = self._request(_message(CMD_CAN_BUS, TYPE_REQUEST, payload))
        _expect_ok(response, CMD_CAN_BUS)

    def wait(self, can_id, timeout):
        deadline = time.monotonic() + float(timeout)
        with self._cv:
            while True:
                for index, (frame_id, data) in enumerate(self._frames):
                    if frame_id == can_id:
                        del self._frames[index]
                        return list(data)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"no CAN frame 0x{can_id:X} in {timeout}s")
                self._cv.wait(remaining)

    def _request(self, payload):
        message_id = CLIENT_INITIATED | (self._next & 0x7FFF)
        self._next = (self._next + 1) & 0x7FFF
        self._write(message_id, payload)
        deadline = time.monotonic() + IO_TIMEOUT_S
        with self._cv:
            while message_id not in self._responses:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self._stop:
                    raise TimeoutError("Renode response timeout")
                self._cv.wait(remaining)
            return self._responses.pop(message_id)

    def _write(self, message_id, payload):
        frame = struct.pack("<HI", message_id & 0xFFFF, len(payload)) + payload
        with self._write_lock:
            if self.sock is None:
                raise ConnectionError("Renode socket closed")
            self.sock.sendall(frame)

    def _read_loop(self):
        try:
            while not self._stop:
                header = _read_exact(self.sock, 6)
                message_id, size = struct.unpack("<HI", header)
                payload = _read_exact(self.sock, size) if size else b""
                if message_id & CLIENT_INITIATED:
                    with self._cv:
                        self._responses[message_id] = payload
                        self._cv.notify_all()
                else:
                    self._on_server(message_id, payload)
        except (OSError, ConnectionError):
            with self._cv:
                self._stop = True
                self._cv.notify_all()

    def _on_server(self, message_id, payload):
        if len(payload) < 3:
            self._write(message_id, _message(CMD_CAN_BUS, TYPE_ERROR, b"short event"))
            return
        command, msg_type = struct.unpack_from("<HB", payload)
        if msg_type != TYPE_EVENT or command != CMD_CAN_BUS:
            self._write(message_id, _message(command, TYPE_ERROR, b"unsupported request"))
            return
        frame = _parse_event(payload[3:])
        self._write(message_id, _message(CMD_CAN_BUS, TYPE_SUCCESS))
        if frame is None:
            return
        with self._cv:
            self._frames.append(frame)
            self._cv.notify_all()


def connect_can_external(host="127.0.0.1", port=1234, machine="scm7", bus="sysbus.can_external"):
    """Open the External Control session and register for CAN frames."""
    global _client
    disconnect_can_external()
    client = CanExternalClient(str(host), _num(port), str(machine), str(bus))
    client.connect()
    _client = client


def disconnect_can_external():
    """Close the External Control session. Safe to call when already closed."""
    global _client
    if _client is not None:
        _client.close()
        _client = None


def clear_can_external_frames():
    """Drop frames received before this test case."""
    if _client is None:
        raise RuntimeError("CAN external client is not connected")
    _client.clear()


def send_can_external_frame(can_id, *data):
    """Inject one data frame onto can_external. Data arguments are bytes."""
    if _client is None:
        raise RuntimeError("CAN external client is not connected")
    if not data:
        raise ValueError("CAN frame needs at least one data byte")
    payload = bytes(_num(item) & 0xFF for item in data)
    _client.send(_num(can_id), payload)


def wait_for_can_external_frame(can_id, timeout=8):
    """Return the payload of the next frame with this id."""
    if _client is None:
        raise RuntimeError("CAN external client is not connected")
    return _client.wait(_num(can_id), timeout)


def _self_test():
    """Talk to a local stand-in of the External Control server."""
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    errors = []

    def serve(conn):
        try:
            _serve(conn)
        except Exception as exc:  # noqa: BLE001 - report the server-side failure
            errors.append(exc)
        finally:
            conn.close()

    def _serve(conn):
        def read_frame():
            header = _read_exact(conn, 6)
            message_id, size = struct.unpack("<HI", header)
            return message_id, _read_exact(conn, size) if size else b""

        def reply(message_id, payload):
            conn.sendall(struct.pack("<HI", message_id, len(payload)) + payload)

        for expected, extra in (
            (CMD_CHECK_VERSION, b""),
            (CMD_GET_MACHINE, struct.pack("<i", 7)),
            (CMD_CAN_BUS, struct.pack("<i", 4)),
            (CMD_CAN_BUS, b""),
        ):
            message_id, payload = read_frame()
            command = struct.unpack_from("<H", payload)[0]
            if command != expected:
                raise RuntimeError(f"expected command {expected}, got {command}")
            reply(message_id, _message(command, TYPE_SUCCESS, extra))

        message_id, payload = read_frame()
        body = payload[3:]
        length = struct.unpack_from("<i", body, 5)[0]
        can_id = struct.unpack_from("<I", body, 9)[0]
        if length != 2 or can_id != 0x222 or body[13:15] != b"\x10\x20":
            raise RuntimeError("unexpected transmit frame")
        event = struct.pack("<iQ", 0, 0) + struct.pack("<iI", 1, 0x654) + b"\x5a"
        reply(1, _message(CMD_CAN_BUS, TYPE_EVENT, event))
        ack_id, ack = read_frame()
        if ack_id != 1 or struct.unpack_from("<HB", ack) != (CMD_CAN_BUS, TYPE_SUCCESS):
            raise RuntimeError("missing event ack")
        reply(message_id, _message(CMD_CAN_BUS, TYPE_SUCCESS))

    thread = threading.Thread(target=lambda: serve(server.accept()[0]), daemon=True)
    thread.start()
    received = []

    def collect():
        try:
            received.append(wait_for_can_external_frame(0x654, timeout=2))
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    try:
        connect_can_external("127.0.0.1", port, "scm7", "sysbus.can_external")
        waiter = threading.Thread(target=collect)
        waiter.start()
        send_can_external_frame(0x222, 0x10, 0x20)
        waiter.join(timeout=3)
        if errors:
            raise errors[0]
        if received != [[0x5A]]:
            raise RuntimeError(f"unexpected rx {received}")
    finally:
        disconnect_can_external()
        server.close()
        thread.join(timeout=1)


if __name__ == "__main__":
    _self_test()
