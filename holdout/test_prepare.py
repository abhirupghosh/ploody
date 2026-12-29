import io
import unittest
import zipfile

from prepare import digest, unpack


class PrepareTest(unittest.TestCase):
    def setUp(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as wheel:
            wheel.writestr("meta/ignored", b"metadata")
            wheel.writestr("click/py.typed", b"")
            wheel.writestr("click/a.py", b"# test\r\n")
        self.data = buffer.getvalue()
        self.manifest = (
            digest(b"# test\r\n") + "  click/a.py\n" + digest(b"") + "  click/py.typed\n"
        ).encode()

    def test_preserves_package_bytes_only(self):
        files, manifest = unpack(self.data, digest(self.data), digest(self.manifest))
        self.assertEqual(files, {"click/a.py": b"# test\r\n", "click/py.typed": b""})
        self.assertEqual(manifest, self.manifest)

    def test_rejects_changed_wheel_or_manifest(self):
        with self.assertRaisesRegex(ValueError, "wheel checksum"):
            unpack(self.data + b"x", digest(self.data), digest(self.manifest))
        with self.assertRaisesRegex(ValueError, "package manifest"):
            unpack(self.data, digest(self.data), digest(self.manifest + b"x"))
