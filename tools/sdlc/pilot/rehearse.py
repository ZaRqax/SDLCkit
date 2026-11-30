"""Local premerge rehearsal of the pilot lifecycle. Carries no hosted authority.

Runs the same oracles as the protected runner against an isolated copy of the
pilot module, then exercises the gate with fixture approvals: a valid candidate
must PASS, a behavior mutant and a partial domain literal must FAIL, an
out-of-scope change must fail scope review, and stale evidence must BLOCK.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "sdlc"))
sys.path.insert(0, str(ROOT / "tools" / "sdlc" / "host"))

from engine_contract import load_contract
from engine_gate import evaluate_gate
import runner

PACKET = ROOT / "specs" / "PILOT-1-inventory-label"
GUARDRAILS = ROOT / "tools" / "sdlc" / "guardrails" / "check.py"
BEHAVIOR = ROOT / "tools" / "sdlc" / "pilot" / "behavior"
SAMPLES = ["ordinary", "", "0123456789abcdef0123456789abcdef", "two words"]
GO_ENV = dict(os.environ, GOENV="off", GOTOOLCHAIN="local", GOWORK="off",
              GOPROXY="off", GOSUMDB="off", GOFLAGS="-mod=readonly")


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def run_status(argv, cwd):
    result = subprocess.run(argv, cwd=cwd, env=GO_ENV, capture_output=True, text=True, timeout=300)
    if result.returncode in (125, 126, 127) or result.returncode < 0:
        return "error", result.stdout + result.stderr
    return ("pass" if result.returncode == 0 else "fail"), result.stdout + result.stderr


def behavior_status(source):
    with tempfile.TemporaryDirectory(prefix="sdlc-rehearsal-oracle-") as scratch:
        oracle = Path(scratch) / "behavior"
        shutil.copytree(BEHAVIOR, oracle)
        module = source / runner.config()["module"]
        manifest = oracle / "go.mod"
        manifest.write_text(manifest.read_text().replace(
            "=> /source/" + runner.config()["module"], "=> " + str(module)))
        status, output = run_status(["go", "run", ".", *SAMPLES], oracle)
        expected = json.dumps([[sample, "bolt", "bolt"] for sample in SAMPLES],
                              separators=(",", ":")) + "\n"
        if status == "pass" and output != expected:
            return "fail", output
        return status, output


def checks_status(source, changes):
    settings = runner.config()
    statuses = {"scope.review": runner.scope_status(changes, settings)}
    if statuses["scope.review"] != "pass":
        return statuses | {check: "skipped" for check in settings["checks"] if check != "scope.review"}
    for check, selection in (("gen.reproduce", "gen"), ("go.guardrails", "go")):
        statuses[check], _ = run_status(
            [sys.executable, str(GUARDRAILS), "tree", "--root", str(source),
             "--policy", str(runner.POLICY), "--only", selection], source)
    module = source / settings["module"]
    statuses["go.race"], _ = run_status(["go", "test", "-race", "-count=1", "./..."], module)
    statuses["go.lint"], _ = run_status(["go", "vet", "./..."], module)
    statuses["pilot.lifecycle"], _ = behavior_status(source)
    return statuses


def fixture_context(identity, settings):
    context = {
        "schema_version": 1, "identity": identity, "profile": settings["profile"],
        "minimum_risk": settings["minimum_risk"], "implementer": "rehearsal-implementer",
        "approvers": ["rehearsal-reviewer"], "owners": ["rehearsal-owner"], "events": [],
        "reviews": [
            {"id": "rehearsal-review-1", "actor": "rehearsal-reviewer",
             "revision": identity["head"], "decision": "approved"},
            {"id": "rehearsal-review-2", "actor": "rehearsal-owner",
             "revision": identity["head"], "decision": "approved"},
        ],
    }

    def event(kind, role="implementer", **extra):
        actor = {"implementer": context["implementer"], "approver": context["approvers"][0],
                 "owner": context["owners"][0]}[role]
        context["events"].append({
            "id": f"event-{len(context['events']) + 1}", "kind": kind,
            "repository": identity["repository"], "feature": identity["feature"],
            "actor": actor, "role": role, "timestamp": "2026-11-30T06:00:00Z",
        } | extra)

    event("revision", inputs=identity["inputs"], revision=identity["head"])
    event("phase", target="clarify", revision=identity["head"])
    event("approval", role="approver", target="spec", inputs={"spec": identity["inputs"]["spec"]})
    event("phase", target="plan", revision=identity["head"])
    event("phase", target="tasks", revision=identity["head"])
    event("approval", role="owner", target="implementation", inputs=identity["inputs"], prior="event-3")
    event("phase", target="implement", revision=identity["head"])
    event("phase", target="test", revision=identity["head"])
    return context


def evidence(identity, statuses):
    registry = dict(load_contract(PACKET, runner.REGISTRY).checks)
    return {
        "schema_version": 1, "identity": identity,
        "results": [
            {"id": check, "status": status,
             "discovered": [registry[check].oracle] if status == "pass" else []}
            for check, status in statuses.items()
        ],
    }


def scenario(name, source, changes, identity, settings, contract, *, mutate=None, stale=False):
    if mutate:
        mutate(source)
    statuses = checks_status(source, changes)
    context = fixture_context(identity, settings)
    candidate_identity = identity | ({"head": "f" * 40} if stale else {})
    report = evaluate_gate(contract, context, evidence(candidate_identity, statuses))
    return {"scenario": name, "checks": statuses, "decision": report["decision"],
            "reason": report["reason"], "phase": report["phase"]}


def main():
    settings = runner.config()
    contract = load_contract(PACKET, runner.REGISTRY)
    head = git("rev-parse", "HEAD")
    data = {kind: (PACKET / filename).read_bytes() for kind, filename in runner.INPUTS.items()}
    identity = runner.protected_identity({
        "repository": settings["repository"], "feature": settings["feature"],
        "head": head, "base": head, "candidate": head, "tree": git("rev-parse", "HEAD^{tree}"),
        "workflow": head, "runner": "local-rehearsal", "run_id": "rehearsal-1",
        "artifact_id": "rehearsal-local",
    }, settings, data)
    module_rel = settings["module"]
    in_scope = {module_rel + "/main.go"}

    def mutant_behavior(source):
        entry = source / module_rel / "main.go"
        entry.write_text(entry.read_text().replace(
            "return handler.Product(id)",
            "product := handler.Product(id)\n\tproduct.SKU = \"\"\n\treturn product"))

    def mutant_partial(source):
        entry = source / module_rel / "main.go"
        entry.write_text('package pilot\n\nimport "example.com/verification/pilot/domain"\n\n'
                         'func NewProduct(id string) domain.Product {\n'
                         '\treturn domain.Product{ID: id}\n}\n')

    results = []
    with tempfile.TemporaryDirectory(prefix="sdlc-rehearsal-") as scratch:
        for name, changes, mutate, stale, expected in (
            ("valid", in_scope, None, False, "PASS"),
            ("behavior-mutant", in_scope, mutant_behavior, False, "FAIL"),
            ("partial-literal", in_scope, mutant_partial, False, "FAIL"),
            ("out-of-scope", in_scope | {"README.md"}, None, False, "FAIL"),
            ("stale-evidence", in_scope, None, True, "BLOCKED"),
        ):
            source = Path(scratch) / name
            (source / module_rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(ROOT / module_rel, source / module_rel)
            report = scenario(name, source, changes, identity, settings, contract,
                              mutate=mutate, stale=stale)
            report["expected"] = expected
            report["matched"] = report["decision"] == expected
            results.append(report)
    report = {
        "schema_version": 1, "authority": "local", "feature": settings["feature"],
        "head": head, "registry": identity["registry"],
        "scenarios": results,
        "matched": all(item["matched"] for item in results),
    }
    output = PACKET / "rehearsal-report.json"
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["matched"] else 1


if __name__ == "__main__":
    sys.exit(main())
