"""Regression controls for contract, phase and evidence verification."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "tools" / "sdlc"
FEATURE = ROOT / "specs" / "VD-2-verification-driven-kit"
REGISTRY = ROOT / "config" / "verification" / "registry.json"
sys.path.insert(0, str(ENGINE))

from engine_contract import Invalid, digest, load_contract, parse_contract, parse_json
from engine_gate import evaluate_gate, replay


def expected_fixture(contract):
    identity = {
        "repository": "example/kit", "feature": contract.feature,
        "head": "a" * 40, "base": "b" * 40, "candidate": "c" * 40, "tree": "d" * 40, "workflow": "e" * 40,
        "inputs": dict(contract.inputs), "runner": "rehearsal", "run_id": "run-23", "artifact_id": "artifact-12",
        "policy": "sha256:" + "f" * 64, "registry": contract.registry_digest, "fixtures": "sha256:" + "2" * 64,
    }
    context = {
        "schema_version": 1, "identity": identity, "profile": contract.profile,
        "implementer": "sol-user", "approvers": ["human-user"], "owners": ["owner-user"],
        "minimum_risk": "high", "events": [],
    }
    add_event(context, "revision", inputs=identity["inputs"], revision=identity["head"])
    add_event(context, "phase", target="clarify", revision=identity["head"])
    add_event(context, "approval", role="approver", target="spec", inputs={"spec": identity["inputs"]["spec"]})
    add_event(context, "phase", target="plan", revision=identity["head"])
    add_event(context, "phase", target="tasks", revision=identity["head"])
    add_event(context, "approval", role="owner", target="implementation", inputs=identity["inputs"], prior="event-3")
    add_event(context, "phase", target="implement", revision=identity["head"])
    add_event(context, "phase", target="test", revision=identity["head"])

    evidence = {
        "schema_version": 1,
        "identity": deepcopy(identity),
        "results": [
            {"id": identifier, "status": "pass", "discovered": sorted(record.discovery)}
            for identifier, record in contract.checks if identifier in contract.required
        ],
    }
    return context, evidence


def add_event(context, kind, role="implementer", **extra):
    counter = len(context["events"]) + 1
    actor = {"implementer": context["implementer"], "approver": context["approvers"][0], "owner": context["owners"][0]}[role]
    context["events"].append({
        "id": f"event-{counter}", "kind": kind, "repository": context["identity"]["repository"],
        "feature": context["identity"]["feature"], "actor": actor, "role": role,
        "timestamp": "2026-11-30T06:00:00Z",
    } | extra)


class ContractTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.feature = Path(directory.name)
        for name in ("spec.md", "plan.md", "tasks.md", "verification.yaml"):
            shutil.copy(FEATURE / name, self.feature / name)

    def edit(self, filename, old, new):
        path = self.feature / filename
        value = path.read_text()
        self.assertIn(old, value)
        path.write_text(value.replace(old, new, 1))

    def test_contract_validate(self):
        resolved = load_contract(self.feature, REGISTRY)
        self.assertEqual(len(resolved.required), 10)
        self.assertEqual(len(resolved.trace), 12)
        schema = json.loads(REGISTRY.with_name("contract.schema.json").read_text())
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(parse_contract((self.feature / "verification.yaml").read_bytes()))

    def test_contract_rejects_ambiguous_or_weak_inputs(self):
        controls = [
            ("schema_version: 1", "schema_version: 1\nschema_version: 1", "duplicate"),
            ("schema_version: 1", "schema_version: true", "must be 1"),
            ("schema_version: 1", "schema_version: '1'", "must be 1"),
            ("schema_version: 1", "schema_version: 01", "must be 1"),
            ("schema_version: 1", "schema_version: !!int 1", "explicit YAML tags"),
            ("risk: high", "risk: &alias high", "aliases and anchors"),
            ("risk: high", "risk: high\ncommand: printf pass", "unknown fields"),
            ("risk: high", "risk: [high]", "invalid risk"),
            ("profile: go-kit", "profile: unprotected", "unknown profile"),
            ("    required: true", "    required: yes", "must be boolean"),
            ("    required: true", "    required: false", "downgrades"),
            ("  - id: baseline.comparison", "  - id: arbitrary.command", "unregistered check"),
            ("oracle: baseline-case-oracle", "oracle: invented-oracle", "unregistered oracle"),
            ("id: INV-002", "id: INV-001", "duplicate invariant"),
            ("id: AC-002", "id: AC-001", "duplicate acceptance"),
        ]
        path = self.feature / "verification.yaml"
        original = path.read_text()
        for old, new, message in controls:
            with self.subTest(new=new):
                path.write_text(original)
                self.edit("verification.yaml", old, new)
                with self.assertRaisesRegex(Invalid, message):
                    load_contract(self.feature, REGISTRY)

    def test_trace_coverage_rejects_missing_task_and_oracle(self):
        self.edit("tasks.md", "| T06 |", "| T60 |")
        with self.assertRaisesRegex(Invalid, "T06 does not trace AC-006"):
            load_contract(self.feature, REGISTRY)
        shutil.copy(FEATURE / "tasks.md", self.feature / "tasks.md")
        self.edit("plan.md", "| trace.coverage |", "| arbitrary.command |")
        with self.assertRaisesRegex(Invalid, "missing verification design for trace.coverage"):
            load_contract(self.feature, REGISTRY)

    def test_displaying_a_fake_acceptance_table_in_code_fence_does_not_create_trace(self):
        spec = self.feature / "spec.md"
        spec.write_text(spec.read_text() + "\n```markdown\n| AC-999 | fake criterion |\n```\n")
        with self.assertRaisesRegex(Invalid, "spec revision"):
            load_contract(self.feature, REGISTRY)
        resolution = load_contract(FEATURE, REGISTRY)
        self.edit("verification.yaml", dict(resolution.inputs)["spec"], digest(spec.read_bytes()))
        self.assertEqual(len(load_contract(self.feature, REGISTRY).trace), 12)

    def test_json_rejects_duplicate_fields_and_nonfinite_numbers(self):
        for value in (b'{"authority":"local","authority":"hosted"}', b'{"policy":NaN}'):
            with self.subTest(value=value), self.assertRaises(Invalid):
                parse_json(value)


class GateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = load_contract(FEATURE, REGISTRY)

    def setUp(self):
        self.context, self.evidence = expected_fixture(self.contract)

    def decision(self, expected, reason=None, phase=None):
        report = evaluate_gate(self.contract, self.context, self.evidence)
        self.assertEqual(report["decision"], expected, report)
        if reason:
            self.assertIn(reason, report["reason"])
        if phase:
            self.assertEqual(report["phase"], phase)
        return report

    def test_current_evidence_passes_with_local_authority_and_trace(self):
        report = self.decision("PASS", phase="review")
        self.assertEqual(report["authority"], "local")
        self.assertEqual(len(report["checks"]), 10)
        self.assertEqual(len(report["trace"]), 12)
        self.assertEqual(report["trace"][0]["results"][0]["artifact_id"], "artifact-12")

    def test_missing_or_invalid_approvals_block(self):
        original = deepcopy(self.context)
        for change, reason in (
            ({"actor": "sol-user"}, "not authorized"),
            ({"actor": "unknown-user"}, "not authorized"),
            ({"feature": "OTHER-1"}, "different repository or feature"),
            ({"timestamp": "2026-99-99T99:99:99Z"}, "does not match format"),
            ({"prior": "replayed-event"}, "lacks prior spec approval"),
        ):
            with self.subTest(change=change):
                self.context = deepcopy(original)
                self.context["events"][5].update(change)
                self.decision("BLOCKED", reason)
        self.context = deepcopy(original)
        self.context["owners"].append("SOL-USER")
        self.context["events"][5]["actor"] = "SOL-USER"
        self.decision("BLOCKED", "cannot be self-approved")
        self.context = deepcopy(original)
        self.context["events"].pop(5)
        self.decision("BLOCKED", "implementation approval is required")

    def test_flow_return_routes_after_changes_and_revocation(self):
        original = deepcopy(self.context)
        revision = "f" * 40
        for field, route in (("spec", "clarify"), ("tasks", "tasks")):
            with self.subTest(field=field):
                self.context = deepcopy(original)
                inputs = self.context["identity"]["inputs"] | {field: "sha256:" + "b" * 64}
                add_event(self.context, "revision", inputs=inputs, revision=revision)
                phase = replay(self.context)
                self.assertEqual(phase.phase, route)
                self.assertIsNone(phase.implementation_approval)
                self.assertEqual(bool(phase.spec_approval), field != "spec")
        self.context = deepcopy(original)
        add_event(self.context, "revoke", role="owner", target="event-6")
        self.decision("BLOCKED", "both human approvals", "tasks")

    def test_new_code_requires_new_tests_and_evidence(self):
        revision = "f" * 40
        self.context["identity"]["head"] = revision
        self.decision("BLOCKED", "current head", "implement")
        add_event(self.context, "revision", revision=revision, inputs=self.context["identity"]["inputs"])
        self.decision("BLOCKED", "must reach test", "implement")
        add_event(self.context, "phase", revision=revision, target="test")
        self.decision("BLOCKED", "provenance mismatch: head", "test")
        self.evidence["identity"]["head"] = revision
        self.decision("PASS", phase="review")

    def test_protected_risk_can_demand_owner_review(self):
        self.context["minimum_risk"] = "unknown"
        self.decision("REVIEW", "owner risk classification")
        add_event(
            self.context, "risk", role="owner", target="high",
            revision=self.context["identity"]["head"], inputs=self.context["identity"]["inputs"],
        )
        self.decision("PASS")
        self.context["events"][5].update(actor="human-user", role="approver")
        self.decision("REVIEW", "high risk requires owner approval")

    def test_weak_or_replayed_context_cannot_pass(self):
        self.context["profile"] = "go-pilot"
        self.decision("BLOCKED", "differs from protected profile")
        self.context["profile"] = self.contract.profile
        self.context["identity"]["registry"] = "sha256:" + "8" * 64
        self.decision("BLOCKED", "registry digest")

    def test_spec_only_phase_records_can_resume_when_the_packet_is_ready(self):
        historical = self.context["events"][:4]
        historical[0]["inputs"] = historical[2]["inputs"]
        remaining = self.context["events"][4:]
        self.context["events"] = historical
        add_event(
            self.context, "revision", inputs=self.context["identity"]["inputs"],
            revision=self.context["identity"]["head"],
        )
        self.context["events"][-1]["id"] = "packet-complete"
        self.context["events"].extend(remaining)
        self.decision("PASS", phase="review")

    def test_later_phase_requires_current_evidence_and_provider_review(self):
        head = self.context["identity"]["head"]
        add_event(self.context, "phase", target="review", revision=head)
        add_event(self.context, "phase", target="pr", revision=head)
        with self.assertRaisesRegex(Invalid, "current verified evidence"):
            replay(self.context)
        self.decision("REVIEW", "two current human reviews", "review")
        self.context["reviews"] = [
            {"id": "provider-1", "actor": "owner-user", "revision": head, "decision": "approved"},
            {"id": "provider-2", "actor": "human-user", "revision": "b" * 40, "decision": "approved"},
        ]
        self.decision("REVIEW", "two current human reviews", "review")
        self.context["reviews"][1]["revision"] = head
        self.decision("PASS", phase="pr")
        self.evidence["identity"]["artifact_id"] = "unverified"
        self.decision("BLOCKED", "artifact_id", "test")

    def test_each_provenance_field_is_compared(self):
        identity = deepcopy(self.evidence["identity"])
        for field in identity:
            with self.subTest(field=field):
                if field == "inputs":
                    value = identity[field] | {"spec": "sha256:" + "f" * 64}
                elif field == "feature":
                    value = "VD-9"
                else:
                    value = identity[field][:-1] + ("f" if identity[field][-1] != "f" else "a")
                self.evidence["identity"] = identity | {field: value}
                self.decision("BLOCKED", "provenance mismatch: " + field)

    def test_evidence_rejects_missing_duplicate_unknown_empty_and_forged_success(self):
        original = deepcopy(self.evidence["results"])
        probes = [
            ([], "nonempty"),
            (original[1:], "missing required results"),
            ([original[0], *original], "duplicate result"),
            ([original[0] | {"id": "forged.check"}, *original[1:]], "unexpected result"),
            ([original[0] | {"discovered": []}, *original[1:]], "discovery mismatch"),
            ([original[0] | {"discovered": ["TestRenamed"]}, *original[1:]], "discovery mismatch"),
            ([original[0] | {"status": True}, *original[1:]], "invalid result status"),
        ]
        for results, reason in probes:
            with self.subTest(reason=reason):
                self.evidence["results"] = results
                self.decision("BLOCKED", reason)
        self.evidence["results"] = original
        self.evidence["trusted"] = True
        self.decision("BLOCKED", "unknown fields")

    def test_unsuccessful_result_classes(self):
        for status in ("fail", "skipped", "error", "timeout", "unavailable"):
            with self.subTest(status=status):
                self.evidence["results"][0]["status"] = status
                self.decision("FAIL" if status == "fail" else "BLOCKED", phase="test")

    def test_cli_cannot_assert_hosted_authority(self):
        with TemporaryDirectory() as directory:
            context = Path(directory) / "context.json"
            context.write_text(json.dumps(self.context))
            evidence = Path(directory) / "evidence.json"
            evidence.write_text(json.dumps(self.evidence))
            command = [
                sys.executable, str(ENGINE / "verify.py"), "gate", "--feature-dir", str(FEATURE),
                "--context", str(context), "--evidence", str(evidence),
            ]
            local = subprocess.run(command, check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(local.stdout)["authority"], "local")
            forged = subprocess.run([*command, "--hosted"], check=False, capture_output=True, text=True)
            self.assertNotEqual(forged.returncode, 0)


if __name__ == "__main__":
    unittest.main()
