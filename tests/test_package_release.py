"""Exercise packaging without Git metadata or any private fixtures."""
import io
from pathlib import Path
import stat
import tarfile
import tempfile
import unittest
import zipfile

from tools import package_release as release


COMMIT = "0123456789abcdef"*2+"01234567"


def release_files():
    public = {name: b"sample\n" for name in release.REQUIRED}
    public["index.html"] = release.TOPIC
    public["README.md"] = release.TOPIC
    public["docs/demo.md"] = release.TOPIC + release.digest(public["docs/BoardProof.mp4"]).encode()
    return public


def git_tar(files, link=None):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        if link:
            info = tarfile.TarInfo("docs/link.md")
            info.type = link
            info.linkname = "README.md"
            archive.addfile(info)
    return buf.getvalue()


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.files = release_files()

    def test_repeatable_bytes_timestamps_mode_order_and_file_count(self):
        contents = release.public_tree(git_tar(self.files))
        archive = release.pack(COMMIT, contents)
        backwards = release.pack(COMMIT, dict(reversed(contents.items())))
        self.assertEqual(archive, backwards)
        count = len(contents)+1
        self.assertEqual(release.verify_zip(io.BytesIO(archive)), (COMMIT, count))
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            self.assertEqual(len(z.infolist()), count)
            self.assertEqual(z.namelist(), sorted(z.namelist()))
            self.assertIsNone(z.testzip())
            for row in z.infolist():
                self.assertFalse(row.is_dir())
                self.assertEqual(row.date_time, (1980, 1, 1, 0, 0, 0))
                self.assertEqual(row.external_attr >> 16, stat.S_IFREG | 0o644)

    def test_verify_folder_detects_changes_and_ignores_new_reports(self):
        raw = release.pack(COMMIT, self.files)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            z.extractall(self.folder)
        root, = self.folder.iterdir()
        (root / "generated.md").write_bytes(b"other")
        self.assertEqual(release.verify_folder(root), (COMMIT, len(self.files)+1))
        (root / "README.md").write_bytes(b"incomplete")
        with self.assertRaisesRegex(ValueError,"README.md"):
            release.verify_folder(root)

    def test_package_never_overwrites_unrelated_content(self):
        path = self.folder / "artifact.zip"
        release.write_new(path, b"original")
        release.write_new(path, b"original")
        with self.assertRaisesRegex(ValueError, "覆盖"):
            release.write_new(path, b"changed")
        self.assertEqual(path.read_bytes(), b"original")
        with self.assertRaisesRegex(ValueError, ".zip"):
            release.write_new(self.folder / "README.md", b"unchanged")

    def test_links_and_paths_outside_public_families_are_refused(self):
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                release.public_tree(git_tar(self.files,kind))
        for bad in (".private/data.json","../src/code.js","build/review.html","docs/raw.epcb2",
                    "examples/project/private.net","tests/secret.json","assets/board.zip", "src/.env"):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                release.public_tree(git_tar({**self.files,bad:b"data"}))
        with self.assertRaises(ValueError):
            release.parse_manifest(f"# BoardProof {COMMIT}\n{'0'*64}  ../file\n".encode())

    def test_shipping_checks_topic_movie_and_local_path(self):
        for name, content in [("README.md",b"missing"),("docs/BoardProof.mp4",b"other"),
                              ("docs/session.cast",b"/" + b"Users" + b"/example/project/file")]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                release.pack(COMMIT, {**self.files,name:content})
        self.files.pop("docs/demo.md")
        with self.assertRaisesRegex(ValueError, "缺少交付文件"):
            release.pack(COMMIT, self.files)

    def test_invalid_manifest_wrong_prefix_and_extra_files(self):
        text = release.file_list(COMMIT,self.files)
        with self.assertRaises(ValueError):
            release.verify_files(text, {**self.files,"tests/unlisted.py":b""})
        with self.assertRaisesRegex(ValueError, "重复文件"):
            release.parse_manifest(text+text.splitlines()[-1]+b"\n")
        raw = release.pack(COMMIT,self.files)
        bad = raw.replace(("BoardProof-"+COMMIT[:12]).encode(),b"BoardProof-aaaaaaaaaaaa")
        with self.assertRaisesRegex(ValueError, "提交号"):
            release.verify_zip(io.BytesIO(bad))


if __name__ == "__main__":
    unittest.main()
