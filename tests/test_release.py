from __future__ import annotations

import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path

from build_release import PUBLIC_FILES, create_release_archive, prune_old_artifacts, write_checksums
from clue_recorder import APP_EXECUTABLE


class ReleaseTests(unittest.TestCase):
    def test_cleanup_preserves_current_program_and_user_files(self):
        with tempfile.TemporaryDirectory(prefix="clue-cleanup-") as temporary:
            root = Path(temporary)
            names = [
                "ClueRecorder.exe",
                "EdremysClueRecorder.exe",
                APP_EXECUTABLE,
                "data/clues.sqlite3",
                "Ar.txt",
                "release/my-backup.zip",
                "release/edremys-Clue-Recorder-1.0.0-Windows-x64.zip",
                "release/edremys-Arknights-Clue-Recorder-1.0.0-Windows-x64.zip",
                "release/edremys-Arknights-Clue-Recorder-1.0.1-Windows-x64.zip",
            ]
            for name in names:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
            current = root / names[-1]
            removed = prune_old_artifacts(root, current)
            self.assertEqual(len(removed), 4)
            for name in [APP_EXECUTABLE, "data/clues.sqlite3", "Ar.txt", "release/my-backup.zip", names[-1]]:
                self.assertTrue((root / name).exists())

    def test_distribution_excludes_personal_files_even_when_they_exist(self):
        with tempfile.TemporaryDirectory(prefix="clue-release-") as temporary:
            root = Path(temporary)
            for filename in PUBLIC_FILES:
                path = root / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("Public documentation or synthetic example", encoding="utf-8")
            private_marker = b"PRIVATE-LEDGER-AND-CREDENTIALS-MUST-NOT-SHIP"
            for filename in ["Ar.txt", "data/clues.sqlite3", "data/backups/save.db", "logs/app.log", ".env"]:
                path = root / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(private_marker)
            executable = root / APP_EXECUTABLE
            executable.write_bytes(b"Executable stub")
            output = root / "release"
            archive = create_release_archive(executable, output, project_root=root)
            with zipfile.ZipFile(archive) as package:
                names = package.namelist()
                self.assertIn(APP_EXECUTABLE, names)
                self.assertIn("examples/Ar.example.txt", names)
                self.assertTrue(any(n.startswith("third-party-licenses/") for n in names))
                self.assertFalse(any(n.startswith(("data/", "logs/")) or n in {"Ar.txt", ".env"} for n in names))
                for name in names:
                    self.assertNotIn(private_marker, package.read(name))
            checksum = write_checksums(executable, archive, output)
            for line in checksum.read_text(encoding="utf-8").splitlines():
                digest, filename = line.split("  ", 1)
                path = executable if filename == APP_EXECUTABLE else output / filename
                self.assertEqual(digest, hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
