import unittest

from scripts.previous_release_head import head_from_sources, last_release

A = 'revision = "a1"\ndown_revision = None\n'
B = 'revision = "b2"\ndown_revision = "a1"\n'
C = 'revision = "c3"\ndown_revision = "a1"\n'


class PreviousReleaseHeadTest(unittest.TestCase):
    def test_finds_the_only_revision_nothing_builds_on(self):
        self.assertEqual(head_from_sources({"a.py": A, "b.py": B}), "b2")

    def test_a_merge_revision_has_two_parents(self):
        merge = 'revision = "d4"\ndown_revision = ("b2", "c3")\n'
        sources = {"a.py": A, "b.py": B, "c.py": C, "d.py": merge}
        self.assertEqual(head_from_sources(sources), "d4")

    def test_reads_annotated_revisions(self):
        annotated = 'revision: str = "b2"\ndown_revision: str = "a1"\n'
        self.assertEqual(head_from_sources({"a.py": A, "b.py": annotated}), "b2")

    def test_two_heads_are_an_error(self):
        with self.assertRaisesRegex(ValueError, "b2, c3"):
            head_from_sources({"a.py": A, "b.py": B, "c.py": C})

    def test_never_runs_the_migration(self):
        self.assertEqual(head_from_sources({"a.py": A + "raise SystemExit(1)\n"}), "a1")


class LastReleaseTest(unittest.TestCase):
    def test_compares_versions_as_numbers(self):
        self.assertEqual(last_release(["v1.9.0", "v1.27.3", "v1.27.0"], []), "v1.27.3")

    def test_skips_the_version_being_released(self):
        tags = ["v1.27.3", "v1.28.0"]
        self.assertEqual(last_release(tags, ["v1.28.0"]), "v1.27.3")

    def test_skips_release_candidates_and_other_tags(self):
        tags = ["v1.27.3", "v1.28.0-rc.1", "vnext"]
        self.assertEqual(last_release(tags, []), "v1.27.3")

    def test_no_release_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "no release tag"):
            last_release([], [])


if __name__ == "__main__":
    unittest.main()
