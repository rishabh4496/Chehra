"""Authenticated, framed IPC worker. Standard output is reserved for replies."""

import hmac
import json
import os
import re
import struct
import sys
from typing import BinaryIO, TypedDict

MAX_FRAME = 65_536
VERSION = 1


class Reply(TypedDict):
    version: int
    id: str
    kind: str


def hex_string(value: object, size: int) -> bool:
    return isinstance(value, str) and len(value) == size and re.fullmatch(r"[0-9a-f]+", value) is not None


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


class Session:
    def __init__(self, token: str):
        if not hex_string(token, 64):
            raise ValueError("invalid token")
        self.token = token
        self.negotiated = False

    def handle(self, frame: bytes) -> Reply:
        if not 0 < len(frame) <= MAX_FRAME:
            raise ValueError("invalid frame size")
        request = json.loads(frame.decode("utf-8"), object_pairs_hook=unique_object)
        if not isinstance(request, dict) or set(request) != {"version", "token", "id", "kind", "payload"}:
            raise ValueError("invalid request")
        token = request["token"]
        if not hex_string(token, 64) or not hmac.compare_digest(token, self.token):
            raise ValueError("authentication failed")
        if type(request["version"]) is not int or request["version"] != VERSION or not hex_string(request["id"], 32):
            raise ValueError("invalid version or id")
        payload = request["payload"]
        if not isinstance(payload, dict):
            raise ValueError("invalid payload")
        if request["kind"] == "hello" and not self.negotiated and set(payload) == {"versions"}:
            versions = payload["versions"]
            if (not isinstance(versions, list) or len(versions) > 16
                    or any(type(v) is not int or v < 0 or v > 2**64 - 1 for v in versions)
                    or VERSION not in versions):
                raise ValueError("no supported version")
            self.negotiated = True
            kind = "hello"
        elif request["kind"] == "ping" and self.negotiated and not payload:
            kind = "pong"
        else:
            raise ValueError("invalid session operation")
        return {"version": VERSION, "id": request["id"], "kind": kind}


def read_exact(stream: BinaryIO, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        block = stream.read(size - len(data))
        if not block:
            raise ValueError("truncated frame")
        data.extend(block)
    return bytes(data)


def read_frame(stream: BinaryIO) -> bytes | None:
    first = stream.read(1)
    if not first:
        return None
    size = struct.unpack(">I", first + read_exact(stream, 3))[0]
    if not 0 < size <= MAX_FRAME:
        raise ValueError("invalid frame size")
    return read_exact(stream, size)


def main() -> int:
    try:
        session = Session(os.environ.pop("CHEHRA_SESSION_TOKEN", ""))
        while (frame := read_frame(sys.stdin.buffer)) is not None:
            reply = json.dumps(session.handle(frame), separators=(",", ":")).encode()
            sys.stdout.buffer.write(struct.pack(">I", len(reply)) + reply)
            sys.stdout.buffer.flush()
            print('{"event":"ipc_request_completed"}', file=sys.stderr)
    except (ValueError, OSError, RecursionError):
        print('{"event":"ipc_session_rejected"}', file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
