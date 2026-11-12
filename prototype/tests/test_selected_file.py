"""Selected synthetic text fixture reads. No private paths."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from imperium.selected_file import COHERENCE, FixtureReadError, read_fixture


class SelectedFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_unicode_text_keeps_exact_bytes_and_hash(self):
        name = "notes-\u00e9.txt"
        body = b"\xef\xbb\xbfcaf\xc3\xa9\n"
        (self.root / name).write_bytes(body)
        snapshot = read_fixture(self.root, name)
        self.assertEqual(snapshot.content, body)
        self.assertEqual(snapshot.sha256, hashlib.sha256(body).hexdigest())
        self.assertEqual(snapshot.coherence, COHERENCE)
        self.assertEqual(snapshot.coherence, "metadata-stable-read; no writer coordination")
        identity = snapshot.file_identity
        self.assertEqual(identity.size, len(body))
        self.assertIsInstance(identity.device, int)
        self.assertIsInstance(identity.inode, int)
        self.assertIsInstance(identity.mtime_ns, int)
        self.assertIsInstance(identity.ctime_ns, int)
        self.assertEqual(identity.nlink, 1)
        boundary = "a" * 120
        (self.root / boundary).write_bytes(b"ok")
        self.assertEqual(read_fixture(self.root, boundary).content, b"ok")

    def test_basename_shapes_are_refused_before_open(self):
        (self.root / "kept.txt").write_bytes(b"kept")
        samples = (
            "",
            ".",
            "..",
            "nested/name.txt",
            "..\\outside.txt",
            "/etc/passwd",
            "a" * 121,
            "\ud800",
            b"\xff",
            b"\xc0\xaf",
        )
        for name in samples:
            with self.subTest(name=name):
                with self.assertRaises(FixtureReadError) as caught:
                    read_fixture(self.root, name)
                self.assertEqual(caught.exception.reason, "not-basename")
                self.assertNotIn(str(self.root), str(caught.exception))
        self.assertEqual((self.root / "kept.txt").read_bytes(), b"kept")

    def test_symlink_root_and_symlink_file_are_refused(self):
        body = b"target-bytes"
        (self.root / "plain.txt").write_bytes(body)
        linked_root = Path(self.tmp.name + "-link")
        os.symlink(self.root, linked_root)
        self.addCleanup(linked_root.unlink)
        with self.assertRaises(FixtureReadError) as caught:
            read_fixture(linked_root, "plain.txt")
        self.assertEqual(caught.exception.reason, "symlink")
        self.assertNotIn(body, str(caught.exception).encode())
        os.symlink(self.root / "plain.txt", self.root / "alias.txt")
        with self.assertRaises(FixtureReadError) as caught:
            read_fixture(self.root, "alias.txt")
        self.assertEqual(caught.exception.reason, "symlink")

    def test_root_spelling_is_refused_without_resolving(self):
        body = b"synthetic-bytes"
        (self.root / "plain.txt").write_bytes(body)
        dotted = self.root / "my.dir"
        dotted.mkdir()
        (dotted / "plain.txt").write_bytes(body)
        self.assertEqual(read_fixture(str(self.root), "plain.txt").content, body)
        self.assertEqual(read_fixture(str(dotted), "plain.txt").content, body)
        linked_root = Path(self.tmp.name + "-link")
        os.symlink(self.root, linked_root)
        self.addCleanup(linked_root.unlink)
        spellings = [
            str(self.root) + suffix
            for suffix in ("/", "/.", "/./", "//", "/..", "/../plain")
        ]
        spellings.extend(str(linked_root) + suffix for suffix in ("/", "/.", "/./", "//", "/.."))
        for spelling in spellings:
            with self.subTest(spelling=spelling):
                with mock.patch("imperium.selected_file.os.open", side_effect=AssertionError("opened")):
                    with self.assertRaises(FixtureReadError) as caught:
                        read_fixture(spelling, "plain.txt")
                self.assertEqual(caught.exception.reason, "noncanonical")
                self.assertEqual(str(caught.exception), "noncanonical")
                self.assertNotIn(body, str(caught.exception).encode())
        seen = []

        def record(path, flags, *args, **kwargs):
            seen.append(path)
            raise FileNotFoundError(2, "missing")

        with mock.patch("imperium.selected_file.os.open", record):
            with self.assertRaises(FixtureReadError) as caught:
                read_fixture("/", "plain.txt")
        self.assertEqual(seen, ["/"])
        self.assertEqual(caught.exception.reason, "unavailable")

    def test_oversize_invalid_text_and_fifo_do_not_return_bytes(self):
        (self.root / "big.txt").write_bytes(b"0123456789")
        with self.assertRaises(FixtureReadError) as caught:
            read_fixture(self.root, "big.txt", limit=4)
        self.assertEqual(caught.exception.reason, "oversize")
        (self.root / "bad.txt").write_bytes(b"\xff")
        with self.assertRaises(FixtureReadError) as caught:
            read_fixture(self.root, "bad.txt")
        self.assertEqual(caught.exception.reason, "invalid-utf8")
        self.assertNotIn(self.root.name, str(caught.exception))
        os.mkfifo(self.root / "queue")
        started = time.monotonic()
        with self.assertRaises(FixtureReadError) as caught:
            read_fixture(self.root, "queue")
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual(caught.exception.reason, "not-regular")

    def test_mutation_and_replacement_during_read_are_refused(self):
        path = self.root / "moving.txt"
        path.write_bytes(b"stable")
        real_read = os.read

        def change_time(fd, size):
            data = real_read(fd, size)
            os.utime(path, ns=(1_000_000_000, 1_000_000_000))
            return data

        with mock.patch("imperium.selected_file.os.read", change_time):
            with self.assertRaises(FixtureReadError) as caught:
                read_fixture(self.root, "moving.txt")
        self.assertEqual(caught.exception.reason, "changed")

        path.write_bytes(b"stable")

        def replace_entry(fd, size):
            data = real_read(fd, size)
            successor = self.root / "moving-next.txt"
            successor.write_bytes(b"other")
            os.replace(successor, path)
            return data

        with mock.patch("imperium.selected_file.os.read", replace_entry):
            with self.assertRaises(FixtureReadError) as caught:
                read_fixture(self.root, "moving.txt")
        self.assertEqual(caught.exception.reason, "changed")

    def test_hard_links_are_refused_before_and_after_the_read(self):
        body = b"shared-bytes"
        original = self.root / "one.txt"
        original.write_bytes(body)
        os.link(original, self.root / "two.txt")
        for name in ("one.txt", "two.txt"):
            with self.subTest(name=name):
                with self.assertRaises(FixtureReadError) as caught:
                    read_fixture(self.root, name)
                self.assertEqual(caught.exception.reason, "hard-link")
                self.assertEqual(str(caught.exception), "hard-link")
                self.assertNotIn(body, str(caught.exception).encode())
        original.unlink()
        (self.root / "fresh.txt").write_bytes(b"fresh")
        self.assertEqual(read_fixture(self.root, "fresh.txt").file_identity.nlink, 1)

        moving = self.root / "moving.txt"
        moving.write_bytes(b"stable")
        real_read = os.read

        def add_link(fd, size):
            data = real_read(fd, size)
            extra = self.root / "extra.txt"
            if data and not extra.exists():
                os.link(moving, extra)
            return data

        with mock.patch("imperium.selected_file.os.read", add_link):
            with self.assertRaises(FixtureReadError) as caught:
                read_fixture(self.root, "moving.txt")
        self.assertEqual(caught.exception.reason, "hard-link")

        (self.root / "extra.txt").unlink()
        moving.write_bytes(b"stable")
        other = self.root / "other.txt"
        other.write_bytes(b"other")

        def replace_with_link(fd, size):
            data = real_read(fd, size)
            alias = self.root / "alias-tmp.txt"
            if data and not alias.exists():
                os.link(other, alias)
                os.replace(alias, moving)
            return data

        with mock.patch("imperium.selected_file.os.read", replace_with_link):
            with self.assertRaises(FixtureReadError) as caught:
                read_fixture(self.root, "moving.txt")
        self.assertEqual(caught.exception.reason, "hard-link")

    def test_invalid_directory_inputs_stay_bounded_and_close(self):
        samples = (None, "badroot", "bad\x00root", "bad\ud800root", 1)
        for directory in samples:
            opened = []
            closed = []
            real_open = os.open
            real_close = os.close

            def track_open(*args, **kwargs):
                fd = real_open(*args, **kwargs)
                opened.append(fd)
                return fd

            def track_close(fd):
                closed.append(fd)
                return real_close(fd)

            with self.subTest(directory=directory):
                with mock.patch("imperium.selected_file.os.open", track_open):
                    with mock.patch("imperium.selected_file.os.close", track_close):
                        with self.assertRaises(FixtureReadError) as caught:
                            read_fixture(directory, "fixture")
                self.assertEqual(caught.exception.reason, "unavailable")
                self.assertEqual(str(caught.exception), "unavailable")
                self.assertNotIn("badroot", str(caught.exception))
                self.assertNotIn("fixture", str(caught.exception))
                self.assertTrue(set(opened) <= set(closed))
        with mock.patch("imperium.selected_file.os.open", side_effect=ValueError("badroot")):
            with self.assertRaises(FixtureReadError) as caught:
                read_fixture(self.root, "fixture")
        self.assertEqual(str(caught.exception), "unavailable")
        self.assertNotIn("badroot", str(caught.exception))
        (self.root / "again.txt").write_bytes(b"again")
        self.assertEqual(read_fixture(self.root, "again.txt").content, b"again")

    def test_descriptors_close_after_an_error(self):
        (self.root / "bad.txt").write_bytes(b"\xff")
        opened = []
        closed = []
        real_open = os.open
        real_close = os.close

        def track_open(*args, **kwargs):
            fd = real_open(*args, **kwargs)
            opened.append(fd)
            return fd

        def track_close(fd):
            closed.append(fd)
            return real_close(fd)

        with mock.patch("imperium.selected_file.os.open", track_open):
            with mock.patch("imperium.selected_file.os.close", track_close):
                with self.assertRaises(FixtureReadError):
                    read_fixture(self.root, "bad.txt")
        self.assertTrue(opened)
        self.assertTrue(set(opened) <= set(closed))
        (self.root / "again.txt").write_bytes(b"again")
        self.assertEqual(read_fixture(self.root, "again.txt").content, b"again")


if __name__ == "__main__":
    unittest.main()
