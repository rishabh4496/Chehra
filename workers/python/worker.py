"""Authenticated, framed IPC worker. Standard output is reserved for replies."""

import hmac
import json
import os
import re
import struct
import sys
from typing import BinaryIO, NotRequired, TypedDict

import project

MAX_FRAME = 65_536
VERSION = 1


class Reply(TypedDict):
    version: int
    id: str
    kind: str
    payload: NotRequired[dict]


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
    def __init__(self, token: str, service: project.Service | None = None):
        if not hex_string(token, 64):
            raise ValueError("invalid token")
        self.token = token
        self.negotiated = False
        self.service = service or project.Service()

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
        elif (request["kind"] == "project" and self.negotiated and set(payload) == {"op", "args"}
              and isinstance(payload["op"], str) and isinstance(payload["args"], dict)):
            return {"version": VERSION, "id": request["id"], "kind": "project",
                    "payload": self.project_reply(payload["op"], payload["args"])}
        else:
            raise ValueError("invalid session operation")
        return {"version": VERSION, "id": request["id"], "kind": kind}

    def project_reply(self, op: str, args: dict) -> dict:
        """Project failures are replies, not protocol violations; the session stays usable."""
        try:
            return {"ok": True, "result": self.service.call(op, args)}
        except project.ProjectError as exc:
            return {"ok": False, "code": exc.code, "message": exc.message, **exc.extra}
        except Exception:  # never leak paths or internals across the boundary
            print('{"event":"project_op_failed"}', file=sys.stderr)
            return {"ok": False, "code": "internal", "message": "Operation failed."}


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
    session = None
    try:
        session = Session(os.environ.pop("CHEHRA_SESSION_TOKEN", ""))
        while (frame := read_frame(sys.stdin.buffer)) is not None:
            message = session.handle(frame)
            reply = json.dumps(message, separators=(",", ":")).encode()
            if len(reply) > MAX_FRAME:
                message["payload"] = {"ok": False, "code": "response_too_large",
                                      "message": "Project response exceeds the IPC size limit."}
                reply = json.dumps(message, separators=(",", ":")).encode()
            sys.stdout.buffer.write(struct.pack(">I", len(reply)) + reply)
            sys.stdout.buffer.flush()
            print('{"event":"ipc_request_completed"}', file=sys.stderr)
    except (ValueError, OSError, RecursionError):
        print('{"event":"ipc_session_rejected"}', file=sys.stderr)
        return 1
    finally:
        if session is not None:
            session.service.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
