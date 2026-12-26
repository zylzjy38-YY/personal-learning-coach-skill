"""Offline checks for the two public skill directories."""
import io
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from check_skill_package import check

ROOT = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.public = self.root / "skills"
        self.plugin = self.root / "plugins/personal-learning-coach/skills"
        shutil.copytree(ROOT / "skills", self.public)
        shutil.copytree(ROOT / "plugins/personal-learning-coach/skills", self.plugin)

    def run_check(self, expected):
        output = io.StringIO()
        with redirect_stderr(output), redirect_stdout(output):
            code = check(self.root)
        self.assertEqual(code, expected, output.getvalue())
        return output.getvalue()

    def test_repository(self):
        self.assertIn("file pairs", self.run_check(0))

    def test_lists_both_directions_and_changed_bytes(self):
        (self.plugin / "extra.md").write_bytes(b"extra")
        (self.plugin / "mathematics-learning-coach/agents/openai.yaml").unlink()
        (self.public / "computer-science-learning-coach/SKILL.md").write_bytes(b"changed")
        result = self.run_check(1)
        self.assertIn("Only in plugin: extra.md", result)
        self.assertIn("Missing from plugin: mathematics-learning-coach/agents/openai.yaml", result)
        self.assertIn("Content differs: computer-science-learning-coach/SKILL.md", result)

    def test_both_copies_missing_an_entry(self):
        for base in (self.public, self.plugin):
            (base / "programming-language-learning-coach/SKILL.md").unlink()
        self.assertIn("Missing required file: programming-language-learning-coach/SKILL.md", self.run_check(1))

    def test_matching_copies_with_broken_reference(self):
        for base in (self.public, self.plugin):
            path = base / "computer-science-learning-coach/SKILL.md"
            path.write_bytes(b"[missing](./references/missing.md#section)")
        self.assertIn("Broken reference", self.run_check(1))


if __name__ == "__main__":
    unittest.main()
