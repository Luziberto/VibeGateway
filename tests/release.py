"""Offline checks for the GitHub release bundles."""
import contextlib
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(".github/scripts").resolve()))
import release


class ReleaseTests(unittest.TestCase):
    def test_tags_match_current_versions(self):
        for edition in release.EDITIONS:
            tag = f"{edition}-v{release.version_for(edition)}"
            subprocess.run([sys.executable, release.__file__, edition, "--tag", tag], check=True)
            for wrong in (tag + "-rc1", tag + ".1", "native-binary-v0.43.0"):
                result = subprocess.run([sys.executable, release.__file__, edition, "--tag", wrong],
                                        capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Expected " + tag, result.stderr)

    def test_notes_are_unambiguous(self):
        section = "\n## CLI 1.0.0\n\n- [Guide](cli/README.md)\n"
        for invalid in ("", section * 2, "\n## CLI 1.0.0\n"):
            with self.assertRaises(ValueError):
                release.release_notes("cli", "1.0.0", invalid, "owner/repo")
        notes = release.release_notes("cli", "1.0.0", section + "\n## Native 1.0.0\nOther", "owner/repo")
        self.assertIn("https://github.com/owner/repo/blob/main/cli/README.md", notes)
        self.assertNotIn("Other", notes)

    def test_only_expected_assets_are_staged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            packages = root / "release"
            packages.mkdir()
            (root / "CHANGELOG.md").write_text("\n## Native 1.0.0\n\n- Test\n")
            (packages / "unrelated.png").write_bytes(b"private")
            with patch.object(release, "version_for", return_value="1.0.0"), \
                 patch.object(sys, "argv", ["release.py", "native", "--stage", "bundle"]), \
                 contextlib.chdir(root):
                with self.assertRaises(ValueError):
                    release.main()
                names = release.packages("native", "1.0.0")
                for name in names:
                    (packages / name).write_bytes(name.encode())
                sys.argv[-1] = "complete"
                release.main()
                assets = root / "complete/assets"
                self.assertEqual({p.name for p in assets.iterdir()}, {*names, "SHA256SUMS"})
                self.assertEqual((assets / "SHA256SUMS").read_text(), "".join(
                    f"{hashlib.sha256(name.encode()).hexdigest()}  {name}\n" for name in names))


if __name__ == "__main__":
    unittest.main()
