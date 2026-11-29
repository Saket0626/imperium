"""No-network tests for the exact public asset, range and archive boundaries."""

import io
import tarfile
import unittest

from fetch_kitten_sherpa_nano import (
    ETAG,
    NAME,
    SIZE,
    archive_manifest,
    permitted_target,
    range_headers,
)


def archive_bytes(extra=None):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name in ("model.fp16.onnx", "voices.bin", "tokens.txt", "espeak-ng-data/en_dict"):
            member = tarfile.TarInfo(f"{NAME}/{name}")
            member.size = 4
            archive.addfile(member, io.BytesIO(b"data"))
        if extra is not None:
            archive.addfile(extra, io.BytesIO(b"x" * extra.size) if extra.isreg() else None)
    buffer.seek(0)
    return buffer


class KittenAcquisitionTests(unittest.TestCase):
    def test_exact_final_206_and_etag(self):
        expected = f"HTTP/1.1 302 Found\r\nLocation: <transient>\r\n\r\nHTTP/1.1 206 Partial Content\r\nContent-Range: bytes 0-99/{SIZE}\r\nContent-Length: 100\r\nETag: {ETAG}\r\n\r\n"
        self.assertTrue(range_headers(expected, 0, 99))
        for malformed in (
            expected.replace("206 Partial Content", "200 OK"),
            expected.replace("0-99", "1-100"),
            expected.replace(ETAG, '"other"'),
            expected.replace("Content-Length: 100", "Content-Length: 99"),
            expected.replace("ETag:", "Content-Encoding: gzip\r\nETag:"),
        ):
            self.assertFalse(range_headers(malformed, 0, 99))
        self.assertTrue(permitted_target("https://release-assets.githubusercontent.com/a"))
        self.assertFalse(permitted_target("https://release-assets.githubusercontent.com.evil.test/a"))
        self.assertFalse(permitted_target("https://u:p@github.com/a"))
        self.assertFalse(permitted_target("http://github.com/a"))

    def test_exact_required_layout(self):
        with tarfile.open(fileobj=archive_bytes()) as archive:
            entries, size = archive_manifest(archive)
            self.assertEqual(len(entries), 4)
            self.assertEqual(size, 16)

    def test_archive_paths_and_types_are_closed(self):
        for name in (
            "../escape",
            f"{NAME}/../escape",
            f"{NAME}/espeak-ng-data/../../escape",
            f"{NAME}/espeak-ng-data/thing.dll",
            f"{NAME}/extra.txt",
            f"{NAME}/MODEL.FP16.ONNX",
            f"{NAME}/espeak-ng-data/CON.txt",
            f"{NAME}/espeak-ng-data/C:bad",
        ):
            with self.subTest(name=name):
                member = tarfile.TarInfo(name)
                member.size = 1
                with tarfile.open(fileobj=archive_bytes(member)) as archive, self.assertRaises(ValueError):
                    archive_manifest(archive)
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.CHRTYPE, tarfile.FIFOTYPE):
            member = tarfile.TarInfo(f"{NAME}/espeak-ng-data/link")
            member.type = kind
            member.linkname = "../outside"
            with (
                self.subTest(kind=kind),
                tarfile.open(fileobj=archive_bytes(member)) as archive,
                self.assertRaises(ValueError),
            ):
                archive_manifest(archive)


if __name__ == "__main__":
    unittest.main()
