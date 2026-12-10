"""Exercise the published PowerShell entry point with native Python and Git."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sdlc.storage import exclusive

KIT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == "nt", "requires native Windows PowerShell")
class WindowsOnboardingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "Example project"
        self.root.mkdir()
        subprocess.run(["git", "init", "--quiet", self.root], check=True)

    def invoke(self, *args, expected=0):
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", KIT / "setup.ps1",
             "--target", self.root, "--harness", "codex", *args],
            cwd=self.root, capture_output=True, timeout=90,
        )
        self.assertEqual(result.returncode, expected, (result.stderr, result.stdout[:200]))
        return result

    def test_scoped_lifecycle(self):
        instructions = self.root / "AGENTS.md"
        original = b"# Existing project rules\r\n"
        instructions.write_bytes(original)
        self.assertEqual(json.loads(self.invoke("--dry-run", expected=1).stdout)["status"], "conflict")
        self.assertEqual(json.loads(self.invoke("--dry-run", "--merge").stdout)["status"], "preview")
        self.assertFalse((self.root / ".sdlc").exists())
        self.assertEqual(json.loads(self.invoke("--merge", "--non-interactive").stdout)["status"], "installed")
        self.assertTrue((self.root / ".codex/config.toml").is_file())
        self.assertEqual(json.loads(self.invoke().stdout)["operation_count"], 0)
        self.assertTrue(json.loads(self.invoke("--doctor").stdout)["read_only"])
        with exclusive(self.root / ".sdlc/install.lock"):
            self.assertIn(b"another installation owns", self.invoke(expected=1).stderr)
        item = self.root / "item.json"
        subprocess.run([sys.executable, "-X", "utf8", KIT / "scripts/sdlc.py", "intake",
                        "Check local work", "--source", "prompt", "--root", self.root,
                        "--output", item], check=True, stdout=subprocess.DEVNULL)
        self.assertEqual(json.loads(item.read_bytes())["goal"], "Check local work")
        self.assertEqual(json.loads(self.invoke("--uninstall").stdout)["status"], "uninstalled")
        self.assertEqual(instructions.read_bytes(), original)
        self.assertFalse((self.root / ".codex/config.toml").exists())

    def test_junction_is_excluded_from_discovery_and_writes(self):
        outside = self.root.parent / "other repo"
        outside.mkdir()
        subprocess.run(["git", "init", "--quiet", outside], check=True)
        junction = self.root / ".codex"
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", junction, outside],
                       check=True, stdout=subprocess.DEVNULL)
        try:
            doctor = json.loads(self.invoke("--doctor").stdout)
            self.assertEqual(len(doctor["inventory"]["projects"]), 1)
            self.assertIn(str(junction), doctor["inventory"]["skipped_symlinks"])
            self.invoke(expected=1)
            self.assertFalse((outside / "config.toml").exists())
        finally:
            junction.rmdir()
