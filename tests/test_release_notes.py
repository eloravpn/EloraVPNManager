import unittest

from scripts.release_notes import build_notes


class ReleaseNotesTest(unittest.TestCase):
    def test_groups_changes_by_their_first_word(self):
        notes = build_notes(
            [
                "feat: help pages (a1)",
                "Fix the total (b2)",
                "refactor(club): split (c3)",
                "docs: install (d4)",
                "ci: check formatting (e5)",
            ],
            "v1.28.0",
        )
        expected = [
            "#### ✨ Features\n\n* feat: help pages (a1)",
            "#### 🐛 Bug Fixes\n\n* Fix the total (b2)",
            "#### 📈 Improvements\n\n* refactor(club): split (c3)",
            "#### 📚 Documentation\n\n* docs: install (d4)",
            "#### 🔄 Other Changes\n\n* ci: check formatting (e5)",
        ]
        self.assertIn("\n\n".join(expected), notes)
        self.assertTrue(notes.startswith("Release v1.28.0 of Elora VPN Manager\n"))

    def test_no_empty_groups(self):
        notes = build_notes(["fix: one (a1)"], "v1.28.0")
        self.assertIn("Bug Fixes", notes)
        for name in ("Features", "Improvements", "Documentation", "Other Changes"):
            self.assertNotIn(name, notes)

    def test_a_word_that_only_starts_like_a_group_is_another_change(self):
        notes = build_notes(["address the review (a1)"], "v1.28.0")
        self.assertNotIn("Features", notes)
        self.assertIn("Other Changes", notes)

    def test_shell_code_in_a_subject_stays_text(self):
        subject = "fix: $(id) `id` EOF 'EOT' \"${HOME}\" %s {version} (a1)"
        self.assertIn(f"* {subject}\n", build_notes([subject], "v1.28.0"))

    def test_before_you_update_comes_first(self):
        notes = build_notes(["fix: one (a1)"], "v1.28.0", "- Back up first.\n")
        before = notes.index("### Before you update\n\n- Back up first.")
        self.assertLess(before, notes.index("### What's Changed"))
        self.assertNotIn("Before you update", build_notes(["fix: one"], "v1.28.0"))

    def test_a_pre_release_is_only_installed_by_name(self):
        notes = build_notes(["fix: one (a1)"], "v1.28.0-rc.1")
        self.assertIn("sudo elora update v1.28.0-rc.1\n", notes)
        self.assertNotIn("docs/deployment/install.md", notes)

    def test_tells_every_server_what_to_do(self):
        notes = build_notes(["fix: one (a1)"], "v1.28.0")
        self.assertIn("`sudo elora update`", notes)
        self.assertIn("docs/deployment/install.md", notes)
        self.assertIn("docs/deployment/migrate-to-docker.md", notes)
        self.assertNotIn("| sudo bash", notes)


if __name__ == "__main__":
    unittest.main()
