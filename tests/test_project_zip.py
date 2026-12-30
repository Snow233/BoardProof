import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.loader import load


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def make_zip(folder, target, prefix=""):
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as out:
        for source in folder.rglob("*"):
            if source.is_file():
                out.write(source, Path(prefix) / source.relative_to(folder))


class ProjectZipTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_zip_matches_folder_and_does_not_extract(self):
        archive = self.root / "base.ZIP"
        make_zip(EXAMPLES / "base", archive, "bundle")
        before = set(self.root.iterdir())
        zipped = load(archive)
        self.assertEqual(zipped, load(EXAMPLES / "base"))
        self.assertEqual(before, set(self.root.iterdir()))

    def test_nested_chinese_and_selector(self):
        archive = self.root / "project.zip"
        make_zip(EXAMPLES / "base", archive, "项目/温度板")
        self.assertEqual(load(archive, pcb="ba01000000000002"),
                         load(EXAMPLES / "base", pcb="Main"))

    def test_compare_all_example_revisions(self):
        for name in ("swap", "broken", "rename"):
            archive = self.root / f"{name}.zip"
            make_zip(EXAMPLES / name, archive)
            self.assertEqual(load(archive), load(EXAMPLES / name))

    def test_missing_or_ambiguous_index(self):
        archive = self.root / "bad.zip"
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr("a.eprj3", "{}")
            out.writestr("b.eprj3", "{}")
        with self.assertRaisesRegex(ValueError, "且仅有一个"):
            load(archive)
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr("pcb/Main.epcb2", "bad")
        with self.assertRaisesRegex(ValueError, "且仅有一个"):
            load(archive)

    def test_rejects_traversal_duplicate_and_unsafe_entries(self):
        for entries in ((
            [("../x.eprj3", "{}")],
            [("a/../x.eprj3", "{}")],
            [("a\\x.eprj3", "{}")],
            [("a.eprj3", "{}"), ("A.EPRJ3", "{}")],
        )):
            archive = self.root / "unsafe.zip"
            with zipfile.ZipFile(archive, "w") as out:
                for name, data in entries:
                    out.writestr(name, data)
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                load(archive)

    def test_bad_index_and_missing_board(self):
        archive = self.root / "missing.zip"
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr("a.eprj3", json.dumps({"profile": {"pcbs": {
                "id": {"title": "Main", "uuid": "id"}}}}))
        with self.assertRaisesRegex(ValueError, "缺少"):
            load(archive)

    def test_zip_bad_signature(self):
        archive = self.root / "broken.zip"
        archive.write_bytes(b"not a zip")
        with self.assertRaisesRegex(ValueError, "ZIP"):
            load(archive)

    def test_size_limit_can_be_patched(self):
        import src.project_zip as project_zip
        archive = self.root / "large.zip"
        make_zip(EXAMPLES / "base", archive)
        old = project_zip.MAX_ARCHIVE
        project_zip.MAX_ARCHIVE = 1
        self.addCleanup(setattr, project_zip, "MAX_ARCHIVE", old)
        with self.assertRaisesRegex(ValueError, "大小"):
            load(archive)


if __name__ == "__main__":
    unittest.main()
