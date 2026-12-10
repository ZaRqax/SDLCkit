"""Revalidate protected runner provenance and publish the App-owned check."""

import base64
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

from github import Blocked, GitHub, WORKFLOW, digest, environment, sha
from runner import INPUTS, MAX_BLOB, REGISTRY, ROOT, config, protected_identity

sys.path.insert(0, str(ROOT / "tools/sdlc"))
from engine_contract import Invalid, load_contract, parse_json
from engine_gate import evaluate_gate

RAW_NAME = "runner-evidence.json"


def artifact(provider, workflow, run, attempt, artifact_id, expected_digest):
    run_meta = provider.get(f"/actions/runs/{run}/attempts/{attempt}")
    if (
        run_meta["id"] != run or run_meta["run_attempt"] != attempt
        or run_meta["repository"]["full_name"] != provider.repo
        or run_meta["head_sha"] != workflow
        or run_meta["path"].split("@", 1)[0] != WORKFLOW
        or run_meta["event"] not in {"pull_request_target", "workflow_dispatch"}
    ):
        raise Blocked("runner is not a current protected workflow attempt")
    jobs = list(provider.pages(f"/actions/runs/{run}/attempts/{attempt}/jobs", "jobs"))
    producers = [job for job in jobs if job["name"] == "Protected sandbox runner"]
    if len(producers) != 1 or producers[0]["conclusion"] != "success":
        raise Blocked("protected runner job did not succeed")
    matches = [entry for entry in provider.pages(f"/actions/runs/{run}/artifacts", "artifacts")
               if entry["name"] == f"verification-runner-{attempt}"]
    if len(matches) != 1 or matches[0]["id"] != artifact_id:
        raise Blocked("artifact does not belong to protected run attempt")
    meta = provider.get(f"/actions/artifacts/{artifact_id}")
    if (
        meta["id"] != artifact_id or meta["expired"] is not False
        or meta["workflow_run"]["id"] != run or meta["workflow_run"]["head_sha"] != workflow
        or meta["digest"] != expected_digest
    ):
        raise Blocked("artifact metadata does not bind the protected runner")
    archive = provider.request(provider.prefix + f"/actions/artifacts/{artifact_id}/zip", redirect=True)
    if digest(archive) != expected_digest:
        raise Blocked("artifact ZIP digest does not match the protected upload")
    with zipfile.ZipFile(io.BytesIO(archive)) as zipped:
        entries = zipped.infolist()
        if len(entries) != 1 or entries[0].filename != RAW_NAME or entries[0].file_size > 8 * MAX_BLOB:
            raise Blocked("artifact contains unexpected archive members")
        return parse_json(zipped.read(entries[0]))


def phase_events(provider, number, settings):
    branch = settings["approval_branch"]
    provider.protection(branch)
    revision = sha(provider.get(f"/git/ref/heads/{branch}")["object"]["sha"])
    file = provider.get(f"/contents/.verification/approvals/{number}.json?ref={revision}")
    if file["type"] != "file" or file["encoding"] != "base64" or file["size"] > MAX_BLOB:
        raise Blocked("protected approval record is missing or oversized")
    data = base64.b64decode("".join(file["content"].split()), validate=True)
    if len(data) != file["size"]:
        raise Blocked("protected approval record has an invalid size")
    record = parse_json(data)
    if (
        type(record) is not dict
        or record.keys() != {"schema_version", "pull_request", "repository", "events"}
        or record["schema_version"] != 1
        or record["pull_request"] != number
        or record["repository"] != provider.repo
    ):
        raise Blocked("protected approval record does not bind this pull request")
    return revision, digest(data), record["events"]


def gate_result(raw, current, settings, run, attempt, number, artifact_id, events, author):
    if (type(raw) is not dict or raw.keys() != {"schema_version", "attempt", "pull_request", "identity", "results", "inputs"}
            or raw["schema_version"] != 1 or raw["attempt"] != attempt or raw["pull_request"] != number
            or type(raw["inputs"]) is not dict or raw["inputs"].keys() != INPUTS.keys()):
        raise Blocked("runner evidence envelope is invalid")
    data = {key: base64.b64decode(value, validate=True) for key, value in raw["inputs"].items()}
    if any(len(item) > MAX_BLOB for item in data.values()) or data["plan"] != data["design"]:
        raise Blocked("runner evidence inputs do not match bounded design bytes")
    identity = protected_identity(current, settings, data) | {"run_id": str(run)}
    if raw["identity"] != identity:
        raise Blocked("runner evidence does not bind current revisions and protected policy")
    identity |= {"artifact_id": str(artifact_id)}
    context = {"schema_version": 1, "identity": identity, "profile": settings["profile"], "minimum_risk": settings["minimum_risk"],
               "events": events, "implementer": author, "approvers": settings["owners"], "owners": settings["owners"]}
    with tempfile.TemporaryDirectory() as directory:
        feature = Path(directory)
        for kind, filename in INPUTS.items():
            (feature / filename).write_bytes(data[kind])
        contract = load_contract(feature, REGISTRY)
        evidence = {"schema_version": 1, "identity": identity, "results": raw["results"]}
        return evaluate_gate(contract, context, evidence, hosted=True)


def main():
    settings = config()
    if os.environ["GITHUB_REPOSITORY"] != settings["repository"]:
        raise Blocked("unexpected publisher repository")
    workflow, run, attempt, number = environment()
    app_id = int(os.environ["VERIFICATION_APP_ID"])
    artifact_id = int(os.environ["RUNNER_ARTIFACT_ID"])
    archive_digest = "sha256:" + os.environ["RUNNER_ARTIFACT_DIGEST"]
    if min(app_id, artifact_id, run, attempt) < 1 or not re.fullmatch(r"sha256:[0-9a-f]{64}", archive_digest):
        raise Blocked("publisher requires real GitHub App and artifact identities")

    provider = GitHub(settings["repository"], os.environ["GH_TOKEN"])
    writer = GitHub(settings["repository"], os.environ["VERIFICATION_APP_TOKEN"])
    writer.protection(settings["branch"], app_id)
    current, pull = provider.merge_identity(number, settings["branch"], workflow)
    url = f"https://github.com/{provider.repo}/actions/runs/{run}/attempts/{attempt}"
    try:
        raw = artifact(provider, workflow, run, attempt, artifact_id, archive_digest)
        approval_revision, approval_digest, events = phase_events(writer, number, settings)
        report = gate_result(raw, current, settings, run, attempt, number, artifact_id, events, pull["user"]["login"])
        if report["decision"] == "PASS":
            review_ids = writer.reviewers(number, pull, settings["owners"])
            report["reviews"] = review_ids
            report["approval_revision"] = approval_revision
            report["approval_digest"] = approval_digest
    except (Blocked, Invalid, OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        report = {"decision": "BLOCKED", "reason": str(error)[:500]}

    latest, _ = provider.merge_identity(number, settings["branch"], workflow)
    if latest != current:
        raise Blocked("merge candidate changed during publication")
    writer.protection(settings["branch"], app_id)
    if report["decision"] == "PASS":
        if writer.reviewers(number, pull, settings["owners"]) != report["reviews"]:
            raise Blocked("current PR reviews changed during publication")
        if (approval_revision, approval_digest, events) != phase_events(writer, number, settings):
            raise Blocked("protected phase decisions changed during publication")
    conclusion = "success" if report["decision"] == "PASS" else "failure"
    summary = json.dumps(report, indent=2, ensure_ascii=True)
    response = writer.check(latest["candidate"], conclusion, url, '~~~json\n' + summary + '\n~~~',
                            f"{number}:{run}:{attempt}:{artifact_id}")
    if (response["app"]["id"] != app_id or response["head_sha"] != latest["candidate"]
            or response["conclusion"] != conclusion or response["name"] != "Verification Gate"):
        raise Blocked("GitHub publication returned an unexpected App, revision or conclusion")
    print(f"{report['decision']} GitHub check {response['id']} for {latest['candidate']}")
    return 0 if conclusion == "success" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (Blocked, Invalid, OSError, ValueError, KeyError) as error:
        print("BLOCKED: " + str(error), file=sys.stderr)
        sys.exit(1)
