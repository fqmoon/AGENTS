"""Regression checks for numbered fragment merging and the generated header."""

from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("gen-agents-md.py")
_module = runpy.run_path(str(SCRIPT))
discover = _module["discover"]
render = _module["render"]
build_header = _module["build_header"]


class FragmentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_fragments_merge_by_number_and_ignore_other_names(self):
        self.write("100-late.md", "Late\n")
        self.write("010-early.md", "Early\n")
        self.write("020-mid.md", "Mid\n")
        self.write("notes.md", "ignored\n")
        self.write("030-x.md.off", "ignored\n")
        self.write("031_too_many_digits.md", "ignored\n")
        chosen, errors = discover(self.root)
        self.assertEqual(errors, [])
        self.assertEqual(
            [path.name for path in chosen.values()],
            ["010-early.md", "020-mid.md", "100-late.md"],
        )

    def test_variants_directory_is_never_scanned(self):
        self.write("030-cline.md", "Cline\n")
        self.write("variants/030-gpt.md", "GPT\n")
        chosen, errors = discover(self.root)
        self.assertEqual(errors, [])
        self.assertEqual([path.name for path in chosen.values()], ["030-cline.md"])

    def test_duplicate_number_points_at_the_variants_directory(self):
        self.write("030-cline.md", "Cline\n")
        self.write("030-gpt.md", "GPT\n")
        chosen, errors = discover(self.root)
        self.assertNotIn("030", chosen)
        self.assertEqual(len(errors), 1)
        self.assertIn("number 030", errors[0])
        self.assertIn("030-cline.md", errors[0])
        self.assertIn("030-gpt.md", errors[0])
        self.assertIn("variants/", errors[0])


class HeaderTests(unittest.TestCase):
    def test_header_lists_command_and_sources(self):
        script = str(Path("gen-agents-md.py").resolve())
        header = build_header(
            [Path("/src/010-a.md"), Path("/src/020-b.md")],
            Path("/out"),
            ["python3", "-B", "gen-agents-md.py", "/out"],
        )
        self.assertEqual(header.splitlines(), [
            "> 本文件由 gen-agents-md.py 生成，请勿手改。",
            f"> 重新生成：`python3 -B {script} /out`",
            "> 纳入片段：`010-a.md, 020-b.md`",
        ])

    def test_header_quotes_paths_that_need_it(self):
        header = build_header([], Path("/out"), ["python3", "/opt/my dir/g.py", "/out dir"])
        self.assertIn("'/opt/my dir/g.py' '/out dir'", header)

    def test_render_puts_the_header_first(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = root / "010-a.md"
            second = root / "020-b.md"
            first.write_text("A\n", encoding="utf-8")
            second.write_text("  B  \n\n", encoding="utf-8")
            header = build_header([first, second], root, ["python3", "gen-agents-md.py", str(root)])
            text = render([first, second], header)
        self.assertTrue(text.startswith("> 本文件由 gen-agents-md.py 生成"))
        self.assertTrue(text.endswith("`\n\nA\n\nB\n"))


class CliTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.script = self.root / SCRIPT.name
        shutil.copyfile(SCRIPT, self.script)

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_cli(self, output):
        return subprocess.run(
            [sys.executable, str(self.script), str(output)],
            capture_output=True, text=True,
        )

    def test_output_carries_the_command_and_the_fragments(self):
        self.write("010-a.md", "A\n\n")
        self.write("020-b.md", "B\n")
        self.write("variants/020-c.md", "C\n")
        output = self.root / "output"
        result = self.run_cli(output)
        self.assertEqual(result.returncode, 0, result.stderr)

        text = (output / "AGENTS.md").read_text(encoding="utf-8")
        command = f"{sys.executable} {self.script} {output}"
        self.assertIn(f"> 重新生成：`{command}`", text)
        self.assertIn("> 纳入片段：`010-a.md, 020-b.md`", text)
        self.assertNotIn("020-c.md", text)
        self.assertTrue(text.endswith("A\n\nB\n"))

        first = (output / "AGENTS.md").read_bytes()
        self.assertEqual(self.run_cli(output).returncode, 0)
        self.assertEqual((output / "AGENTS.md").read_bytes(), first)

    def test_relative_output_directory_is_recorded_as_an_absolute_path(self):
        self.write("010-a.md", "A\n")
        result = subprocess.run(
            [sys.executable, str(self.script), "nested/out"],
            cwd=self.root, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = self.root / "nested" / "out"
        text = (recorded / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(f"`{sys.executable} {self.script} {recorded}`", text)

    def test_collision_fails_without_touching_the_previous_output(self):
        self.write("010-a.md", "A\n")
        output = self.root / "output"
        self.assertEqual(self.run_cli(output).returncode, 0)
        before = (output / "AGENTS.md").read_bytes()

        self.write("010-b.md", "B\n")
        result = self.run_cli(output)
        self.assertEqual(result.returncode, 1)
        self.assertIn("number 010", result.stderr)
        self.assertIn("variants/", result.stderr)
        self.assertEqual((output / "AGENTS.md").read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
