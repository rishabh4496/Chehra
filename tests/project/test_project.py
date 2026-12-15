import hashlib
import json
import os
import shutil
import sqlite3
import stat
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "workers/python"))
import project as P  # noqa: E402


def png(width, height, color=2, pixel=(10, 20, 30), filter_type=0):
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color]
    row = bytes([filter_type]) + bytes(pixel[:channels] if channels <= 3 else pixel) * width
    if filter_type:  # only filter 0 pixels are meaningful; other filters are exercised with zero deltas
        row = bytes([filter_type]) + bytes(width * channels)
    raw = row * height

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (P.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def tree_hash(path):
    digest = hashlib.sha256()
    for entry in sorted(Path(path).rglob("*")):
        digest.update(str(entry.relative_to(path)).encode())
        if entry.is_file() and entry.suffix not in (".lock",):
            digest.update(entry.read_bytes())
    return digest.hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="chehra-test-"))
        self.addCleanup(self.cleanup)
        self.parent = self.tmp / "projects"
        self.parent.mkdir()
        self.media = self.tmp / "media"
        self.media.mkdir()
        self.opened = []

    def cleanup(self):
        for project in self.opened:
            try:
                project.con.close()
                project.guard.close()
            except Exception:
                pass
        for path in self.tmp.rglob("*"):
            try:
                path.chmod(stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def new(self, name="alpha"):
        project = P.Project.create(str(self.parent), name)
        self.opened.append(project)
        return project

    def image(self, name="face.png", **kw):
        path = self.media / name
        path.write_bytes(png(**({"width": 8, "height": 6} | kw)))
        return str(path)

    def code(self, call, *args, **kwargs):
        with self.assertRaises(P.ProjectError) as ctx:
            call(*args, **kwargs)
        return ctx.exception.code


class LifecycleTests(Base):
    def test_fresh_launch_is_empty_and_never_auto_opens(self):
        home = self.tmp / "home"
        service = P.Service(home)
        info = service.call("startup", {})
        self.assertEqual((info["recent"], info["recovery"], info["auto_open"]), ([], [], None))
        self.assertIsNone(service.project)
        self.assertFalse(list(self.parent.iterdir()))
        # a recent project exists but the user has not opted in: still nothing opens
        service.call("project.create", {"parent": str(self.parent), "name": "one"})
        service.call("project.close", {})
        again = P.Service(home).call("startup", {})
        self.assertEqual(len(again["recent"]), 1)
        self.assertIsNone(again["auto_open"])

    def test_reopen_last_is_explicit_opt_in(self):
        home = self.tmp / "home"
        service = P.Service(home)
        service.call("project.create", {"parent": str(self.parent), "name": "one"})
        service.call("project.close", {})
        service.call("prefs.set", {"reopen_last": True})
        info = P.Service(home).call("startup", {})
        self.assertTrue(info["auto_open"].endswith("one.chehra"))
        shutil.rmtree(self.parent / "one.chehra")
        self.assertIsNone(P.Service(home).call("startup", {})["auto_open"])

    def test_save_as_requires_all_referenced_media(self):
        project = self.new()
        result = project.import_media(self.image())
        path = P.asset_path(project.root, result["sha256"])
        path.chmod(stat.S_IWRITE | stat.S_IREAD)
        path.unlink()
        original = project.status()
        with self.assertRaises(P.ProjectError):
            project.save_as(self.parent, "copy")
        self.assertEqual(project.status(), original)
        self.assertFalse((self.parent / "copy.chehra").exists())

    def test_media_pages_are_complete_and_non_overlapping(self):
        project = self.new()
        for index in range(P.MEDIA_PAGE_SIZE + 2):
            project.import_media(self.image(f"media-{index}.png", pixel=(index, 10, 20)))
        first = project.media_page()
        last = project.media_page(first["next_cursor"])
        ids = [item["id"] for item in first["media"] + last["media"]]
        self.assertEqual(len(first["media"]), P.MEDIA_PAGE_SIZE)
        self.assertEqual(ids, list(range(1, P.MEDIA_PAGE_SIZE + 3)))
        self.assertIsNone(last["next_cursor"])

    def test_save_close_reopen_round_trip(self):
        project = self.new()
        project.import_media(self.image())
        project.rename("renamed")
        self.assertTrue(project.status()["dirty"])
        self.assertEqual(self.code(project.close), "unsaved_changes")
        project.save()
        self.assertFalse(project.status()["dirty"])
        project.close()
        self.assertFalse((project.root / "work.db").exists())
        self.assertFalse((project.root / "project.lock").exists())
        again = P.Project.open(project.root, None)
        self.opened.append(again)
        self.assertEqual(again.status()["name"], "renamed")
        self.assertEqual(len(again.list_media()), 1)
        self.assertEqual(again.verify(), {"checked": 1, "damaged": []})

    def test_close_discard_drops_unsaved_work_and_orphans(self):
        project = self.new()
        project.import_media(self.image())
        project.save()
        project.import_media(self.image("two.png", pixel=(99, 1, 1)))
        project.close(discard=True)
        again = P.Project.open(project.root, None)
        self.opened.append(again)
        self.assertEqual(len(again.list_media()), 1)
        self.assertEqual(len([f for f in (project.root / "assets").rglob("*") if f.is_file()]), 1)

    def test_save_as_leaves_original_and_creates_new_identity(self):
        project = self.new("orig")
        project.import_media(self.image())
        project.save()
        original_id = project.status()["project_id"]
        before = (self.parent / "orig.chehra" / "project.db").read_bytes()
        project.import_media(self.image("two.png", pixel=(1, 2, 3)))
        status = project.save_as(str(self.parent), "copy")
        self.assertEqual(status["name"], "copy")
        self.assertNotEqual(status["project_id"], original_id)
        self.assertEqual(status["media_count"], 2)
        self.assertTrue(project.root.name == "copy.chehra")
        project.save()
        project.close()
        original = P.Project.open(self.parent / "orig.chehra", None)
        self.opened.append(original)
        self.assertEqual(original.status()["media_count"], 1)
        self.assertEqual(original.status()["project_id"], original_id)
        self.assertEqual(before, (self.parent / "orig.chehra" / "project.db").read_bytes())  # untouched by save-as

    def test_duplicate_media_is_deduplicated(self):
        project = self.new()
        first = project.import_media(self.image())
        second = project.import_media(self.image("copy-of-face.png"))
        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(project.status()["media_count"], 1)

    def test_name_already_exists(self):
        self.new("same")
        self.assertEqual(self.code(P.Project.create, str(self.parent), "same"), "exists")


class CrashRecoveryTests(Base):
    CRASH = """
import os, sys
sys.path.insert(0, {worker!r})
import project as P
p = P.Project.open({root!r}, None)
{body}
os._exit(3)
"""

    def crash(self, root, body):
        script = self.CRASH.format(worker=str(ROOT / "workers/python"), root=str(root), body=body)
        result = subprocess.run([sys.executable, "-B", "-c", script], capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 3, result.stderr)

    def test_crash_leaves_recoverable_work_and_prompts_before_touching_it(self):
        project = self.new()
        project.import_media(self.image())
        project.save()
        project.close()
        self.crash(project.root, f"p.import_media({self.image('two.png', pixel=(5, 5, 5))!r})")
        info = P.Project.inspect(project.root)
        self.assertTrue(info["recovery_pending"])
        self.assertEqual(self.code(P.Project.open, project.root, None), "recovery_required")
        self.assertTrue((project.root / "work.db").exists())  # the prompt did not destroy anything
        recovered = P.Project.open(project.root, "recover")
        self.opened.append(recovered)
        self.assertEqual(recovered.status()["media_count"], 2)
        self.assertTrue(recovered.status()["dirty"])
        self.assertEqual(recovered.verify()["damaged"], [])
        recovered.save()
        recovered.close()
        final = P.Project.open(project.root, None)
        self.opened.append(final)
        self.assertEqual(final.status()["media_count"], 2)

    def test_discard_recovery_returns_to_last_save_and_removes_orphans(self):
        project = self.new()
        project.import_media(self.image())
        project.save()
        project.close()
        self.crash(project.root, f"p.import_media({self.image('two.png', pixel=(7, 7, 7))!r})")
        service = P.Service(self.tmp / "home")
        service.call("project.discard_recovery", {"path": str(project.root)})
        self.assertFalse((project.root / "work.db").exists())
        again = P.Project.open(project.root, None)
        self.opened.append(again)
        self.assertEqual(again.status()["media_count"], 1)
        self.assertEqual(len([f for f in (project.root / "assets").rglob("*") if f.is_file()]), 1)

    def test_startup_reports_pending_recovery_from_recent_list(self):
        home = self.tmp / "home"
        service = P.Service(home)
        service.call("project.create", {"parent": str(self.parent), "name": "crashy"})
        root = service.project.root
        service.shutdown()
        self.crash(root, "p.rename('edited')")
        info = P.Service(home).call("startup", {})
        self.assertEqual([r["name"] for r in info["recovery"]], ["crashy"])
        self.assertIsNone(info["auto_open"])

    def test_live_lock_blocks_second_open_and_stale_lock_does_not(self):
        project = self.new()
        self.assertEqual(self.code(P.Project.open, project.root, None), "locked")
        project.close()
        (project.root / "project.lock").write_text(json.dumps({"pid": 2**30, "token": "x"}))
        reopened = P.Project.open(project.root, None)
        self.opened.append(reopened)
        self.assertEqual(reopened.status()["name"], "alpha")

    def test_interrupted_save_keeps_previous_saved_state(self):
        project = self.new()
        project.import_media(self.image())
        project.save()
        project.rename("changed")
        (project.root / "project.db.tmp").write_bytes(b"half written")  # crash left a partial temp copy
        project.con.close()
        project.guard.close()
        saved = sqlite3.connect(str(project.root / "project.db"))
        self.assertEqual(saved.execute("SELECT value FROM meta WHERE key='name'").fetchone()[0], "alpha")
        saved.close()


class IsolationAndPathTests(Base):
    def test_projects_are_isolated(self):
        a, b = self.new("a"), self.new("b")
        b.close()
        before = tree_hash(self.parent / "b.chehra")
        a.import_media(self.image())
        a.save()
        self.assertEqual(tree_hash(self.parent / "b.chehra"), before)
        again = P.Project.open(self.parent / "b.chehra", None)
        self.opened.append(again)
        self.assertEqual(again.list_media(), [])
        self.assertNotEqual(a.status()["project_id"], again.status()["project_id"])

    def test_bad_project_names_rejected(self):
        bad = ["", "  ", "..", ".", "a/b", "a\\b", "..\\evil", "C:evil", "evil:stream", "con", "NUL.txt", "com1",
               "trailing.", "x" * 65, "a\x00b", "q?", "<x>", 5, None]
        for name in bad:
            with self.subTest(name=name):
                self.assertEqual(self.code(P.Project.create, str(self.parent), name), "invalid_name")
        self.assertFalse(list(self.parent.iterdir()))

    def test_bad_paths_rejected(self):
        for value in ["relative/path", "..\\x", str(self.parent / ".." / "x"), "\\\\server\\share\\x", "//server/share",
                      "", "a\x00b", 5, "x" * 2000]:
            with self.subTest(value=value):
                self.assertEqual(self.code(P.absolute_path, value), "unsafe_path")

    def test_import_rejects_links_devices_and_bad_media(self):
        project = self.new()
        target = Path(self.image())
        link = self.media / "link.png"
        try:
            os.symlink(target, link)
        except OSError:
            link = None
        if link is not None:
            self.assertEqual(self.code(project.import_media, str(link)), "unsafe_path")
        self.assertEqual(self.code(project.import_media, str(self.media)), "unsafe_path")
        self.assertEqual(self.code(project.import_media, str(self.media / "missing.png")), "not_found")
        (self.media / "x.exe").write_bytes(b"MZ")
        self.assertEqual(self.code(project.import_media, str(self.media / "x.exe")), "unsupported_format")
        (self.media / "fake.png").write_bytes(b"not a png at all")
        self.assertEqual(self.code(project.import_media, str(self.media / "fake.png")), "unsupported_format")
        self.assertEqual(self.code(project.import_media, "..\\..\\x.png"), "unsafe_path")
        self.assertEqual(project.status()["media_count"], 0)
        self.assertEqual([f for f in (project.root / "assets").rglob("*") if f.is_file()], [])

    def test_import_size_limit(self):
        project = self.new()
        old = P.MAX_MEDIA_BYTES
        P.MAX_MEDIA_BYTES = 50
        self.addCleanup(setattr, P, "MAX_MEDIA_BYTES", old)
        self.assertEqual(self.code(project.import_media, self.image()), "too_large")
        self.assertEqual([f for f in (project.root / "assets").rglob("*") if f.is_file()], [])

    def test_planted_symlink_thumbnail_is_not_served(self):
        project = self.new()
        result = project.import_media(self.image())
        thumb = P.thumb_path(project.root, result["sha256"])
        secret = self.tmp / "secret.txt"
        secret.write_text("top secret")
        thumb.unlink()
        try:
            os.symlink(secret, thumb)
        except OSError:
            self.skipTest("symlinks unavailable")
        self.assertEqual(self.code(project.thumbnail, result["sha256"]), "unsafe_path")

    def junction(self, link, target):
        if sys.platform != "win32":
            os.symlink(target, link, target_is_directory=True)
            return
        result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        if result.returncode and os.environ.get("CHEHRA_TEST_ALLOW_MISSING_JUNCTION") == "1":
            self.skipTest("Host denied creation of a Windows junction fixture")
        result.check_returncode()

    def test_junctioned_project_root_and_asset_folder_are_refused(self):
        project = self.new("real")
        result = project.import_media(self.image())
        project.save()
        project.close()
        alias = self.parent / "alias.chehra"
        self.junction(alias, project.root)
        self.assertEqual(self.code(P.Project.open, alias, None), "not_found")
        outside = self.tmp / "outside"
        outside.mkdir()
        shard = project.root / "assets" / "ff"
        self.junction(shard, outside)
        again = P.Project.open(project.root, None)
        self.opened.append(again)
        sha = "ff" + "0" * 62
        # an import whose hash lands in the junctioned shard must not write outside the project
        (self.media / "planted.png").write_bytes(png(2, 2))
        original = P.hashlib.sha256

        class Fixed:
            def __init__(self):
                self.inner = original()

            def update(self, data):
                self.inner.update(data)

            def hexdigest(self):
                return sha

        P.hashlib.sha256 = Fixed
        self.addCleanup(setattr, P.hashlib, "sha256", original)
        self.assertEqual(self.code(again.import_media, str(self.media / "planted.png")), "unsafe_path")
        P.hashlib.sha256 = original
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual(result["thumb_status"], "ready")

    def test_tampered_database_paths_are_never_followed(self):
        project = self.new()
        project.import_media(self.image())
        project.save()
        project.close()
        db = sqlite3.connect(str(project.root / "project.db"))
        db.execute("UPDATE media SET sha256 = ?", ("../../../evil" + "0" * 51,))
        db.commit()
        db.close()
        again = P.Project.open(project.root, None)
        self.opened.append(again)
        self.assertEqual(self.code(again.thumbnail, "../../../evil" + "0" * 51), "invalid_argument")
        self.assertEqual(again.verify()["damaged"], ["../../../evil" + "0" * 51])

    def test_not_a_project_and_corrupt_database(self):
        self.assertEqual(self.code(P.Project.open, self.parent, None), "not_found")
        bad = self.parent / "bad.chehra"
        bad.mkdir()
        (bad / "project.db").write_bytes(b"this is not sqlite" * 100)
        self.assertEqual(self.code(P.Project.open, bad, None), "invalid_project")
        self.assertFalse((bad / "project.lock").exists())
        self.assertEqual(self.code(P.Project.open, bad, "bogus"), "not_found")


class MigrationTests(Base):
    def make_v1(self, name="old"):
        root = self.parent / f"{name}.chehra"
        (root / "assets").mkdir(parents=True)
        (root / "thumbs").mkdir()
        con = sqlite3.connect(str(root / "project.db"), isolation_level=None)
        for statement in P.MIGRATIONS[1]:
            con.execute(statement)
        con.execute("PRAGMA user_version=1")
        for key, value in (("project_id", "a" * 32), ("name", name), ("created_at", "2026-01-01T00:00:00Z"),
                           ("revision", "4")):
            con.execute("INSERT INTO meta VALUES(?,?)", (key, value))
        con.execute("INSERT INTO media(sha256,name,kind,size,imported_at) VALUES(?,?,?,?,?)",
                    ("b" * 64, "old.png", "image", 1, "2026-01-01T00:00:00Z"))
        con.close()
        return root

    def test_v1_migrates_with_backup_and_keeps_data(self):
        root = self.make_v1()
        project = P.Project.open(root, None)
        self.opened.append(project)
        self.assertEqual(project.list_media()[0]["thumb_status"], "none")
        self.assertEqual(project.status()["revision"], 4)
        self.assertTrue((root / "project.db.v1.bak").exists())
        self.assertEqual(P.user_version(project.con), P.SCHEMA_VERSION)

    def test_failed_migration_rolls_back_and_keeps_backup(self):
        root = self.make_v1()
        original = P.MIGRATIONS[2]
        P.MIGRATIONS[2] = ["ALTER TABLE media ADD COLUMN ok TEXT", "THIS IS NOT SQL"]
        self.addCleanup(P.MIGRATIONS.__setitem__, 2, original)
        self.assertEqual(self.code(P.Project.open, root, None), "migration_failed")
        con = sqlite3.connect(str(root / "project.db"))
        self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertNotIn("ok", [r[1] for r in con.execute("PRAGMA table_info(media)")])
        con.close()
        self.assertTrue((root / "project.db.v1.bak").exists())
        self.assertFalse((root / "project.lock").exists())

    def test_newer_schema_is_refused_untouched(self):
        project = self.new()
        project.close()
        con = sqlite3.connect(str(project.root / "project.db"))
        con.execute(f"PRAGMA user_version={P.SCHEMA_VERSION + 1}")
        con.close()
        before = (project.root / "project.db").read_bytes()
        self.assertEqual(self.code(P.Project.open, project.root, None), "newer_schema")
        self.assertEqual((project.root / "project.db").read_bytes(), before)


class TransactionTests(Base):
    def test_failed_import_transaction_rolls_back_everything(self):
        project = self.new()
        project.con.execute("CREATE TRIGGER boom BEFORE INSERT ON media BEGIN SELECT RAISE(ABORT, 'boom'); END")
        with self.assertRaises(sqlite3.Error):
            project.import_media(self.image())
        self.assertEqual(project.status()["media_count"], 0)
        self.assertEqual(project.revision(), 0)
        project.con.execute("DROP TRIGGER boom")
        project.import_media(self.image())
        self.assertEqual(project.revision(), 1)

    def test_every_edit_is_one_revision(self):
        project = self.new()
        project.rename("x")
        project.import_media(self.image())
        self.assertEqual(project.revision(), 2)


class ThumbnailTests(Base):
    def test_png_thumbnail_is_downscaled_and_valid(self):
        project = self.new()
        for color in (0, 2, 4, 6):
            result = project.import_media(self.image(f"c{color}.png", width=300, height=150, color=color,
                                                     pixel=(10 + color, 20, 30, 255)))
            self.assertEqual(result["thumb_status"], "ready", color)
        data = project.thumbnail(result["sha256"])
        raw = __import__("base64").b64decode(data.split(",", 1)[1])
        width, height = struct.unpack(">II", raw[16:24])
        self.assertEqual((width, height), (75, 38))
        self.assertLess(len(data), 60_000)

    def test_non_zero_filters_decode(self):
        project = self.new()
        for kind in (1, 2, 3, 4):
            self.assertEqual(project.import_media(self.image(f"f{kind}.png", filter_type=kind,
                                                             width=5 + kind))["thumb_status"], "ready")

    def test_unsupported_and_malformed_are_reported_not_hidden(self):
        project = self.new()
        (self.media / "photo.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"0" * 64)
        self.assertEqual(project.import_media(str(self.media / "photo.jpg"))["thumb_status"], "unsupported")
        (self.media / "clip.mp4").write_bytes(b"\0\0\0\x18ftypmp42" + b"0" * 64)
        self.assertEqual(project.import_media(str(self.media / "clip.mp4"))["thumb_status"], "unsupported")
        good = png(8, 6)
        (self.media / "bad-crc.png").write_bytes(good[:-20] + b"\0" * 8 + good[-12:])
        self.assertEqual(project.import_media(str(self.media / "bad-crc.png"))["thumb_status"], "failed")
        (self.media / "trunc.png").write_bytes(good[:40])
        self.assertEqual(project.import_media(str(self.media / "trunc.png"))["thumb_status"], "failed")
        self.assertEqual(self.code(project.thumbnail, project.list_media()[0]["sha256"]), "no_thumbnail")

    def test_decompression_bomb_and_huge_dimensions_are_refused(self):
        project = self.new()
        bomb = png(3000, 3000, pixel=(0, 0, 0))  # 9 MP > built-in limit
        (self.media / "big.png").write_bytes(bomb)
        self.assertEqual(project.import_media(str(self.media / "big.png"))["thumb_status"], "unsupported")
        lying = bytearray(png(8, 6))
        lying[16:20] = struct.pack(">I", 1)  # IHDR width no longer matches the data (CRC now wrong too)
        (self.media / "lie.png").write_bytes(bytes(lying))
        self.assertEqual(project.import_media(str(self.media / "lie.png"))["thumb_status"], "failed")


class PreferencesTests(Base):
    def test_defaults_roundtrip_and_validation(self):
        home = self.tmp / "home"
        service = P.Service(home)
        self.assertFalse(service.call("startup", {})["preferences"]["reopen_last"])
        service.call("prefs.set", {"theme": "light", "density": "compact", "reduced_motion": True})
        prefs = P.Service(home).call("startup", {})["preferences"]
        self.assertEqual((prefs["theme"], prefs["density"], prefs["reduced_motion"]), ("light", "compact", True))
        for bad in ({"theme": "neon"}, {"reopen_last": "yes"}, {"recent": []}, {"version": 2}, {"evil": 1}, {}):
            with self.subTest(bad=bad):
                self.assertEqual(self.code(service.call, "prefs.set", bad), "invalid_argument")

    def test_corrupt_preferences_are_kept_aside_and_reported(self):
        home = self.tmp / "home"
        home.mkdir()
        (home / "preferences.json").write_text("{not json")
        info = P.Service(home).call("startup", {})
        self.assertTrue(info["warnings"])
        self.assertTrue(list(home.glob("preferences.corrupt-*.json")))
        self.assertFalse(info["preferences"]["reopen_last"])
        (home / "preferences.json").write_text(json.dumps({**P.PREF_DEFAULTS, "recent": [
            {"path": "..\\..\\x", "name": "x", "last_opened": "t"}]}))
        self.assertTrue(P.Service(home).call("startup", {})["warnings"])

    def test_recent_list_is_capped_deduplicated_and_removable(self):
        home = self.tmp / "home"
        service = P.Service(home)
        for index in range(P.MAX_RECENT + 3):
            service.call("project.create", {"parent": str(self.parent), "name": f"p{index}"})
            service.call("project.close", {})
        recent = service.call("startup", {})["recent"]
        self.assertEqual(len(recent), P.MAX_RECENT)
        self.assertTrue(recent[0]["path"].endswith(f"p{P.MAX_RECENT + 2}.chehra"))
        service.call("project.open", {"path": recent[3]["path"]})
        service.call("project.close", {})
        reopened = service.call("startup", {})["recent"]
        self.assertEqual(reopened[0]["path"], recent[3]["path"])
        self.assertEqual(len(reopened), P.MAX_RECENT)
        service.call("recent.remove", {"path": recent[3]["path"]})
        self.assertEqual(len(service.call("startup", {})["recent"]), P.MAX_RECENT - 1)

    def test_service_rejects_unknown_operations_and_arguments(self):
        service = P.Service(self.tmp / "home")
        for op in ("nope", "../x", "project.__class__", "", "project.open;rm"):
            self.assertEqual(self.code(service.call, op, {}), "unknown_op")
        self.assertEqual(self.code(service.call, "project.open", {"bogus": 1}), "invalid_argument")
        self.assertEqual(self.code(service.call, "project.save", {}), "no_project")
        service.call("project.create", {"parent": str(self.parent), "name": "x"})
        self.assertEqual(self.code(service.call, "project.create", {"parent": str(self.parent), "name": "y"}),
                         "project_open")


if __name__ == "__main__":
    unittest.main()
