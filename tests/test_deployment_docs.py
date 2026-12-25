import re
import unittest
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs" / "deployment"


class MoveGuideTest(unittest.TestCase):
    def test_both_languages_have_the_same_commands(self):
        english, persian = (
            re.findall(
                r"^```bash\n(.*?)^```",
                (DOCS / name).read_text(encoding="utf-8"),
                re.MULTILINE | re.DOTALL,
            )
            for name in ("migrate-to-docker.md", "migrate-to-docker.fa.md")
        )
        self.assertGreater(len(english), 5)
        self.assertEqual(english, persian)

    def test_the_old_script_keeps_the_installation(self):
        # without --update it puts a new installation in the place of the old one
        for name in ("migrate-to-docker.md", "migrate-to-docker.fa.md"):
            text = (DOCS / name).read_text(encoding="utf-8")
            self.assertIn("--update --version v1.27.3", text)
            self.assertEqual(text.count("--version v1"), 1)


class ImageAddressTest(unittest.TestCase):
    def test_the_release_publishes_where_servers_look(self):
        root = DOCS.parent.parent
        addresses = {
            name: set(
                re.findall(
                    r"ghcr\.io/[a-z0-9-]+/eloravpnmanager",
                    (root / name).read_text(encoding="utf-8"),
                )
            )
            for name in (
                "scripts/release.sh",
                "deploy/elora",
                "deploy/compose.env.example",
                "deploy/tests/install_guide_test.sh",
                "docs/deployment/install.md",
                "docs/deployment/migrate-to-docker.md",
                "docs/deployment/migrate-to-docker.fa.md",
            )
        }
        # GitHub lets the release publish only under the owner of the repository
        source = re.search(
            r"image\.source=\"https://github\.com/([^/]+)/",
            (root / "Dockerfile").read_text(encoding="utf-8"),
        )
        expected = {f"ghcr.io/{source.group(1).lower()}/eloravpnmanager"}
        self.assertEqual(addresses, {name: expected for name in addresses})

    def test_install_script_follows_a_moved_repository(self):
        script = (DOCS.parent.parent / "install.sh").read_text(encoding="utf-8")
        calls = re.findall(r"curl (\S+) \"?https://api\.github\.com", script)
        self.assertEqual(calls, ["-sL", "-sL"])
