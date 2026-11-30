"""Harness parity: both legacy CI checks pass and Claude/Pi consume one gate.

The canonical Claude bridges and the ported pi agents must reference the same
verification CLI, and the shared CLI must report identical decisions on good
and stale revisions regardless of which harness path invokes it.
"""

from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "tools" / "sdlc"
FEATURE = ROOT / "specs" / "VD-2-verification-driven-kit"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(ROOT))

from engine_contract import load_contract
from engine_gate import evaluate_gate
from tests.test_engine_verification import expected_fixture

GATE_REF = "python3 tools/sdlc/verify.py gate --feature-dir <dir> --context <json> --evidence <json>"
GUARD_REF = "python3 tools/sdlc/guardrails/check.py staged"


class ParityTests(unittest.TestCase):
    def test_both_legacy_ci_checks_pass(self):
        structural = subprocess.run(["bash", "scripts/check-kit.sh"], cwd=ROOT,
                                    capture_output=True, text=True)
        self.assertEqual(structural.returncode, 0, structural.stdout + structural.stderr)
        # Run the exact identifier-scan command CI runs, extracted from the workflow
        # so this test never carries a self-matching copy of the pattern.
        workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        command = re.search(r"if (git grep .*?); then", workflow)
        self.assertIsNotNone(command, "identifier scan command missing from ci.yml")
        scan = subprocess.run(["bash", "-c", command.group(1)], cwd=ROOT,
                              capture_output=True, text=True)
        self.assertEqual(scan.returncode, 1, "internal identifier found:\n" + scan.stdout)

    def test_claude_and_pi_reference_the_same_contract_and_gate(self):
        for role in ("verifier", "qa-lead"):
            claude = (ROOT / ".claude" / "agents" / f"{role}.md").read_text(encoding="utf-8")
            pi = (ROOT / "agents-config" / "pi" / "agents" / f"{role}.md").read_text(encoding="utf-8")
            self.assertIn(GATE_REF, claude, role)
            self.assertIn(GATE_REF, pi, role)
        for role in ("implementer", "engineer"):
            claude = (ROOT / ".claude" / "agents" / f"{role}.md").read_text(encoding="utf-8")
            pi = (ROOT / "agents-config" / "pi" / "agents" / f"{role}.md").read_text(encoding="utf-8")
            self.assertIn(GUARD_REF, claude, role)
            self.assertIn(GUARD_REF, pi, role)
        self.assertIn(GATE_REF, (ROOT / ".claude" / "commands" / "test.md").read_text(encoding="utf-8"))

    def test_identical_decisions_on_good_and_stale_revisions(self):
        contract = load_contract(FEATURE, ROOT / "config" / "verification" / "registry.json")
        context, evidence = expected_fixture(contract)
        good = evaluate_gate(contract, context, evidence)
        self.assertEqual(good["decision"], "PASS", good)
        stale = deepcopy(evidence)
        stale["identity"]["head"] = "f" * 40
        blocked = evaluate_gate(contract, context, stale)
        self.assertEqual(blocked["decision"], "BLOCKED", blocked)
        with TemporaryDirectory() as directory:
            context_path = Path(directory) / "context.json"
            context_path.write_text(json.dumps(context))
            for name, payload, expected in (("good", evidence, "PASS"), ("stale", stale, "BLOCKED")):
                evidence_path = Path(directory) / f"{name}.json"
                evidence_path.write_text(json.dumps(payload))
                # The exact command both harness runbooks document.
                result = subprocess.run(
                    [sys.executable, str(ENGINE / "verify.py"), "gate",
                     "--feature-dir", str(FEATURE), "--context", str(context_path),
                     "--evidence", str(evidence_path)],
                    cwd=ROOT, capture_output=True, text=True)
                report = json.loads(result.stdout)
                self.assertEqual(report["decision"], expected, report)
                self.assertEqual(report["authority"], "local")
                self.assertEqual(report["decision"], good["decision"] if name == "good" else blocked["decision"])


if __name__ == "__main__":
    unittest.main()
