"""Offline transfer tests. No project outcomes or GitHub access."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import release_tools as rt


def fingerprint(blob):
    return f"{len(blob)}\t{hashlib.sha256(blob).hexdigest()}"


class TransferTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.meta = self.root / "02_transfer"
        self.meta.mkdir()
        self.code = self.root / "conference/B/test.csv"
        self.code.parent.mkdir(parents=True)
        self.code.write_bytes(b"sample\r\n")
        self.member = "conference/B/results/synthetic/data.bin"
        self.target = self.root / self.member
        self.archive = self.root / "Data_04_G.zip"
        self.body = b"verified"
        self.build()

    def build(self, *, bad_member=None, link=False, payload=None):
        with zipfile.ZipFile(self.archive, "w") as z:
            entry = zipfile.ZipInfo(self.member)
            if link:
                entry.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(entry, self.body if payload is None else payload)
            if bad_member:
                z.writestr(bad_member, b"unsafe")
        blob = self.archive.read_bytes()
        data = dict(repo=rt.REPO, tag=rt.TAG,
                    assets=[dict(name=self.archive.name, files=1, experiments=["G2d"],
                                 bytes=len(blob), sha256=hashlib.sha256(blob).hexdigest())])
        (self.meta/"datasets.json").write_text(json.dumps(data), encoding="utf-8-sig")
        with gzip.open(self.meta/"inventory.tsv.gz", "wt", encoding="utf-8-sig") as f:
            f.write("path\tbytes\tsha256\tasset\n")
            f.write(f"conference/B/test.csv\t{fingerprint(self.code.read_bytes())}\tgit\n")
            f.write(f"{self.member}\t{fingerprint(self.body)}\t{self.archive.name}\n")

    def invoke(self, *flags, restore=True, offline=True):
        argv = list(flags) or ["--all"]
        if offline:
            argv.extend(["--from-dir", str(self.root)])
        with patch("sys.stdout", io.StringIO()):
            rt.run(self.root, restore, rt.parse_args(restore, argv))

    def test_offline_and_resume(self):
        self.invoke("--git-only", restore=False)
        self.invoke("--experiment", "g2D")
        self.assertEqual(self.target.read_bytes(), self.body)
        self.invoke("--asset", self.archive.name, restore=False)
        with patch("subprocess.run") as gh:
            self.invoke(offline=False)
            gh.assert_not_called()

    def test_private_download_invocation(self):
        def mock_gh(cmd, check):
            self.assertTrue(check)
            self.assertEqual(cmd[:-1], ["gh","release","download",rt.TAG,"--repo",rt.REPO,
                                        "--pattern",self.archive.name,"--dir"])
            (Path(cmd[-1])/self.archive.name).write_bytes(self.archive.read_bytes())
        with patch("subprocess.run", side_effect=mock_gh) as gh:
            self.invoke(offline=False)
            gh.assert_called_once()
        self.assertEqual(self.target.read_bytes(),self.body)

    def test_reject_traversal_and_windows_names(self):
        for name in ["../a", "/conference/B/x", "conference/B/../x", "conference/B/.git/a",
                     "conference/B/a\\b", "conference/B/aux.dat", "conference/B/file:meta",
                     "conference/B//x", "conference/B/x. ", "conference/B/./x"]:
            with self.assertRaises(ValueError):
                rt.safe_name(name)
        self.build(bad_member="../other")
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertFalse(self.target.exists())

    def test_no_overwrite(self):
        self.target.parent.mkdir(parents=True)
        self.target.write_bytes(b"original")
        with self.assertRaises(ValueError):
            self.invoke()
        with self.assertRaises(FileExistsError):
            rt.install(io.BytesIO(self.body), self.target,
                       (len(self.body), hashlib.sha256(self.body).hexdigest()))
        self.assertEqual(self.target.read_bytes(), b"original")

    def test_reject_links(self):
        self.build(link=True)
        with self.assertRaises(ValueError):
            self.invoke()
        self.build()
        external = self.root / "other"
        external.mkdir()
        try:
            (self.code.parent / "results").symlink_to(external, target_is_directory=True)
        except OSError:
            self.skipTest("Creating symlinks not permitted on this system")
        with self.assertRaises(ValueError):
            self.invoke()
        self.assertFalse(list(external.iterdir()))

    def test_hash_failure(self):
        self.build(payload=b"tampered")
        with self.assertRaisesRegex(ValueError, "Content mismatch"):
            self.invoke()
        self.assertFalse(list(self.target.parent.iterdir()))
        self.archive.write_bytes(b"not a zip")
        with self.assertRaisesRegex(ValueError, "Size mismatch"):
            self.invoke()
        self.assertFalse(self.target.exists())

    def test_missing_or_unknown(self):
        with self.assertRaisesRegex(ValueError, "Missing file"):
            self.invoke(restore=False)
        with self.assertRaisesRegex(ValueError, "Unknown experiment"):
            self.invoke("--experiment", "unknown")
        self.code.write_bytes(b"sample\n")
        with self.assertRaises(ValueError):
            self.invoke()


if __name__ == "__main__":
    unittest.main()
