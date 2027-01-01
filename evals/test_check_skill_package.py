"""Offline checks for the two public skill directories."""
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

if __package__:
    from .check_skill_package import CHUNK_SIZE, check
else:
    from check_skill_package import CHUNK_SIZE, check

ROOT = Path(__file__).resolve().parents[1]


class PackageTests(unittest.TestCase):
    def make_fixture(self):
        """Build only the required entry points, isolated for each negative test."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        public = root / "skills"
        plugin = root / "plugins/personal-learning-coach/skills"
        for tree in (public, plugin):
            for skill in ("mathematics", "programming-language", "computer-science"):
                folder = tree / f"{skill}-learning-coach"
                (folder / "agents").mkdir(parents=True)
                (folder / "agents/openai.yaml").write_bytes(b"{}")
                (folder / "SKILL.md").write_bytes(b"original")
        return root, public, plugin

    def run_check(self, root, expected):
        output = io.StringIO()
        with redirect_stderr(output), redirect_stdout(output):
            code = check(root)
        self.assertEqual(code, expected, output.getvalue())
        return output.getvalue()

    def test_compare_repeated_inputs_across_chunk_boundaries(self):
        root, public, plugin = self.make_fixture()
        relative = "mathematics-learning-coach/asset.bin"
        prefix = b"x" * CHUNK_SIZE
        for left, right in [
            (b"", b""),
            (prefix * 2, prefix * 2),
            (prefix, prefix + b"x"),
            (prefix + b"a", prefix + b"b"),
            (prefix, prefix[:-1] + b"y"),
            (prefix + b"a", prefix + b"a"),
        ]:
            with self.subTest(lengths=(len(left), len(right)), equal=left == right):
                (public / relative).write_bytes(left)
                (plugin / relative).write_bytes(right)
                result = self.run_check(root, int(left != right))
                if left != right:
                    self.assertIn(f"Content differs: {relative}", result)

    def test_repository(self):
        result = self.run_check(ROOT, 0)
        self.assertRegex(result, r"file pairs, [1-9]\d* local references\.")

    def test_lists_both_directions_and_changed_bytes(self):
        root, public, plugin = self.make_fixture()
        (plugin / "extra.md").write_bytes(b"extra")
        (plugin / "mathematics-learning-coach/agents/openai.yaml").unlink()
        (public / "computer-science-learning-coach/SKILL.md").write_bytes(b"modified")
        result = self.run_check(root, 1)
        self.assertIn("Only in plugin: extra.md", result)
        self.assertIn("Missing from plugin: mathematics-learning-coach/agents/openai.yaml", result)
        self.assertIn("Content differs: computer-science-learning-coach/SKILL.md", result)

    def test_both_copies_missing_an_entry(self):
        root, public, plugin = self.make_fixture()
        for base in (public, plugin):
            for entry in ("SKILL.md", "agents/openai.yaml"):
                (base / "programming-language-learning-coach" / entry).unlink()
        result = self.run_check(root, 1)
        self.assertIn("Missing required file: programming-language-learning-coach/SKILL.md", result)
        self.assertIn("Missing required file: programming-language-learning-coach/agents/openai.yaml", result)

    def test_matching_copies_with_broken_reference(self):
        root, public, plugin = self.make_fixture()
        for base in (public, plugin):
            path = base / "computer-science-learning-coach/SKILL.md"
            path.write_bytes(b"[broken](references/broken.md)\n[missing](./references/missing.md#section)\n")
        result = self.run_check(root, 1)
        self.assertIn("Broken reference in computer-science-learning-coach/SKILL.md: references/broken.md", result)
        self.assertIn("Broken reference in computer-science-learning-coach/SKILL.md: references/missing.md", result)
        self.assertEqual(result.count("Broken reference"), 2)


if __name__ == "__main__":
    unittest.main()
