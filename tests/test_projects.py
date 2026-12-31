"""Exercise the same CLI a new conversation runs, outside the live projects."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "research notes"
        for name in ("templates", "scripts"):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("research-workflow.md", ".python-version"):
            shutil.copy(ROOT / name, self.root)
        self.project = self.root / "projects/Example/demo"

    def cli(self, script, *args, status=0):
        result = subprocess.run(
            [sys.executable, "-X", "utf8", str(self.root / "scripts" / (script + ".py")), *args],
            cwd=self.root.parent, capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_create_and_check_all(self):
        self.cli("init_project", "Example/demo")
        self.cli("init_project", "Other/demo")
        readme = (self.project / "README.md").read_text(encoding="utf-8")
        self.assertIn("https://github.com/Example/demo", readme)
        for name in ("knowledge", "case-studies", "explorations"):
            self.assertTrue((self.project / name / ".gitkeep").exists())
        self.assertEqual(self.cli("check_projects").count("[OK]"), 2)

    def test_preserve_existing(self):
        self.cli("init_project", "Example/demo")
        board = self.project / "workspace/board.md"
        board.write_bytes(b"original notes")
        for name in ("Example/demo", "example/Demo"):
            self.cli("init_project", name, status=1)
        self.assertEqual(board.read_bytes(), b"original notes")
        self.assertIn("board.md", self.cli("check_projects", "Example/demo", status=1))

    def test_reject_invalid_names(self):
        for name in ("../demo", "Example/..", "Example/CON", "Example/a/b", "Example/example.git"):
            self.cli("init_project", name, status=1)
        self.assertFalse((self.root / "projects").exists())

    def test_check_is_read_only(self):
        self.cli("init_project", "Example/demo")
        env = self.project / "workspace/environment.md"
        env.unlink()
        board = self.project / "workspace/board.md"
        with board.open("a", encoding="utf-8") as out:
            out.write("\n[broken](missing.md#intro)\n~~~\n[example](ignored.md)\n~~~\n")
        before = board.read_bytes()
        report = self.cli("check_projects", status=1)
        self.assertIn("environment.md", report)
        self.assertIn("missing.md", report)
        self.assertNotIn("ignored.md", report)
        self.assertEqual(board.read_bytes(), before)
        self.assertFalse(env.exists())

    def test_bad_template_leaves_no_project(self):
        (self.root / "templates/project/workspace/PROJECT.md").unlink()
        self.cli("init_project", "Example/demo", status=1)
        self.assertFalse(self.project.exists())

    def test_missing_project(self):
        self.cli("check_projects", "Example/demo", status=1)
        self.assertFalse(self.project.exists())
