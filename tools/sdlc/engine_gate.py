"""Replay protected phase records and compare evidence against independent provenance."""

from dataclasses import dataclass
from datetime import datetime

from engine_contract import (
    CHECK_ID, DIGEST, FEATURE, GIT_SHA, LABEL, RISK, Invalid, labels, match, object_fields,
    require, sequence, version,
)

PHASES = ("spec", "clarify", "plan", "tasks", "implement", "test", "review", "pr")
INPUTS = ("spec", "plan", "tasks", "contract", "design")
GIT_FIELDS = ("head", "base", "candidate", "tree", "workflow")
DIGEST_FIELDS = ("policy", "registry", "fixtures")
IDENTITY_FIELDS = (
    "repository", "feature", "inputs", "runner", "run_id", "artifact_id", *GIT_FIELDS, *DIGEST_FIELDS,
)
ACTOR = r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}"
REPOSITORY = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
EVENT_COMMON = ("id", "kind", "repository", "feature", "actor", "role", "timestamp")
EVENT_FIELDS = {
    "revision": ("revision", "inputs"),
    "phase": ("revision", "target"),
    "approval": ("target", "inputs"),
    "revoke": ("target",),
    "risk": ("inputs", "revision", "target"),
}
RESULT_STATUSES = ("pass", "fail", "skipped", "error", "timeout", "unavailable")


def _inputs(value, where, *, partial=False):
    fields = ("spec",) if partial else INPUTS
    object_fields(value, fields, where, optional=tuple(set((*INPUTS, "model")) - set(fields)))
    for name, value_digest in value.items():
        match(value_digest, DIGEST, f"{name} digest")
    require(value.get("plan") == value.get("design"), "design digest must bind the exact plan")
    return value


def _identity(value, *, partial_inputs=False):
    object_fields(value, IDENTITY_FIELDS, "provenance identity")
    match(value["repository"], REPOSITORY, "repository")
    match(value["feature"], FEATURE, "feature")
    for field in GIT_FIELDS:
        match(value[field], GIT_SHA, field)
    for field in DIGEST_FIELDS:
        match(value[field], DIGEST, field)
    for field in ("runner", "run_id", "artifact_id"):
        match(value[field], LABEL, field)
    _inputs(value["inputs"], "identity inputs", partial=partial_inputs)
    return value


def _timestamp(value):
    match(value, r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", "event timestamp")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Flow:
    phase: str = "spec"
    inputs: dict | None = None
    revision: str | None = None
    spec_approval: dict | None = None
    implementation_approval: dict | None = None
    risk: str | None = None
    verified_phase: str | None = None

    def revise(self, event):
        new_inputs = _inputs(event["inputs"], "revision inputs", partial=True)
        new_head = match(event["revision"], GIT_SHA, "revision SHA")
        if self.inputs is None:
            self.phase = "spec"
        elif new_inputs["spec"] != self.inputs["spec"]:
            self.phase = "clarify"
            self.spec_approval = None
            self.implementation_approval = None
        elif new_inputs != self.inputs:
            if self.implementation_approval:
                self.phase = "tasks"
            self.implementation_approval = None
        elif self.revision != new_head and self.phase in ("test", "review", "pr"):
            self.phase = "implement"
        if (new_head, new_inputs) != (self.revision, self.inputs):
            self.risk = None
            self.verified_phase = None
        self.inputs, self.revision = new_inputs, new_head

    def advance(self, event, *, verified=False, reviewed=False):
        target = event["target"]
        require(event["revision"] == self.revision, "phase transition uses a stale revision")
        current = self.verified_phase or self.phase
        require(
            target in PHASES and PHASES.index(target) == PHASES.index(current) + 1,
            f"illegal phase transition from {current} to {target}",
        )
        require(target != "plan" or self.spec_approval, "spec approval is required before plan")
        require(target != "tasks" or "plan" in self.inputs, "tasks phase requires a plan")
        require(target != "implement" or self.implementation_approval, "implementation approval is required")
        require(target not in ("review", "pr") or verified, "phase advance requires current verified evidence")
        require(target != "pr" or reviewed, "PR phase requires two current human reviews")
        if target in ("review", "pr"):
            self.verified_phase = target
        else:
            self.phase = target

    def approve(self, event):
        target = event["target"]
        if target == "spec":
            accepted = object_fields(event["inputs"], ("spec",), "spec approval inputs")
            require(self.phase == "clarify" and not self.spec_approval, "spec approval requires clarify")
            require(accepted["spec"] == self.inputs["spec"], "spec approval has stale inputs")
            self.spec_approval = event
        elif target == "implementation":
            require(self.phase == "tasks" and not self.implementation_approval, "implementation approval requires tasks")
            require(self.spec_approval and event["prior"] == self.spec_approval["id"], "implementation approval lacks prior spec approval")
            require(_inputs(event["inputs"], "implementation inputs") == self.inputs, "implementation approval has stale inputs")
            self.implementation_approval = event
        else:
            raise Invalid("unknown approval stage")

    def revoke(self, event):
        target = event["target"]
        if self.spec_approval and target == self.spec_approval["id"]:
            self.spec_approval = self.implementation_approval = None
            self.phase = "clarify"
        elif self.implementation_approval and target == self.implementation_approval["id"]:
            self.implementation_approval = None
            self.phase = "tasks"
        else:
            raise Invalid("revocation has no active approval")
        self.verified_phase = None


def _provider_reviews(context, identity, risk):
    reviews = sequence(context.get("reviews", []), "provider reviews", allow_empty=True)
    implementer = context["implementer"].casefold()
    eligible = {actor.casefold() for actor in (*context["approvers"], *context["owners"])}
    owners = {actor.casefold() for actor in context["owners"]}
    current = {}
    seen_ids = set()
    for review in reviews:
        object_fields(review, ("id", "actor", "revision", "decision"), "provider review")
        identifier = match(review["id"], LABEL, "provider review ID")
        require(identifier not in seen_ids, "duplicate provider review ID")
        seen_ids.add(identifier)
        actor = match(review["actor"], ACTOR, "review actor").casefold()
        require(actor != implementer and actor in eligible, "provider review actor is not eligible")
        revision = match(review["revision"], GIT_SHA, "provider review revision")
        require(review["decision"] in ("approved", "changes_requested", "dismissed"), "invalid provider review decision")
        if revision == identity["head"]:
            require(actor not in current, "multiple current provider decisions for one actor")
            current[actor] = review["decision"]
    approved = {actor for actor, decision in current.items() if decision == "approved"}
    return len(approved) >= 2 and all(decision != "changes_requested" for decision in current.values()) and (
        risk != "high" or bool(approved & owners)
    )


def replay(context, *, verified_phase_events=False, reviewed=False, partial_inputs=False):
    """Evaluate an ordered history of protected events for one repository and feature."""
    object_fields(
        context,
        ("schema_version", "identity", "profile", "minimum_risk", "events", "implementer", "approvers", "owners"),
        "gate context",
        optional=("reviews",),
    )
    version(context["schema_version"], "context schema")
    identity = _identity(context["identity"], partial_inputs=partial_inputs)
    match(context["profile"], LABEL, "protected profile")
    require(context["minimum_risk"] in (*RISK, "unknown"), "invalid protected risk classification")
    implementer = match(context["implementer"], ACTOR, "implementer")
    actors = {
        "implementer": {implementer.casefold()},
        "approver": {actor.casefold() for actor in labels(context["approvers"], ACTOR, "approvers", allow_empty=True)},
        "owner": {actor.casefold() for actor in labels(context["owners"], ACTOR, "owners", allow_empty=True)},
    }
    parsed = Flow()
    event_ids = set()
    prior_time = None
    for event in sequence(context["events"], "events", allow_empty=True):
        require(type(event) is dict, "event must be an object")
        kind = event.get("kind")
        require(type(kind) is str and kind in EVENT_FIELDS, "unknown event kind")
        fields = EVENT_COMMON + EVENT_FIELDS[kind]
        if kind == "approval" and event.get("target") == "implementation":
            fields += ("prior",)
        object_fields(event, fields, "event")
        identifier = match(event["id"], LABEL, "event ID")
        require(identifier not in event_ids, f"duplicate event ID: {identifier}")
        event_ids.add(identifier)
        when = _timestamp(event["timestamp"])
        require(prior_time is None or prior_time <= when, "events are out of chronological order")
        prior_time = when
        require(
            event["repository"] == identity["repository"] and event["feature"] == identity["feature"],
            "event has a different repository or feature",
        )
        actor = match(event["actor"], ACTOR, "event actor").casefold()
        role = event["role"]
        require(type(role) is str and role in actors and actor in actors[role], "event actor is not authorized")
        if kind in ("phase", "revision"):
            require(role == "implementer", "phase and revision events require the implementer")
        else:
            require(role in ("owner", "approver") and actor != implementer.casefold(), "human decision cannot be self-approved")
        require(kind == "revision" or parsed.revision is not None, "event requires an initialized revision")

        if kind == "revision":
            parsed.revise(event)
        elif kind == "phase":
            parsed.advance(
                event, verified=verified_phase_events, reviewed=reviewed,
            )
        elif kind == "approval":
            parsed.approve(event)
        elif kind == "revoke":
            approval_actors = {
                item["actor"].casefold()
                for item in (parsed.spec_approval, parsed.implementation_approval)
                if item and item["id"] == event["target"]
            }
            require(role == "owner" or actor in approval_actors, "revocation requires the owner or approval actor")
            parsed.revoke(event)
        else:
            require(role == "owner", "risk classification requires an owner")
            require(event["target"] in RISK, "invalid risk classification")
            require(
                event["revision"] == parsed.revision and _inputs(event["inputs"], "risk inputs") == parsed.inputs,
                "risk classification has stale inputs",
            )
            parsed.risk = event["target"]
    return parsed


def _check_results(evidence, identity, required, registry):
    object_fields(evidence, ("schema_version", "identity", "results"), "evidence")
    version(evidence["schema_version"], "evidence schema")
    evidence_identity = _identity(evidence["identity"])
    for field in IDENTITY_FIELDS:
        require(evidence_identity[field] == identity[field], f"evidence provenance mismatch: {field}")

    results = {}
    for result in sequence(evidence["results"], "results"):
        object_fields(result, ("id", "status", "discovered"), "check result")
        identifier = match(result["id"], CHECK_ID, "result ID")
        require(identifier in required, f"unexpected result: {identifier}")
        require(identifier not in results, f"duplicate result: {identifier}")
        require(result["status"] in RESULT_STATUSES, f"invalid result status: {identifier}")
        discovered = labels(result["discovered"], LABEL, f"{identifier} discovery", allow_empty=True)
        if result["status"] == "pass":
            require(discovered == registry[identifier].discovery, f"test discovery mismatch: {identifier}")
        results[identifier] = result
    require(results.keys() == required, f"missing required results: {', '.join(sorted(required - results.keys()))}")
    return results


def evaluate_gate(contract, context, evidence, *, hosted=False):
    """Evaluate data read independently by the protected publisher or by the local CLI."""
    outcome = {"decision": "BLOCKED", "reason": "", "phase": "spec", "authority": "local", "checks": [], "trace": []}
    try:
        # Evaluate the prerequisites first. Claims of later phases cannot authorize a phase.
        flow = replay(context, verified_phase_events=True, reviewed=True)
        outcome["phase"] = flow.phase
        identity = context["identity"]
        require(identity["feature"] == contract.feature, "protected feature differs from candidate contract")
        require(context["profile"] == contract.profile, "candidate profile differs from protected profile")
        require(identity["registry"] == contract.registry_digest, "protected registry digest differs from loaded registry")
        require(identity["inputs"] == dict(contract.inputs), "protected inputs differ from candidate inputs")
        if flow.inputs != identity["inputs"]:
            if flow.inputs and flow.inputs["spec"] != identity["inputs"]["spec"]:
                outcome["phase"] = "clarify"
            elif flow.spec_approval:
                outcome["phase"] = "tasks"
            raise Invalid("events do not cover the candidate input digests")
        if flow.revision != identity["head"]:
            if flow.phase in ("test", "review", "pr"):
                outcome["phase"] = "implement"
            raise Invalid("events do not cover the current head")
        require(flow.spec_approval and flow.implementation_approval, "both human approvals are required")
        require(flow.phase == "test", "candidate must reach test before evidence can advance the phase")

        minimum_risk = context["minimum_risk"]
        if minimum_risk == "unknown":
            minimum_risk = flow.risk
        if minimum_risk is None:
            return outcome | {"decision": "REVIEW", "reason": "owner risk classification is required"}
        if flow.risk and RISK.index(flow.risk) > RISK.index(minimum_risk):
            minimum_risk = flow.risk
        if RISK.index(contract.risk) < RISK.index(minimum_risk):
            return outcome | {"decision": "REVIEW", "reason": "contract risk is below protected minimum"}
        if contract.risk == "high" and flow.implementation_approval["role"] != "owner":
            return outcome | {"decision": "REVIEW", "reason": "high risk requires owner approval"}

        registry = dict(contract.checks)
        results = _check_results(evidence, identity, contract.required, registry)
        outcome["checks"] = [results[identifier] for identifier in sorted(results)]
        outcome["trace"] = [
            edge | {
                "results": [
                    {
                        "id": identifier, "oracle": registry[identifier].oracle,
                        "negative_control": registry[identifier].negative_control, "status": results[identifier]["status"],
                        "run_id": identity["run_id"], "artifact_id": identity["artifact_id"],
                    }
                    for identifier in edge["checks"]
                ],
            }
            for edge in contract.trace
        ]
        failed = sorted(identifier for identifier, result in results.items() if result["status"] == "fail")
        if failed:
            return outcome | {"decision": "FAIL", "reason": f"required checks failed: {', '.join(failed)}"}
        incomplete = sorted(identifier for identifier, result in results.items() if result["status"] != "pass")
        require(not incomplete, f"required checks incomplete: {', '.join(incomplete)}")
        reviewed = _provider_reviews(context, identity, contract.risk)
        if flow.verified_phase == "pr" and not reviewed:
            return outcome | {"decision": "REVIEW", "reason": "PR phase requires two current human reviews", "phase": "review"}
        return outcome | {
            "decision": "PASS", "reason": "all required results and approvals are current",
            "authority": "hosted" if hosted else "local", "phase": flow.verified_phase or "review",
        }
    except (Invalid, ValueError) as error:
        return outcome | {"reason": str(error)}
