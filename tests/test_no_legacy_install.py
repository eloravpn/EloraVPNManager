import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# the move into Docker, its tests, and the history of the project
MOVE = (
    "deploy/",
    "docs/deployment/",
    "docs/superpowers/",
    "docs/ROADMAP.md",
    "tests/test_no_legacy_install.py",
    "tests/test_deployment_docs.py",
)
# these only send the owner of an old server to the guide
POINTS_TO_GUIDE = ("README.md", "docs/development.md", ".github/workflows/ci.yml")


def files_with(text: str):
    found = subprocess.run(
        ["git", "grep", "-lIF", "--untracked", "-e", text],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        encoding="utf-8",
    ).stdout.splitlines()
    return [name for name in found if not name.startswith(MOVE)]


class NoLegacyInstallTest(unittest.TestCase):
    def test_the_script_is_gone(self):
        self.assertFalse((ROOT / "install.sh").exists())

    def test_nothing_uses_the_old_installation(self):
        for text in (
            "elora-vpn-backend.zip",
            "systemctl restart elora-vpn",
            "/opt/elora-vpn",
        ):
            with self.subTest(text):
                self.assertEqual(files_with(text), [])

    def test_only_pointers_to_the_guide_name_the_script(self):
        left = [n for n in files_with("install.sh") if n not in POINTS_TO_GUIDE]
        self.assertEqual(left, [])

    def test_nobody_is_sent_to_a_script_that_is_gone(self):
        for path in [ROOT / "README.md", *(ROOT / "docs" / "deployment").glob("*.md")]:
            with self.subTest(path.name):
                self.assertNotIn("main/install.sh", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
