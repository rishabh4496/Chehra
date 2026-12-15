"""Local project lifecycle: safe paths, SQLite store, autosave recovery, media import, thumbnails, preferences.

A project is a directory `<name>.chehra`:
  project.db   last saved state (SQLite)
  work.db      working state while open; every committed transaction is durable (WAL, synchronous=FULL)
  project.guard OS-owned lock held while a worker has the project open
  assets/<xx>/<sha256>   immutable content-addressed media copies
  thumbs/<sha256>.png    generated thumbnails

Nothing here opens a project unless asked; `startup` only reports.
"""

import base64
import contextlib
import hashlib
import inspect
import json
import os
import re
import shutil
import sqlite3
import stat
import struct
import subprocess
import sys
import time
import uuid
import zlib
from pathlib import Path

SCHEMA_VERSION = 3
PROJECT_SUFFIX = ".chehra"
MAX_MEDIA_BYTES = 4 * 2**30
MAX_THUMB_SOURCE_PIXELS = 4_000_000  # shortcut: pure-Python PNG decode, raise with a vetted image library (Stage 08)
THUMB_EDGE = 96  # keeps the base64 thumbnail reply inside the 64 KiB IPC frame
MEDIA_PAGE_SIZE = 20
MAX_RECENT = 10
MAX_PREFS_BYTES = 65_536
MEDIA_EXTENSIONS = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
                    ".mp4": "video", ".mov": "video", ".mkv": "video"}
RESERVED_NAMES = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                  *(f"lpt{i}" for i in range(1, 10))}
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

MIGRATIONS = {
    1: ["""CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT""",
        """CREATE TABLE media(id INTEGER PRIMARY KEY, sha256 TEXT NOT NULL UNIQUE CHECK(length(sha256) = 64),
           name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('image', 'video')),
           size INTEGER NOT NULL CHECK(size >= 0), imported_at TEXT NOT NULL) STRICT"""],
    2: ["""ALTER TABLE media ADD COLUMN thumb_status TEXT NOT NULL DEFAULT 'none'
           CHECK(thumb_status IN ('none', 'ready', 'unsupported', 'failed'))"""],
    3: ["CREATE TABLE reference_set(id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL) STRICT"],
}


class ProjectError(Exception):
    def __init__(self, code: str, message: str, **extra):
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra


# ---------------------------------------------------------------- safe paths

def is_link(path) -> bool:
    return os.path.islink(path) or (hasattr(os.path, "isjunction") and os.path.isjunction(path))


def safe_name(value: object) -> str:
    """A single path component taken from user text; never a path."""
    if not isinstance(value, str):
        raise ProjectError("invalid_name", "Name must be text.")
    name = value.strip()
    if (not 1 <= len(name) <= 64 or re.search(r'[\x00-\x1f<>:"/\\|?*]', name) or name.endswith(".")
            or name.split(".")[0].lower() in RESERVED_NAMES):
        raise ProjectError("invalid_name", "Use 1-64 characters without / \\ : * ? \" < > | or a reserved device name.")
    return name


def absolute_path(value: object) -> Path:
    """A user-supplied absolute local path: no traversal, no network (UNC) paths."""
    if isinstance(value, Path):
        value = str(value)
    if not isinstance(value, str) or not value or len(value) > 1024 or "\x00" in value:
        raise ProjectError("unsafe_path", "Path must be a non-empty absolute path.")
    if value.startswith(("\\\\", "//")) or not os.path.isabs(value):
        raise ProjectError("unsafe_path", "Use a local absolute path; network paths are not allowed.")
    if ".." in re.split(r"[\\/]", value):
        raise ProjectError("unsafe_path", "Path traversal is not allowed.")
    return Path(os.path.abspath(value))


def plain_file(path: Path) -> Path:
    """A project-owned file read back for the UI or hashing must not be a link planted by a shared project."""
    if is_link(path) or is_link(path.parent) or not path.is_file():
        raise ProjectError("unsafe_path", "Project file is missing or is a link.")
    return path


def asset_path(root: Path, sha256: str) -> Path:
    if not HEX64.match(sha256):
        raise ProjectError("invalid_project", "Corrupt media record.")
    return root / "assets" / sha256[:2] / sha256


def thumb_path(root: Path, sha256: str) -> Path:
    if not HEX64.match(sha256):
        raise ProjectError("invalid_project", "Corrupt media record.")
    return root / "thumbs" / f"{sha256}.png"


# ---------------------------------------------------------------- SQLite

def connect(path: Path, wal: bool = False) -> sqlite3.Connection:
    con = sqlite3.connect(str(path), isolation_level=None, timeout=5)
    try:
        con.execute("PRAGMA trusted_schema=OFF")
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA synchronous=FULL")
        if wal:
            con.execute("PRAGMA journal_mode=WAL")
    except sqlite3.DatabaseError as exc:
        con.close()
        raise ProjectError("invalid_project", "Project database is unreadable or corrupt.") from exc
    return con


@contextlib.contextmanager
def txn(con: sqlite3.Connection):
    con.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def user_version(con) -> int:
    return con.execute("PRAGMA user_version").fetchone()[0]


def migrate(con: sqlite3.Connection, path: Path) -> int | None:
    """Bring a database to SCHEMA_VERSION. Returns the old version when a migration ran."""
    current = user_version(con)
    if current > SCHEMA_VERSION:
        raise ProjectError("newer_schema", f"Project schema {current} is newer than this app supports ({SCHEMA_VERSION}).")
    if current == SCHEMA_VERSION:
        return None
    if current:
        backup = path.with_name(f"{path.name}.v{current}.bak")
        if not backup.exists():
            dst = sqlite3.connect(str(backup))
            try:
                con.backup(dst)
            finally:
                dst.close()
    try:
        with txn(con):
            for version in range(current + 1, SCHEMA_VERSION + 1):
                for statement in MIGRATIONS[version]:
                    con.execute(statement)
                con.execute(f"PRAGMA user_version={version}")
    except sqlite3.Error as exc:
        raise ProjectError("migration_failed", f"Migration failed and was rolled back: {exc}") from exc
    return current


def check_database(con: sqlite3.Connection) -> None:
    try:
        ok = con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.DatabaseError as exc:
        raise ProjectError("invalid_project", "Project database is unreadable or corrupt.") from exc
    if not ok or not {"meta", "media"} <= tables:
        raise ProjectError("invalid_project", "Project database is corrupt or not a Chehra project.")


def meta(con, key: str) -> str | None:
    row = con.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def bump(con) -> None:
    con.execute("UPDATE meta SET value=CAST(value AS INTEGER)+1 WHERE key='revision'")


def copy_db(src: sqlite3.Connection, dest: Path, wal: bool) -> None:
    out = sqlite3.connect(str(dest))
    try:
        src.backup(out)
        if wal:
            out.execute("PRAGMA journal_mode=WAL")
    finally:
        out.close()


def remove_db(path: Path) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        with contextlib.suppress(FileNotFoundError):
            Path(str(path) + suffix).unlink()


# ---------------------------------------------------------------- process lock

def pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return kernel.GetLastError() == 5
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_lock(root: Path) -> dict | None:
    try:
        data = json.loads((root / "project.lock").read_text("utf-8"))
        return data if isinstance(data, dict) and type(data.get("pid")) is int else {"pid": -1}
    except FileNotFoundError:
        return None
    except (ValueError, OSError):
        return {"pid": -1}


def legacy_lock_is_live(root: Path) -> bool:
    _require_plain(root, "project.lock")
    lock = read_lock(root)
    return lock is not None and (lock["pid"] <= 0 or pid_alive(lock["pid"]))


def take_lock(root: Path):
    """Lock a stable file. The OS releases the lock when the worker exits."""
    _require_plain(root, "project.guard")
    guard = (root / "project.guard").open("a+b")
    try:
        guard.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        guard.close()
        raise ProjectError("locked", "Project is already open or its lock is unavailable.") from exc
    return guard


def lock_is_live(root: Path) -> bool:
    try:
        with take_lock(root):
            return legacy_lock_is_live(root)
    except ProjectError as exc:
        if exc.code != "locked":
            raise
        return True


# ---------------------------------------------------------------- thumbnails

def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def make_thumbnail(source: Path) -> tuple[str, bytes | None]:
    """Return (status, png bytes). Only 8-bit non-interlaced PNG is decoded by the built-in thumbnailer."""
    with open(source, "rb") as handle:
        file_size = os.fstat(handle.fileno()).st_size
        if handle.read(8) != PNG_SIGNATURE:
            return "unsupported", None
        idat, header = bytearray(), None
        while True:
            head = handle.read(8)
            if len(head) < 8:
                return "failed", None
            length, kind = struct.unpack(">I", head[:4])[0], head[4:]
            if length > file_size or (kind == b"IDAT" and (header is None or len(idat) + length > 20_000_000)):
                return "failed", None
            body = handle.read(length)
            crc = handle.read(4)
            if len(body) < length or len(crc) < 4 or struct.unpack(">I", crc)[0] != zlib.crc32(kind + body):
                return "failed", None
            if kind == b"IHDR":
                header = struct.unpack(">IIBBBBB", body) if length == 13 else None
            elif kind == b"IDAT":
                idat += body
            elif kind == b"IEND":
                break
    if header is None:
        return "failed", None
    width, height, depth, color, _compression, _filter, interlace = header
    channels = {0: 1, 2: 3, 4: 2, 6: 4}.get(color)
    if depth != 8 or interlace or channels is None:
        return "unsupported", None
    if width < 1 or height < 1 or width * height > MAX_THUMB_SOURCE_PIXELS:
        return "unsupported", None
    stride = width * channels
    expected = height * (stride + 1)
    inflater = zlib.decompressobj()
    try:
        raw = inflater.decompress(bytes(idat), expected + 1)
    except zlib.error:
        return "failed", None
    if len(raw) != expected or inflater.unconsumed_tail:
        return "failed", None
    step = max(1, -(-max(width, height) // THUMB_EDGE))
    out_w, out_h = -(-width // step), -(-height // step)
    rows, prior = [], bytearray(stride)
    for y in range(height):
        base = y * (stride + 1)
        ftype, line = raw[base], bytearray(raw[base + 1:base + 1 + stride])
        if ftype == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 255
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prior[i]) & 255
        elif ftype == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prior[i]) >> 1)) & 255
        elif ftype == 4:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                b, c = prior[i], (prior[i - channels] if i >= channels else 0)
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        elif ftype != 0:
            return "failed", None
        if y % step == 0:
            rows.append(line)
        prior = line
    out = bytearray()
    for line in rows[:out_h]:
        out.append(0)
        for x in range(0, width, step):
            px = line[x * channels:(x + 1) * channels]
            out += bytes(px[:3]) if color in (2, 6) else bytes((px[0],) * 3)
    png = (PNG_SIGNATURE + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", out_w, out_h, 8, 2, 0, 0, 0))
           + _png_chunk(b"IDAT", zlib.compress(bytes(out), 9)) + _png_chunk(b"IEND", b""))
    return "ready", png


# ---------------------------------------------------------------- project

MAGIC_CHECKS = {
    ".png": lambda h: h.startswith(PNG_SIGNATURE), ".jpg": lambda h: h.startswith(b"\xff\xd8\xff"),
    ".jpeg": lambda h: h.startswith(b"\xff\xd8\xff"),
    ".webp": lambda h: h[:4] == b"RIFF" and h[8:12] == b"WEBP", ".mkv": lambda h: h.startswith(b"\x1a\x45\xdf\xa3"),
    ".mp4": lambda h: h[4:8] == b"ftyp", ".mov": lambda h: h[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free"),
}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _require_plain(root: Path, *names: str) -> None:
    for name in names:
        target = root / name
        if is_link(target):
            raise ProjectError("unsafe_path", f"{name} must not be a link.")


class Project:
    def __init__(self, root: Path, con: sqlite3.Connection, guard, saved_revision: int):
        self.root, self.con, self.guard, self.saved_revision = root, con, guard, saved_revision

    # -- construction
    @classmethod
    def create(cls, parent, name) -> "Project":
        parent_path = absolute_path(parent)
        if not parent_path.is_dir():
            raise ProjectError("not_found", "Parent folder does not exist.")
        root = parent_path / (safe_name(name) + PROJECT_SUFFIX)
        try:
            root.mkdir()
        except FileExistsError:
            raise ProjectError("exists", "A project with that name already exists there.") from None
        (root / "assets").mkdir()
        (root / "thumbs").mkdir()
        con = connect(root / "project.db")
        try:
            migrate(con, root / "project.db")
            with txn(con):
                for key, value in (("project_id", uuid.uuid4().hex), ("name", safe_name(name)),
                                   ("created_at", now()), ("revision", "0")):
                    con.execute("INSERT INTO meta VALUES(?, ?)", (key, value))
        finally:
            con.close()
        return cls.open(root, None)

    @classmethod
    def inspect(cls, path) -> dict:
        """Read-only: does this project hold unsaved work from a crashed session?"""
        root = absolute_path(path)
        if not (root / "project.db").is_file():
            raise ProjectError("not_found", "Not a Chehra project folder.")
        pending = (root / "work.db").exists()
        return {"path": str(root), "recovery_pending": pending and not lock_is_live(root)}

    @classmethod
    def open(cls, path, recovery: str | None) -> "Project":
        root = absolute_path(path)
        saved = root / "project.db"
        if is_link(root) or not saved.is_file() or recovery not in (None, "recover", "discard"):
            raise ProjectError("not_found", "Not a Chehra project folder.")
        _require_plain(root, "project.db", "work.db", "assets", "thumbs",
                       "project.db-wal", "project.db-shm", "project.db-journal",
                       "work.db-wal", "work.db-shm", "work.db-journal")
        work = root / "work.db"
        guard = take_lock(root)
        con = None
        try:
            if legacy_lock_is_live(root):
                raise ProjectError("locked", "Project is already open in an earlier Chehra process.")
            if work.exists() and recovery is None:
                raise ProjectError("recovery_required", "Unsaved work from an earlier session was found.",
                                   modified=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(work.stat().st_mtime)))
            base = connect(saved)
            try:
                check_database(base)
                project_id = meta(base, "project_id")
                if not project_id:
                    raise ProjectError("invalid_project", "Project database has no identity.")
                if work.exists() and recovery == "recover":
                    con = connect(work)
                    check_database(con)
                    if meta(con, "project_id") != project_id:
                        raise ProjectError("recovery_identity", "The working database belongs to another project.")
                migrate(base, saved)
                saved_revision = int(meta(base, "revision") or 0)
                for name in ("assets", "thumbs"):
                    (root / name).mkdir(exist_ok=True)
                if con is not None:
                    migrate(con, work)
                    con.execute("PRAGMA journal_mode=WAL")
                else:
                    remove_db(work)
                    copy_db(base, work, wal=True)
                    con = connect(work, wal=True)
                (root / "project.lock").unlink(missing_ok=True)
            finally:
                base.close()
            return cls(root, con, guard, saved_revision)
        except BaseException:
            if con is not None:
                con.close()
            guard.close()
            raise

    # -- state
    def revision(self) -> int:
        return int(meta(self.con, "revision") or 0)

    def status(self) -> dict:
        return {"project_id": meta(self.con, "project_id"), "name": meta(self.con, "name"), "path": str(self.root),
                "dirty": self.revision() != self.saved_revision, "revision": self.revision(),
                "media_count": self.con.execute("SELECT COUNT(*) FROM media").fetchone()[0]}

    def list_media(self) -> list[dict]:
        cols = ("id", "sha256", "name", "kind", "size", "imported_at", "thumb_status")
        return [dict(zip(cols, row)) for row in self.con.execute(
            "SELECT id, sha256, name, kind, size, imported_at, thumb_status FROM media ORDER BY id")]

    def media_page(self, after=0) -> dict:
        if type(after) is not int or not 0 <= after <= 2**63 - 1:
            raise ProjectError("invalid_argument", "Invalid media page cursor.")
        cols = ("id", "sha256", "name", "kind", "size", "imported_at", "thumb_status")
        rows = self.con.execute(
            "SELECT id, sha256, substr(name, 1, 128), kind, size, substr(imported_at, 1, 32), "
            "thumb_status FROM media WHERE id > ? ORDER BY id LIMIT ?",
            (after, MEDIA_PAGE_SIZE + 1)).fetchall()
        page = [dict(zip(cols, row)) for row in rows[:MEDIA_PAGE_SIZE]]
        for item in page:
            if not HEX64.fullmatch(item["sha256"]):
                raise ProjectError("invalid_project", "Corrupt media record.")
        return {"media": page, "next_cursor": page[-1]["id"] if len(rows) > MEDIA_PAGE_SIZE else None}

    def verified_asset(self, sha256: str) -> Path:
        _require_plain(self.root, "assets")
        path = plain_file(asset_path(self.root, sha256))
        if path.stat().st_size > MAX_MEDIA_BYTES:
            raise ProjectError("media_integrity", "Stored media exceeds the import size limit.")
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != sha256:
                raise ProjectError("media_integrity", "Stored media failed its checksum.")
        return path

    def referenced(self) -> set[str]:
        return {r[0] for r in self.con.execute("SELECT sha256 FROM media")}

    # -- edits (each is one transaction)
    def rename(self, name) -> dict:
        clean = safe_name(name)
        with txn(self.con):
            self.con.execute("UPDATE meta SET value=? WHERE key='name'", (clean,))
            bump(self.con)
        return self.status()

    def import_media(self, source, *, generate_thumbnail=True) -> dict:
        src = absolute_path(source)
        try:
            info = src.lstat()
        except OSError:
            raise ProjectError("not_found", "Media file not found.") from None
        if is_link(src) or not stat.S_ISREG(info.st_mode):
            raise ProjectError("unsafe_path", "Import accepts regular files only, not links or devices.")
        kind = MEDIA_EXTENSIONS.get(src.suffix.lower())
        if kind is None:
            raise ProjectError("unsupported_format", "Unsupported media type.")
        if info.st_size > MAX_MEDIA_BYTES:
            raise ProjectError("too_large", "File exceeds the import size limit.")
        _require_plain(self.root, "assets", "thumbs")
        incoming = self.root / "assets" / f".incoming-{uuid.uuid4().hex}"
        digest, size = hashlib.sha256(), 0
        try:
            with open(src, "rb") as reader, open(incoming, "xb") as writer:
                head = reader.read(16)
                if not MAGIC_CHECKS[src.suffix.lower()](head):
                    raise ProjectError("unsupported_format", "File content does not match its extension.")
                chunk = head
                while chunk:
                    size += len(chunk)
                    if size > MAX_MEDIA_BYTES:
                        raise ProjectError("too_large", "File exceeds the import size limit.")
                    digest.update(chunk)
                    writer.write(chunk)
                    chunk = reader.read(1 << 20)
                writer.flush()
                os.fsync(writer.fileno())
            sha = digest.hexdigest()
            target = asset_path(self.root, sha)
            target.parent.mkdir(exist_ok=True)
            if is_link(target.parent):
                raise ProjectError("unsafe_path", "Project asset folder is a link.")
            if target.exists() or is_link(target):
                self.verified_asset(sha)
                incoming.unlink()
            else:
                os.replace(incoming, target)
                os.chmod(target, stat.S_IREAD)
        except BaseException:
            incoming.unlink(missing_ok=True)
            raise
        existing = self.con.execute("SELECT id FROM media WHERE sha256=?", (sha,)).fetchone()
        if existing:
            return {"duplicate": True, "sha256": sha, **self.status()}
        if not generate_thumbnail:
            thumb_status, png = "none", None
        else:
            thumb_status, png = ("unsupported", None) if kind == "video" else make_thumbnail(target)
        if png is not None:
            tmp = self.root / "thumbs" / f".tmp-{uuid.uuid4().hex}"
            tmp.write_bytes(png)
            os.replace(tmp, thumb_path(self.root, sha))
        display = re.sub(r"[\x00-\x1f]", "", src.name)[:128]
        with txn(self.con):
            self.con.execute("INSERT INTO media(sha256, name, kind, size, imported_at, thumb_status) VALUES(?,?,?,?,?,?)",
                             (sha, display, kind, size, now(), thumb_status))
            bump(self.con)
        return {"duplicate": False, "sha256": sha, "thumb_status": thumb_status, **self.status()}

    def thumbnail(self, sha256) -> str:
        if not isinstance(sha256, str) or not HEX64.match(sha256):
            raise ProjectError("invalid_argument", "Invalid media id.")
        row = self.con.execute("SELECT thumb_status FROM media WHERE sha256=?", (sha256,)).fetchone()
        if row is None:
            raise ProjectError("not_found", "No such media.")
        if row[0] != "ready":
            raise ProjectError("no_thumbnail", f"Thumbnail status: {row[0]}.")
        path = plain_file(thumb_path(self.root, sha256))
        with path.open("rb") as handle:
            png = handle.read(45_001)
        if len(png) > 45_000 or not png.startswith(PNG_SIGNATURE):
            raise ProjectError("no_thumbnail", "Thumbnail is invalid or exceeds the preview limit.")
        return "data:image/png;base64," + base64.b64encode(png).decode()

    def verify(self) -> dict:
        bad = []
        damaged_count = 0
        referenced = self.referenced()
        for sha in sorted(referenced):
            try:
                self.verified_asset(sha)
                ok = True
            except (OSError, ProjectError):
                ok = False
            if not ok:
                damaged_count += 1
                if len(bad) < MEDIA_PAGE_SIZE:
                    bad.append(sha[:64])
        result = {"checked": len(referenced), "damaged": bad}
        if damaged_count > len(bad):
            result["damaged_count"] = damaged_count
        return result

    # -- save / close
    def save(self) -> dict:
        tmp = self.root / "project.db.tmp"
        remove_db(tmp)
        copy_db(self.con, tmp, wal=False)
        with open(tmp, "r+b") as handle:
            os.fsync(handle.fileno())
        os.replace(tmp, self.root / "project.db")
        self.saved_revision = self.revision()
        return self.status()

    def save_as(self, parent, name) -> dict:
        clean = safe_name(name)
        parent_path = absolute_path(parent)
        if not parent_path.is_dir():
            raise ProjectError("not_found", "Parent folder does not exist.")
        dest = parent_path / (clean + PROJECT_SUFFIX)
        try:
            dest.mkdir()
        except FileExistsError:
            raise ProjectError("exists", "A project with that name already exists there.") from None
        try:
            (dest / "assets").mkdir()
            (dest / "thumbs").mkdir()
            for sha, thumb_status in self.con.execute("SELECT sha256, thumb_status FROM media"):
                src = self.verified_asset(sha)
                dst = asset_path(dest, sha)
                dst.parent.mkdir(exist_ok=True)
                shutil.copyfile(src, dst)
                with dst.open("rb") as handle:
                    if hashlib.file_digest(handle, "sha256").hexdigest() != sha:
                        raise ProjectError("media_integrity", "Media changed while copying.")
                if thumb_status == "ready":
                    # Copy the validated, bounded preview into independent storage.
                    png = base64.b64decode(self.thumbnail(sha).split(",", 1)[1])
                    thumb_path(dest, sha).write_bytes(png)
            copy_db(self.con, dest / "project.db.tmp", wal=False)
            fresh = connect(dest / "project.db.tmp")
            try:
                with txn(fresh):
                    fresh.execute("UPDATE meta SET value=? WHERE key='project_id'", (uuid.uuid4().hex,))
                    fresh.execute("UPDATE meta SET value=? WHERE key='name'", (clean,))
                    fresh.execute("DELETE FROM reference_set")  # Consent is scoped to the original project.
            finally:
                fresh.close()
            with (dest / "project.db.tmp").open("r+b") as handle:
                os.fsync(handle.fileno())
            os.replace(dest / "project.db.tmp", dest / "project.db")
            reopened = Project.open(dest, None)
        except BaseException:
            shutil.rmtree(dest, ignore_errors=True)
            raise
        try:
            finish(self.root, self.guard, self.con)
        except BaseException:
            reopened.close()
            raise
        self.root, self.con, self.guard, self.saved_revision = (reopened.root, reopened.con, reopened.guard,
                                                                reopened.saved_revision)
        return self.status()

    def close(self, discard: bool = False) -> None:
        if self.revision() != self.saved_revision and not discard:
            raise ProjectError("unsaved_changes", "Save or discard your changes before closing.")
        finish(self.root, self.guard, self.con)


def finish(root: Path, guard, con: sqlite3.Connection) -> None:
    """Close the working copy and release the OS lock even if cleanup fails."""
    try:
        con.close()
        remove_db(root / "work.db")
        saved = connect(root / "project.db")
        try:
            keep = {r[0] for r in saved.execute("SELECT sha256 FROM media")}
        finally:
            saved.close()
        for folder, suffix in (("assets", ""), ("thumbs", ".png")):
            _require_plain(root, folder)
            for entry in (root / folder).rglob("*"):
                if entry.is_file() and not is_link(entry) and entry.name.removesuffix(suffix) not in keep:
                    entry.chmod(stat.S_IWRITE | stat.S_IREAD)
                    entry.unlink()
    finally:
        guard.close()


# ---------------------------------------------------------------- preferences

PREF_DEFAULTS = {"version": 1, "reopen_last": False, "theme": "dark", "density": "studio",
                 "reduced_motion": False, "recent": []}
PREF_TYPES = {"reopen_last": bool, "reduced_motion": bool}
PREF_CHOICES = {"theme": ("dark", "light"), "density": ("studio", "compact")}


_VIDEO_GLOB = "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"
_IMAGE_GLOB = "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"
PICK_FILTERS = {
    "any": [],
    "video": [["Video", _VIDEO_GLOB]],
    "image": [["Images", _IMAGE_GLOB]],
    "media": [["Images and video", f"{_IMAGE_GLOB} {_VIDEO_GLOB}"]],
    "faceset": [["Chehra identity", "*.faceset3d"]],
}
PICK_SCRIPT = """
import json, sys, tkinter
from tkinter import filedialog
kind, title, types = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
root = tkinter.Tk()
root.withdraw()
root.attributes("-topmost", True)
if kind == "folder":
    picked = filedialog.askdirectory(parent=root, title=title, mustexist=True)
else:
    picked = filedialog.askopenfilename(parent=root, title=title, filetypes=[*map(tuple, types), ("All files", "*.*")])
root.destroy()
sys.stdout.write(json.dumps(picked or ""))
"""


def app_home() -> Path:
    override = os.environ.get("CHEHRA_HOME")
    if override:
        return absolute_path(override)
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    return Path(base) / "Chehra"


def validate_prefs(data: object) -> dict:
    if not isinstance(data, dict) or set(data) != set(PREF_DEFAULTS) or data["version"] != 1:
        raise ValueError("unexpected preference fields")
    for key, kind in PREF_TYPES.items():
        if type(data[key]) is not kind:
            raise ValueError(key)
    for key, choices in PREF_CHOICES.items():
        if data[key] not in choices:
            raise ValueError(key)
    recent = data["recent"]
    if not isinstance(recent, list) or len(recent) > MAX_RECENT:
        raise ValueError("recent")
    for item in recent:
        if (not isinstance(item, dict) or set(item) != {"path", "name", "last_opened"}
                or not all(isinstance(item[k], str) and len(item[k]) <= 1024 for k in item)):
            raise ValueError("recent entry")
        absolute_path(item["path"])
    return data


def load_prefs(home: Path) -> tuple[dict, list[str]]:
    """Returns (preferences, warnings). A corrupt file is preserved aside and replaced with defaults, loudly."""
    path = home / "preferences.json"
    try:
        if path.stat().st_size > MAX_PREFS_BYTES:
            raise ValueError("too large")
        return validate_prefs(json.loads(path.read_text("utf-8"))), []
    except FileNotFoundError:
        return json.loads(json.dumps(PREF_DEFAULTS)), []
    except (ValueError, OSError, ProjectError):
        aside = path.with_name(f"preferences.corrupt-{int(time.time())}.json")
        with contextlib.suppress(OSError):
            os.replace(path, aside)
        return json.loads(json.dumps(PREF_DEFAULTS)), [f"Preferences were unreadable and reset; the old file was kept as {aside.name}."]


def save_prefs(home: Path, prefs: dict) -> None:
    validate_prefs(prefs)
    home.mkdir(parents=True, exist_ok=True)
    tmp = home / f".preferences-{uuid.uuid4().hex}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(prefs, handle, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, home / "preferences.json")


class Service:
    """Stateful request handler: the open project lives for the life of the worker process."""

    def __init__(self, home: Path | None = None):
        self.home = home or app_home()
        self.project: Project | None = None

    def call(self, op: str, args: dict) -> dict:
        handler = getattr(self, "op_" + op.replace(".", "_"), None) if re.fullmatch(r"[a-z_.]{1,32}", op) else None
        if handler is None:
            raise ProjectError("unknown_op", "Unknown operation.")
        try:
            inspect.signature(handler).bind(**args)
        except TypeError:
            raise ProjectError("invalid_argument", "Wrong or missing arguments.") from None
        return handler(**args)

    def _need(self) -> Project:
        if self.project is None:
            raise ProjectError("no_project", "No project is open.")
        return self.project

    def _recent(self, root: Path, name: str) -> None:
        prefs, _ = load_prefs(self.home)
        entry = {"path": str(root), "name": name, "last_opened": now()}
        prefs["recent"] = [entry] + [r for r in prefs["recent"] if r["path"] != entry["path"]][:MAX_RECENT - 1]
        save_prefs(self.home, prefs)

    def _opened(self, project: Project) -> dict:
        self.project = project
        self._recent(project.root, meta(project.con, "name") or project.root.stem)
        return {"project": project.status(), **project.media_page()}

    # ---- operations
    def op_startup(self) -> dict:
        prefs, warnings = load_prefs(self.home)
        recent, recovery = [], []
        for item in prefs["recent"]:
            try:
                info = Project.inspect(item["path"])
                recent.append({**item, "exists": True})
                if info["recovery_pending"]:
                    recovery.append({"path": item["path"], "name": item["name"]})
            except ProjectError:
                recent.append({**item, "exists": False})
        auto = None
        if prefs["reopen_last"] and recent and recent[0]["exists"] and not recovery:
            auto = recent[0]["path"]
        shown = {k: v for k, v in prefs.items() if k != "recent"}
        return {"preferences": shown, "recent": recent, "recovery": recovery, "auto_open": auto,
                "warnings": warnings, "default_parent": str(Path.home() / "Documents")}

    def op_prefs_set(self, **changes) -> dict:
        prefs, _ = load_prefs(self.home)
        if not changes or set(changes) - (set(PREF_DEFAULTS) - {"recent", "version"}):
            raise ProjectError("invalid_argument", "Unknown or read-only preference.")
        try:
            save_prefs(self.home, {**prefs, **changes})
        except ValueError as exc:
            raise ProjectError("invalid_argument", f"Invalid preference value: {exc}") from None
        return {"preferences": {k: v for k, v in {**prefs, **changes}.items() if k != "recent"}}

    def op_project_create(self, parent, name) -> dict:
        if self.project:
            raise ProjectError("project_open", "Close the current project first.")
        return self._opened(Project.create(parent, name))

    def op_project_open(self, path, recovery=None) -> dict:
        if self.project:
            raise ProjectError("project_open", "Close the current project first.")
        return self._opened(Project.open(path, recovery))

    def op_project_discard_recovery(self, path) -> dict:
        if self.project:
            raise ProjectError("project_open", "Close the current project first.")
        Project.open(path, "discard").close(discard=True)
        return {}

    def op_project_save(self) -> dict:
        return {"project": self._need().save()}

    def op_project_save_as(self, parent, name) -> dict:
        project = self._need()
        status = project.save_as(parent, name)
        self._recent(project.root, status["name"])
        return {"project": status, **project.media_page()}

    def op_project_close(self, discard=False) -> dict:
        self._need().close(discard=bool(discard))
        self.project = None
        return {}

    def op_project_rename(self, name) -> dict:
        return {"project": self._need().rename(name)}

    def op_project_import(self, path) -> dict:
        project = self._need()
        result = project.import_media(path)
        return {"import": result, **project.media_page()}

    def op_project_media(self, after=0) -> dict:
        return self._need().media_page(after)

    def op_system_pick_path(self, kind="file", accept="any", title="") -> dict:
        if kind not in ("file", "folder") or accept not in PICK_FILTERS or not isinstance(title, str) or len(title) > 120:
            raise ProjectError("invalid_argument", "Unsupported file dialog request.")
        unavailable = ProjectError("picker_unavailable", "The file dialog could not open. Type or paste the full path instead.")
        try:
            # Separate process: Tk must own its main thread, and the bridge serves requests from worker threads.
            out = subprocess.run(
                [sys.executable, "-I", "-c", PICK_SCRIPT, kind, title or "Choose", json.dumps(PICK_FILTERS[accept])],
                capture_output=True, text=True, timeout=1800,
            )
            picked = json.loads(out.stdout or '""') if out.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired, ValueError):
            raise unavailable from None
        if not isinstance(picked, str):
            raise unavailable
        return {"path": str(Path(picked)) if picked else None}

    def op_system_reveal(self, rel_path) -> dict:
        root = self._need().root.resolve()
        target = (root / rel_path).resolve() if isinstance(rel_path, str) and rel_path.strip() else None
        if target is None or not target.is_relative_to(root) or not target.exists():
            raise ProjectError("not_found", "That file is not in this project.")
        if sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{target}"])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target.parent)])
        return {"path": str(target)}

    def op_project_thumbnail(self, sha256) -> dict:
        return {"data_url": self._need().thumbnail(sha256)}

    def op_project_verify(self) -> dict:
        return self._need().verify()

    def op_reference_status(self) -> dict:
        import reference
        return reference.summary(self._need())

    def op_reference_ingest(self, source, subject, scope, confirmed) -> dict:
        import reference
        return reference.ingest(self._need(), source, subject, scope, confirmed)

    def op_reference_clear(self, confirmed, remove_imports=False) -> dict:
        import reference
        return reference.clear(self._need(), confirmed, remove_imports)

    def op_reference_analyze(self, item_id) -> dict:
        import reference
        return reference.analyze(self._need(), item_id)

    def op_reference_detail(self, item_id, frame=0) -> dict:
        import reference
        return reference.detail(self._need(), item_id, frame)

    def op_reference_review(self, item_id, frame=0, face=None, same_subject=False) -> dict:
        import reference
        return reference.review(self._need(), item_id, frame, face, same_subject)

    def op_recent_remove(self, path) -> dict:
        prefs, _ = load_prefs(self.home)
        prefs["recent"] = [r for r in prefs["recent"] if r["path"] != path]
        save_prefs(self.home, prefs)
        return {}

    # ---- studio operations (Stages 29-39)
    def op_studio_hardware_probe(self) -> dict:
        import studio_ops
        return studio_ops.hardware_probe(self.home)

    def op_studio_models_status(self) -> dict:
        import studio_ops
        return studio_ops.models_status()

    def op_studio_model_install(self, artifact_id, signature_path, allowed_signers_path, local_artifact_path="") -> dict:
        import studio_ops
        return studio_ops.model_install(
            self.home, self.project, artifact_id=artifact_id,
            signature_path=signature_path, allowed_signers_path=allowed_signers_path,
            local_artifact_path=local_artifact_path,
        )

    def op_studio_viewport_render(self, yaw_deg=0.0, pitch_deg=0.0, zoom=1.0, jaw_open=0.0, blink=0.0, pass_id="rgb", width=192, height=144) -> dict:
        import studio_ops
        self._need()
        return studio_ops.viewport_render(
            yaw_deg=yaw_deg, pitch_deg=pitch_deg, zoom=zoom, jaw_open=jaw_open, blink=blink,
            pass_id=pass_id, width=width, height=height, proj=self.project,
        )

    def op_studio_masks_get(self) -> dict:
        import studio_ops
        return studio_ops.masks_get(self._need())

    def op_studio_masks_save(self, mode="face-only", protect_non_target=True, protect_hands=True, protect_glass=True, feather_px=6) -> dict:
        import studio_ops
        return studio_ops.masks_save(self._need(), mode=mode, protect_non_target=protect_non_target, protect_hands=protect_hands, protect_glass=protect_glass, feather_px=feather_px)

    def op_studio_provider_status(self) -> dict:
        import studio_ops
        return studio_ops.provider_status()

    def op_studio_key_save(self, provider, secret) -> dict:
        import studio_ops
        return studio_ops.key_save(self.home, self.project, provider=provider, secret=secret)

    def op_studio_key_delete(self, provider) -> dict:
        import studio_ops
        return studio_ops.key_delete(self.home, self.project, provider=provider)

    def op_studio_expand_status(self) -> dict:
        import studio_ops
        return studio_ops.expand_status(self._need())

    def op_studio_expand_missing(self, provider="openai", budget_usd=2.5, preset=39, consent_confirmed=False, offline_mode=True, max_bins=2) -> dict:
        import studio_ops
        return studio_ops.expand_missing(
            self.home, self._need(), provider=provider, budget_usd=budget_usd,
            preset=preset, consent_confirmed=consent_confirmed, offline_mode=offline_mode, max_bins=max_bins,
        )

    def op_studio_expand_decide(self, cache_key, decision, reason="") -> dict:
        import studio_ops
        return studio_ops.expand_decide(self._need(), cache_key=cache_key, decision=decision, reason=reason)

    def op_studio_reconstruct_id(self, name="reconstructed_rig", mode="calibrated") -> dict:
        import studio_ops
        return studio_ops.reconstruct_identity(self.home, self._need(), name=name, mode=mode)

    def op_studio_faceset_list(self) -> dict:
        import studio_ops
        return studio_ops.faceset_list(self._need())

    def op_studio_faceset_export(self, name) -> dict:
        import studio_ops
        return studio_ops.faceset_export_demo(self._need(), name)

    def op_studio_faceset_import(self, source_path, activate=True) -> dict:
        import studio_ops
        return studio_ops.faceset_import(self.home, self._need(), source_path=source_path, activate=activate)

    def op_studio_faceset_activate(self, name) -> dict:
        import studio_ops
        return studio_ops.faceset_activate(self._need(), name=name)

    def op_studio_faceset_delete(self, name, confirmed=False) -> dict:
        import studio_ops
        return studio_ops.faceset_delete(self._need(), name, confirmed)

    def op_studio_process_video(self, media_sha256, max_frames=24, consent_confirmed=False) -> dict:
        import studio_ops
        return studio_ops.process_video(self.home, self._need(), media_sha256=media_sha256, max_frames=max_frames, consent_confirmed=consent_confirmed)

    def op_studio_render_full(self, media_sha256, rel_path, codec="h264-mp4", height=720, consent_confirmed=False) -> dict:
        import studio_ops
        return studio_ops.render_full(self.home, self._need(), media_sha256=media_sha256, rel_path=rel_path, codec=codec, height=height, consent_confirmed=consent_confirmed)

    def op_studio_timeline_state(self) -> dict:
        import studio_ops
        return studio_ops.timeline_state(self._need())

    def op_studio_timeline_frame(self, frame_index) -> dict:
        import studio_ops
        return studio_ops.timeline_frame(self._need(), frame_index=frame_index)

    def op_studio_jobs_list(self) -> dict:
        import studio_ops
        return studio_ops.jobs_list(self._need())

    def op_studio_job_cancel(self, job_id) -> dict:
        import studio_ops
        return studio_ops.job_cancel(self.home, self._need(), job_id=job_id)

    def op_studio_export_run(self, rel_path, codec="h264-mp4", width=256, height=256, preview_mode=True, source="orbit") -> dict:
        import studio_ops
        return studio_ops.export_run(self.home, self._need(), rel_path=rel_path, codec=codec, width=width, height=height, preview_mode=preview_mode, source=source)

    def op_studio_logs_get(self, limit=50) -> dict:
        import studio_ops
        return studio_ops.logs_get(self.home, self.project, limit=limit)

    def op_studio_diagnostics(self) -> dict:
        import studio_ops
        return studio_ops.diagnostics_bundle(self.home, self.project)

    def shutdown(self) -> None:
        project, self.project = self.project, None
        if project is None:
            return
        if project.revision() == project.saved_revision:
            finish(project.root, project.guard, project.con)
        else:  # unsaved work stays in work.db for the recovery prompt
            project.con.close()
            project.guard.close()
