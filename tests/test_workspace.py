import tempfile
import unittest
from pathlib import Path

from nexus.execution.workspace import Workspace, WorkspaceError


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Workspace(Path(self.temp.name) / "project")

    def test_write_and_read_file(self):
        self.workspace.write_text("hello.txt", "NEXUS works")
        self.assertEqual(
            self.workspace.read_text("hello.txt"),
            "NEXUS works",
        )

    def test_creates_nested_directories(self):
        self.workspace.write_text("src/main.py", "print('hello')")
        self.assertEqual(
            self.workspace.read_text("src/main.py"),
            "print('hello')",
        )

    def test_rejects_parent_directory_traversal(self):
        with self.assertRaises(WorkspaceError):
            self.workspace.write_text("../outside.txt", "unsafe")

    def test_rejects_absolute_paths(self):
        with self.assertRaises(WorkspaceError):
            self.workspace.read_text("/etc/passwd")

    def test_rejects_non_text_content(self):
        with self.assertRaises(WorkspaceError):
            self.workspace.write_text("file.txt", b"binary")

    def test_rejects_oversized_files(self):
        with self.assertRaises(WorkspaceError):
            self.workspace.write_text(
                "large.txt",
                "x" * (Workspace.MAX_FILE_SIZE + 1),
            )

    def test_lists_created_files(self):
        self.workspace.write_text("a.txt", "A")
        self.workspace.write_text("src/b.py", "B")
        self.assertEqual(
            self.workspace.list_files(),
            ["a.txt", "src/b.py"],
        )


    def test_rejects_directory_symlink(self):
        outside = Path(self.temp.name) / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_text("protected")
        try:
            (self.workspace.root / "escape").symlink_to(
                outside, target_is_directory=True
            )
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(WorkspaceError):
            self.workspace.read_text("escape/secret.txt")

    def test_rejects_file_symlink(self):
        outside = Path(self.temp.name) / "secret.txt"
        outside.write_text("protected")
        try:
            (self.workspace.root / "link.txt").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("Symlinks unavailable")
        with self.assertRaises(WorkspaceError):
            self.workspace.write_text("link.txt", "changed")
        self.assertEqual(outside.read_text(), "protected")

    def test_replaces_existing_file(self):
        self.workspace.write_text("replace.txt", "old")
        self.workspace.write_text("replace.txt", "new")
        self.assertEqual(self.workspace.read_text("replace.txt"), "new")

    def test_rejects_invalid_utf8(self):
        target = self.workspace.root / "invalid.txt"
        target.write_bytes(b"\xff\xfe")
        with self.assertRaises(WorkspaceError):
            self.workspace.read_text("invalid.txt")

    def test_listing_ignores_hidden_files(self):
        self.workspace.write_text("visible.txt", "visible")
        self.workspace.write_text(".hidden", "secret")
        self.assertEqual(self.workspace.list_files(), ["visible.txt"])


if __name__ == "__main__":
    unittest.main()
