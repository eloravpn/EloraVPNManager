import contextlib
import copy
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.check_help import check_diff, check_tree, main, parse_reasons

HELP = "docs/help/{}/operators/how-to/a.md"
EN = "# A\n\n## Steps\n\nText.\n"
FA = '<div dir="rtl">\n\n# الف\n\n## گام‌ها\n\nمتن.\n\n</div>\n'

MANIFEST = {
    "pages": [
        {
            "path": "operators/how-to/a",
            "audience": "operators",
            "type": "how-to",
            "title": {"en": "A", "fa": "الف"},
            "covers": ["src/topup/"],
        }
    ],
    "excluded": [{"path": "src/utils/", "reason": "internal"}],
    "pending": [{"path": "src/jobs/", "page": "operators/reference/jobs"}],
}


class HelpTree(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.manifest = copy.deepcopy(MANIFEST)
        self.files = ["src/topup/flow.py", "src/utils/x.py", "src/jobs/x.py"]
        self.write(HELP.format("en"), EN)
        self.write(HELP.format("fa"), FA)

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))

    def write_both(self, line):
        self.write(HELP.format("en"), EN + "\n" + line + "\n")
        self.write(
            HELP.format("fa"), FA.replace("\n\n</div>", "\n\n" + line + "\n\n</div>")
        )

    def save_manifest(self):
        self.write(
            "docs/help/manifest.json", json.dumps(self.manifest, ensure_ascii=False)
        )


class CheckTreeTest(HelpTree):
    def problems(self):
        self.save_manifest()
        return check_tree(self.root, self.files)

    def assertNames(self, *paths):
        problems = self.problems()
        self.assertEqual(len(problems), len(paths), problems)
        for problem, path in zip(sorted(problems), sorted(paths)):
            self.assertIn(path, problem)

    def test_valid_tree(self):
        self.assertEqual(self.problems(), [])

    def test_missing_language(self):
        (self.root / HELP.format("fa")).unlink()
        self.assertNames("fa/operators/how-to/a.md")

    def test_file_not_in_manifest(self):
        self.write("docs/help/en/operators/how-to/b.md", EN)
        self.assertNames("en/operators/how-to/b.md")

    def test_heading_levels_differ(self):
        self.write(
            HELP.format("fa"), FA.replace("\n\n</div>", "\n\n## بیشتر\n\n</div>")
        )
        self.assertNames("operators/how-to/a")

    def test_heading_inside_code_is_ignored(self):
        self.write(HELP.format("en"), EN + "\n```\n# x\n```\n")
        self.assertEqual(self.problems(), [])

    def test_wrapper_needs_blank_lines(self):
        self.write(HELP.format("fa"), FA.replace('rtl">\n\n', 'rtl">\n'))
        self.assertNames("fa/operators/how-to/a.md")

    def test_crlf_files_pass(self):
        self.write(HELP.format("en"), EN.replace("\n", "\r\n"))
        self.write(HELP.format("fa"), FA.replace("\n", "\r\n"))
        self.assertEqual(self.problems(), [])

    def test_image_rejected(self):
        self.write_both("![x](x.png)")
        self.assertNames("en/operators/how-to/a.md", "fa/operators/how-to/a.md")

    def test_broken_link(self):
        self.write_both("[x](gone.md)")
        self.assertNames("en/operators/how-to/a.md", "fa/operators/how-to/a.md")

    def test_anchor_link_rejected(self):
        self.write_both("[x](a.md#part)")
        self.assertNames("en/operators/how-to/a.md", "fa/operators/how-to/a.md")

    def test_good_links_pass(self):
        self.write_both("[x](a.md) and [y](https://example.com/#part)")
        self.assertEqual(self.problems(), [])

    def test_customer_page_cannot_link_to_operator_page(self):
        self.manifest["pages"].append(
            {
                "path": "customers/c",
                "audience": "customers",
                "type": "guide",
                "title": {"en": "C", "fa": "ج"},
                "covers": [],
            }
        )
        link = "[x](../operators/how-to/a.md)"
        self.write("docs/help/en/customers/c.md", "# C\n\n" + link + "\n")
        self.write(
            "docs/help/fa/customers/c.md",
            '<div dir="rtl">\n\n# ج\n\n' + link + "\n\n</div>\n",
        )
        self.assertNames("en/customers/c.md", "fa/customers/c.md")

    def test_uncovered_file(self):
        self.files.append("src/new_feature/router.py")
        self.assertNames("src/new_feature/router.py")

    def test_top_level_file_is_checked(self):
        self.files.append("src/extra.py")
        self.assertNames("src/extra.py")

    def test_test_files_ignored(self):
        self.files.append("panel/src/pages/x/x.test.js")
        self.assertEqual(self.problems(), [])

    def test_excluded_needs_reason(self):
        self.manifest["excluded"][0]["reason"] = " "
        self.assertNames("src/utils/")

    def test_page_details_are_checked(self):
        for wrong in (
            {"audience": "customers"},
            {"type": "howto"},
            {"title": {"en": "A", "fa": " "}},
            {"title": None},
        ):
            with self.subTest(wrong):
                before = dict(self.manifest["pages"][0])
                self.manifest["pages"][0].update(wrong)
                self.assertNames("operators/how-to/a")
                self.manifest["pages"][0] = before


class CheckDiffTest(unittest.TestCase):
    manifest = MANIFEST

    def test_code_without_help_fails(self):
        problems = check_diff(
            ["src/topup/flow.py"], self.manifest, self.manifest, False
        )
        self.assertEqual(len(problems), 1)
        self.assertIn("operators/how-to/a", problems[0])

    def test_code_with_one_covering_page_passes(self):
        changed = ["src/topup/flow.py", HELP.format("en"), HELP.format("fa")]
        self.assertEqual(check_diff(changed, self.manifest, self.manifest, False), [])

    def test_one_language_fails_unless_waived(self):
        changed = [HELP.format("fa")]
        self.assertEqual(
            len(check_diff(changed, self.manifest, self.manifest, False)), 1
        )
        self.assertEqual(check_diff(changed, self.manifest, self.manifest, True), [])

    def test_pending_code_needs_no_page(self):
        self.assertEqual(
            check_diff(["src/jobs/x.py"], self.manifest, self.manifest, False), []
        )

    def test_pending_cannot_grow_even_when_waived(self):
        head = copy.deepcopy(self.manifest)
        head["pending"].append({"path": "src/new/", "page": "x"})
        self.assertEqual(len(check_diff([], head, self.manifest, True)), 1)
        self.assertEqual(check_diff([], head, None, False), [])  # first pull request

    def test_pending_folder_may_be_narrowed_to_some_of_its_files(self):
        head = copy.deepcopy(self.manifest)
        head["pending"] = [{"path": "src/jobs/x.py", "page": "x"}]
        self.assertEqual(check_diff([], head, self.manifest, False), [])

    def test_removing_the_coverage_does_not_remove_the_duty(self):
        head = copy.deepcopy(self.manifest)
        head["pages"][0]["covers"] = []
        changed = ["src/topup/flow.py"]
        self.assertEqual(len(check_diff(changed, head, self.manifest, False)), 1)

    def test_feature_and_its_page_can_be_removed_together(self):
        head = copy.deepcopy(self.manifest)
        head["pages"] = []
        changed = ["src/topup/flow.py", HELP.format("en"), HELP.format("fa")]
        self.assertEqual(check_diff(changed, head, self.manifest, False), [])

    def test_reasons(self):
        self.assertEqual(parse_reasons("Help-Not-Needed: <reason>\n"), ([], True))
        self.assertEqual(
            parse_reasons("Help-Not-Needed: rename only\n"), (["rename only"], False)
        )
        self.assertEqual(parse_reasons("Help-Not-Needed: \n"), ([], True))


class MainTest(HelpTree):
    def setUp(self):
        super().setUp()
        self.save_manifest()
        for path in self.files:
            self.write(path, "x = 1\n")
        self.git("init", "-q")
        self.commit("start")
        self.git("branch", "base")
        self.addCleanup(os.chdir, os.getcwd())  # runs before the folder is removed
        os.chdir(self.root)

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
        )

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def run_main(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["--base", "base"])
        return code, out.getvalue()

    def move_source(self):
        (self.root / "src/topup/flow.py").rename(self.root / "src/utils/flow.py")

    def test_unchanged_branch_passes(self):
        self.assertEqual(self.run_main()[0], 0)

    def test_deleted_source_needs_help(self):
        (self.root / "src/topup/flow.py").unlink()
        self.commit("drop")
        self.assertEqual(self.run_main()[0], 1)

    def test_renamed_source_needs_help(self):
        self.move_source()
        self.commit("move")
        self.assertEqual(self.run_main()[0], 1)

    def test_trailer_waives(self):
        self.move_source()
        self.commit("move\n\nHelp-Not-Needed: internal move")
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertIn("internal move", out)

    def test_empty_trailer_fails(self):
        self.move_source()
        self.commit("move\n\nHelp-Not-Needed:\nCo-Authored-By: A <a@example.com>")
        self.assertEqual(self.run_main()[0], 1)


if __name__ == "__main__":
    unittest.main()
