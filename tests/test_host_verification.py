"""Offline trust-boundary controls for the protected hosted Verification Gate.

Hosted CI cannot run offline, so these tests stub the GitHub provider, the Docker
sandbox and the network while exercising the real validation code in
tools/sdlc/host. They mirror the ci.authority oracle row of the approved plan:
weakened protection, spoofed identities, tampered provenance and deliberately
broken behavior must all fail closed, and only the full protected chain passes.
"""

import base64
import contextlib
from copy import deepcopy
import email.message
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
import zipfile

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "tools" / "sdlc" / "host"
ENGINE = ROOT / "tools" / "sdlc"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(HOST))

import github as host_github
import runner as host_runner
import publish as host_publish
from engine_contract import load_contract
from engine_gate import evaluate_gate

REPO = "ZaRqax/SDLCkit"
BRANCH = "main"
BASE = "b" * 40
HEAD = "a" * 40
CANDIDATE = "c" * 40
TREE = "d" * 40
NUMBER = 7
RUN = 910
ATTEMPT = 2
ARTIFACT_ID = 9001
APP_ID = 424242
APPROVAL_REVISION = "1" * 40
OWNER = "ZaRqax"
IMPLEMENTER = "sol-user"


def pull_value():
    return {
        "state": "open", "draft": False, "mergeable": True,
        "base": {"sha": BASE, "ref": BRANCH, "repo": {"full_name": REPO}},
        "head": {"sha": HEAD}, "merge_commit_sha": CANDIDATE,
        "user": {"login": IMPLEMENTER},
    }


def commit_value():
    return {"sha": CANDIDATE, "parents": [{"sha": BASE}, {"sha": HEAD}], "tree": {"sha": TREE}}


def identity_routes(pull=None, ref=None, commit=None):
    return {
        f"/pulls/{NUMBER}": pull_value() if pull is None else pull,
        f"/git/ref/heads/{BRANCH}": {"object": {"sha": BASE}} if ref is None else ref,
        f"/git/commits/{CANDIDATE}": commit_value() if commit is None else commit,
    }


def merge_identity_value():
    return {"repository": REPO, "head": HEAD, "base": BASE, "candidate": CANDIDATE,
            "tree": TREE, "workflow": BASE}


def protection_value():
    return {
        "enforce_admins": {"enabled": True},
        "allow_force_pushes": {"enabled": False},
        "allow_deletions": {"enabled": False},
        "required_pull_request_reviews": {
            "required_approving_review_count": 2,
            "require_code_owner_reviews": True,
            "dismiss_stale_reviews": True,
            "require_last_push_approval": True,
            "bypass_pull_request_allowances": {"users": [], "teams": [], "apps": []},
        },
        "required_status_checks": {
            "strict": True,
            "checks": [{"context": host_github.CHECK, "app_id": APP_ID}],
        },
    }


def review_value(identifier, login, state="APPROVED", commit_id=HEAD, actor_type="User"):
    return {"id": identifier, "user": {"login": login, "type": actor_type},
            "state": state, "commit_id": commit_id}


class FakeResponse:
    def __init__(self, data):
        self.data = data

    def read(self, limit=-1):
        return self.data if limit < 0 else self.data[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeProvider(host_github.GitHub):
    """Offline provider stand-in that routes reads from fixed tables."""

    def __init__(self, routes=None, page_routes=None):
        super().__init__(REPO, "offline-token")
        self.routes = dict(routes or {})
        self.page_routes = dict(page_routes or {})
        self.calls = []

    def get(self, path):
        self.calls.append(("get", path))
        value = self.routes[path]
        return value() if callable(value) else value

    def pages(self, path, key=None):
        self.calls.append(("pages", path))
        items = self.page_routes[path]
        yield from (items if key is None else items[key])

    def request(self, path, payload=None, redirect=False):
        self.calls.append(("request", path, payload, redirect))
        value = self.routes[path]
        return value() if callable(value) else value


def http_error(code, location=None):
    headers = email.message.Message()
    if location is not None:
        headers["Location"] = location
    return urllib.error.HTTPError(host_github.API, code, "error", headers, io.BytesIO(b""))


def pilot_packet():
    """A self-contained go-pilot packet for feature PILOT-1 at medium risk."""
    spec = (
        "# PILOT-1 inventory label pilot\n\n"
        "| ID | Observable outcome |\n"
        "|---|---|\n"
        "| AC-001 | The pilot candidate passes every protected check within the approved scope. |\n"
    ).encode()
    tasks = (
        "# PILOT-1 tasks\n\n"
        "| ID | Work item |\n"
        "|---|---|\n"
        "| T01 | Implement the inventory label within the protected scope. Traces AC-001. |\n"
    ).encode()
    plan = (
        "# PILOT-1 plan\n\n"
        "| Check | Verification design |\n"
        "|---|---|\n"
        "| gen.reproduce | Regenerate the label and compare exact bytes and paths. |\n"
        "| go.guardrails | Typed fixtures reject partial structs and transport-to-repository access. |\n"
        "| go.race | Run the module suite with the race detector. |\n"
        "| go.lint | Run the pinned vet command. |\n"
        "| pilot.lifecycle | Rehearse the behavior oracle and reject a deliberate mutant. |\n"
        "| scope.review | Only the approved packet and module paths may change. |\n"
    ).encode()
    contract = (
        "schema_version: 1\n"
        "feature: PILOT-1\n"
        f"spec_revision: {host_github.digest(spec)}\n"
        "risk: medium\n"
        "profile: go-pilot\n"
        "requirements:\n"
        "  - id: AC-001\n"
        "    tasks: [T01]\n"
        "    checks: [gen.reproduce, go.guardrails, go.race, go.lint, pilot.lifecycle, scope.review]\n"
        "invariants:\n"
        "  - id: INV-001\n"
        "    description: Only current in-scope evidence with human review can authorize merge.\n"
        "    checks: [pilot.lifecycle, scope.review]\n"
        "checks:\n"
        "  - id: gen.reproduce\n"
        "    oracle: generated-tree-oracle\n"
        "    required: true\n"
        "  - id: go.guardrails\n"
        "    oracle: typed-go-fixture-oracle\n"
        "    required: true\n"
        "  - id: go.race\n"
        "    oracle: go-race-oracle\n"
        "    required: true\n"
        "  - id: go.lint\n"
        "    oracle: go-lint-oracle\n"
        "    required: true\n"
        "  - id: pilot.lifecycle\n"
        "    oracle: pilot-rehearsal-oracle\n"
        "    required: true\n"
        "  - id: scope.review\n"
        "    oracle: protected-scope-oracle\n"
        "    required: true\n"
    ).encode()
    return {"spec": spec, "plan": plan, "tasks": tasks, "contract": contract, "design": plan}


def input_digests(data):
    return {kind: host_github.digest(raw) for kind, raw in data.items()}


def fixture_events(inputs, head, repository=REPO, feature="PILOT-1"):
    """revision -> clarify -> spec approval -> plan -> tasks -> implementation approval -> implement -> test."""
    events = []

    def add(kind, role="implementer", **extra):
        actor = {"implementer": IMPLEMENTER, "approver": OWNER, "owner": OWNER}[role]
        events.append({
            "id": f"event-{len(events) + 1}", "kind": kind, "repository": repository,
            "feature": feature, "actor": actor, "role": role,
            "timestamp": "2026-11-30T06:00:00Z",
        } | extra)

    add("revision", inputs=inputs, revision=head)
    add("phase", target="clarify", revision=head)
    add("approval", role="approver", target="spec", inputs={"spec": inputs["spec"]})
    add("phase", target="plan", revision=head)
    add("phase", target="tasks", revision=head)
    add("approval", role="owner", target="implementation", inputs=inputs, prior="event-3")
    add("phase", target="implement", revision=head)
    add("phase", target="test", revision=head)
    return events


def runner_evidence(settings, data, current, run=RUN, attempt=ATTEMPT, number=NUMBER):
    identity = host_runner.protected_identity(current, settings, data) | {"run_id": str(run)}
    results = [{"id": check, "status": "pass", "discovered": [oracle]}
               for check, oracle in settings["checks"].items()]
    return {
        "schema_version": 1, "attempt": attempt, "pull_request": number, "identity": identity,
        "results": results,
        "inputs": {kind: base64.b64encode(raw).decode() for kind, raw in data.items()},
    }


def evidence_zip(raw_bytes):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(host_publish.RAW_NAME, raw_bytes)
    return buffer.getvalue()


def artifact_routes(provider, archive, run=RUN, attempt=ATTEMPT, artifact_id=ARTIFACT_ID, workflow=BASE):
    routes = {
        f"/actions/runs/{run}/attempts/{attempt}": {
            "id": run, "run_attempt": attempt, "repository": {"full_name": REPO},
            "head_sha": workflow, "path": host_github.WORKFLOW + "@refs/heads/main",
            "event": "pull_request_target",
        },
        f"/actions/artifacts/{artifact_id}": {
            "id": artifact_id, "expired": False,
            "workflow_run": {"id": run, "head_sha": workflow},
            "digest": host_github.digest(archive),
        },
        provider.prefix + f"/actions/artifacts/{artifact_id}/zip": archive,
    }
    page_routes = {
        f"/actions/runs/{run}/attempts/{attempt}/jobs": {
            "jobs": [{"name": "Protected sandbox runner", "conclusion": "success"}],
        },
        f"/actions/runs/{run}/artifacts": {
            "artifacts": [{"name": f"verification-runner-{attempt}", "id": artifact_id}],
        },
    }
    return routes, page_routes


def approval_record(events, number=NUMBER, repository=REPO):
    return {"schema_version": 1, "pull_request": number, "repository": repository, "events": events}


def phase_events_routes(provider, record_data, revision=APPROVAL_REVISION, number=NUMBER):
    # phase_events reads bare paths; GitHub.get adds the repository prefix itself.
    branch = host_runner.config()["approval_branch"]
    encoded = base64.b64encode(record_data).decode()
    wrapped = "\n".join(encoded[index:index + 76] for index in range(0, len(encoded), 76))
    return {
        f"/git/ref/heads/{branch}": {"object": {"sha": revision}},
        f"/contents/.verification/approvals/{number}.json?ref={revision}": {
            "type": "file", "encoding": "base64", "size": len(record_data), "content": wrapped,
        },
    }


def run_git(repo, *args):
    env = os.environ | {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.check_output(["git", "-C", str(repo), *args], env=env, stderr=subprocess.PIPE)


def make_repo(directory):
    repo = Path(directory)
    repo.mkdir(parents=True, exist_ok=True)
    run_git(repo, "init", "-q", "-b", "main")
    run_git(repo, "config", "user.email", "pilot@example.com")
    run_git(repo, "config", "user.name", "Pilot")
    return repo


def commit_files(repo, message):
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-qm", message)
    return run_git(repo, "rev-parse", "HEAD").decode().strip()


def make_merge_source(directory):
    """A local source repo with a GitHub-style refs/pull/N/merge commit, fully offline."""
    repo = make_repo(Path(directory) / "source")
    (repo / "base.txt").write_text("base\n")
    base = commit_files(repo, "base")
    run_git(repo, "checkout", "-q", "-b", "feature")
    (repo / "head.txt").write_text("head\n")
    head = commit_files(repo, "head")
    tree = run_git(repo, "rev-parse", "HEAD^{tree}").decode().strip()
    candidate = run_git(repo, "commit-tree", tree, "-p", base, "-p", head, "-m", "merge").decode().strip()
    run_git(repo, "update-ref", f"refs/pull/{NUMBER}/merge", candidate)
    return repo, {"base": base, "head": head, "tree": tree, "candidate": candidate}


def offline_git(source, calls=None):
    """Route only the network fetch to the local source repo; every other git call stays real."""
    real_git = host_runner.git

    def git(repo, *args, env=None):
        if calls is not None:
            calls.append((args, env))
        if args[0] == "fetch":
            args = (*args[:4], str(source), *args[5:])
        return real_git(repo, *args, env=env)

    return git


def tree_entry(path, size=1, mode="100644", kind="blob", oid=None):
    oid = "a" * 40 if oid is None else oid
    return f"{mode} {kind} {oid} {size}".encode() + b"\t" + path.encode() + b"\0"


@contextlib.contextmanager
def pinned_fixture_tree():
    """Snapshot the protected fixture trees so concurrent work cannot drift the digests.

    digest_tree records paths relative to runner.ROOT, so the snapshot root also
    stands in for ROOT while the protected identity is recomputed.
    """
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        shutil.copytree(host_runner.PILOT, root / "pilot")
        shutil.copytree(host_runner.GUARDRAILS, root / "guardrails")
        module = host_runner.config()["module"]
        shutil.copytree(ROOT / module, root / module)
        with mock.patch.object(host_runner, "ROOT", root), \
                mock.patch.object(host_runner, "PILOT", root / "pilot"), \
                mock.patch.object(host_runner, "GUARDRAILS", root / "guardrails"):
            yield root


class MergeIdentityTests(unittest.TestCase):
    def provider(self, **overrides):
        return FakeProvider(identity_routes(**overrides))

    def test_accepts_valid_identity(self):
        identity, pull = self.provider().merge_identity(NUMBER, BRANCH, BASE)
        self.assertEqual(identity, merge_identity_value())
        self.assertEqual(pull["user"]["login"], IMPLEMENTER)

    def test_rejects_draft_closed_or_unmergeable(self):
        for change in ({"state": "closed"}, {"draft": True}, {"mergeable": False}, {"mergeable": None}):
            with self.subTest(change=change):
                pull = pull_value() | change
                with self.assertRaises(host_github.Blocked):
                    self.provider(pull=pull).merge_identity(NUMBER, BRANCH, BASE)

    def test_rejects_wrong_base_ref_or_repository(self):
        for base in ({"sha": BASE, "ref": "develop", "repo": {"full_name": REPO}},
                     {"sha": BASE, "ref": BRANCH, "repo": {"full_name": "elsewhere/kit"}}):
            with self.subTest(base=base):
                pull = pull_value() | {"base": base}
                with self.assertRaises(host_github.Blocked):
                    self.provider(pull=pull).merge_identity(NUMBER, BRANCH, BASE)

    def test_rejects_base_sha_drift_against_protected_head(self):
        provider = self.provider(ref={"object": {"sha": "f" * 40}})
        with self.assertRaises(host_github.Blocked):
            provider.merge_identity(NUMBER, BRANCH, BASE)

    def test_rejects_workflow_sha_drift(self):
        with self.assertRaises(host_github.Blocked):
            self.provider().merge_identity(NUMBER, BRANCH, "f" * 40)

    def test_rejects_wrong_merge_commit_parents(self):
        variants = [
            commit_value() | {"sha": "f" * 40},
            commit_value() | {"parents": [{"sha": HEAD}, {"sha": BASE}]},
            commit_value() | {"parents": [{"sha": BASE}]},
            commit_value() | {"parents": [{"sha": BASE}, {"sha": HEAD}, {"sha": "f" * 40}]},
        ]
        for commit in variants:
            with self.subTest(commit=commit):
                with self.assertRaises(host_github.Blocked):
                    self.provider(commit=commit).merge_identity(NUMBER, BRANCH, BASE)

    def test_rejects_invalid_shas(self):
        variants = [
            pull_value() | {"base": {"sha": "xyz", "ref": BRANCH, "repo": {"full_name": REPO}}},
            pull_value() | {"head": {"sha": "a" * 39}},
            pull_value() | {"merge_commit_sha": "not-a-sha"},
        ]
        for pull in variants:
            with self.subTest(pull=pull):
                with self.assertRaisesRegex(host_github.Blocked, "invalid full commit SHA"):
                    self.provider(pull=pull).merge_identity(NUMBER, BRANCH, BASE)
        commit = commit_value() | {"tree": {"sha": "d" * 39}}
        with self.assertRaisesRegex(host_github.Blocked, "invalid full commit SHA"):
            self.provider(commit=commit).merge_identity(NUMBER, BRANCH, BASE)


class ProtectionTests(unittest.TestCase):
    def provider(self, value):
        return FakeProvider({f"/branches/{BRANCH}/protection": value})

    def test_accepts_full_configuration(self):
        self.provider(protection_value()).protection(BRANCH, APP_ID)

    def test_codeowners_is_optional(self):
        value = protection_value()
        value["required_pull_request_reviews"]["require_code_owner_reviews"] = False
        self.provider(value).protection(BRANCH, APP_ID)

    def test_rejects_each_weakening_individually(self):
        def mutate(path, value):
            def apply(target):
                node = target
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = value
            return apply

        controls = [
            (("enforce_admins", "enabled"), False),
            (("allow_force_pushes", "enabled"), True),
            (("allow_deletions", "enabled"), True),
            (("required_pull_request_reviews", "required_approving_review_count"), 1),
            (("required_pull_request_reviews", "dismiss_stale_reviews"), False),
            (("required_pull_request_reviews", "require_last_push_approval"), False),
            (("required_pull_request_reviews", "bypass_pull_request_allowances"), {"users": ["intruder"]}),
            (("required_pull_request_reviews", "bypass_pull_request_allowances"), {"apps": [APP_ID]}),
            (("required_status_checks", "strict"), False),
            (("required_status_checks", "checks"), []),
            (("required_status_checks", "checks"), [{"context": host_github.CHECK, "app_id": APP_ID + 1}]),
            (("required_status_checks", "checks"), [{"context": "Other Gate", "app_id": APP_ID}]),
        ]
        for path, value in controls:
            with self.subTest(path=path, value=value):
                weakened = protection_value()
                mutate(path, value)(weakened)
                with self.assertRaises(host_github.Blocked):
                    self.provider(weakened).protection(BRANCH, APP_ID)

    def test_rejects_missing_protection_fields(self):
        for field in ("enforce_admins", "allow_force_pushes", "allow_deletions",
                      "required_pull_request_reviews", "required_status_checks"):
            with self.subTest(field=field):
                weakened = protection_value()
                del weakened[field]
                with self.assertRaises(host_github.Blocked):
                    self.provider(weakened).protection(BRANCH, APP_ID)

    def test_without_app_id_only_review_protection_is_bound(self):
        value = protection_value()
        value["required_status_checks"] = {"strict": False, "checks": []}
        self.provider(value).protection(BRANCH)


class ReviewersTests(unittest.TestCase):
    def setUp(self):
        self.owners = [OWNER]

    def provider(self, reviews, permissions=None):
        permissions = {"zarqax": "write", "human-user": "write"} if permissions is None else permissions
        routes = {f"/collaborators/{login}/permission": {"permission": level}
                  for login, level in permissions.items()}
        return FakeProvider(routes, {f"/pulls/{NUMBER}/reviews": reviews})

    def test_accepts_two_current_approvals_including_owner(self):
        reviews = [review_value(101, OWNER), review_value(102, "human-user")]
        approved = self.provider(reviews).reviewers(NUMBER, pull_value(), self.owners)
        self.assertEqual(approved, [(101, "zarqax"), (102, "human-user")])

    def test_rejects_single_approval(self):
        with self.assertRaises(host_github.Blocked):
            self.provider([review_value(101, OWNER)]).reviewers(NUMBER, pull_value(), self.owners)

    def test_rejects_self_review_by_pr_creator(self):
        reviews = [review_value(101, OWNER), review_value(102, IMPLEMENTER)]
        with self.assertRaises(host_github.Blocked):
            self.provider(reviews).reviewers(NUMBER, pull_value(), self.owners)

    def test_rejects_stale_commit_id(self):
        reviews = [review_value(101, OWNER), review_value(102, "human-user", commit_id="f" * 40)]
        with self.assertRaises(host_github.Blocked):
            self.provider(reviews).reviewers(NUMBER, pull_value(), self.owners)

    def test_rejects_bot_actor(self):
        reviews = [review_value(101, OWNER), review_value(102, "ci-bot", actor_type="Bot")]
        with self.assertRaises(host_github.Blocked):
            self.provider(reviews).reviewers(NUMBER, pull_value(), self.owners)

    def test_rejects_ineligible_permission(self):
        for level in ("read", "triage"):
            with self.subTest(level=level):
                reviews = [review_value(101, OWNER), review_value(102, "human-user")]
                permissions = {"zarqax": "write", "human-user": level}
                with self.assertRaises(host_github.Blocked):
                    self.provider(reviews, permissions).reviewers(NUMBER, pull_value(), self.owners)

    def test_rejects_changes_requested_or_dismissed_latest_state(self):
        for state in ("CHANGES_REQUESTED", "DISMISSED"):
            with self.subTest(state=state):
                reviews = [review_value(101, OWNER), review_value(102, "human-user"),
                           review_value(103, "human-user", state=state)]
                with self.assertRaises(host_github.Blocked):
                    self.provider(reviews).reviewers(NUMBER, pull_value(), self.owners)

    def test_rejects_missing_owner_approval(self):
        reviews = [review_value(101, "human-user"), review_value(102, "other-user")]
        permissions = {"human-user": "write", "other-user": "write"}
        with self.assertRaises(host_github.Blocked):
            self.provider(reviews, permissions).reviewers(NUMBER, pull_value(), self.owners)

    def test_actor_and_owner_matching_is_case_insensitive(self):
        pull = pull_value() | {"user": {"login": "Sol-User"}}
        reviews = [review_value(101, "ZARQAX"), review_value(102, "human-user"),
                   review_value(103, "SOL-USER")]
        approved = self.provider(reviews).reviewers(NUMBER, pull, ["zarqax"])
        self.assertEqual(approved, [(101, "zarqax"), (102, "human-user")])


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.provider = host_github.GitHub(REPO, "offline-token")

    def test_no_redirect_handler_never_follows(self):
        handler = host_github.NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, "Found", {}, "https://elsewhere.example"))

    def test_request_reads_bounded_json_without_redirects(self):
        opener = mock.Mock()
        opener.open.return_value = FakeResponse(b'{"ok": true}')
        with mock.patch.object(host_github.urllib.request, "build_opener", return_value=opener) as build:
            self.assertEqual(self.provider.get("/pulls/7"), {"ok": True})
        self.assertIsInstance(build.call_args.args[0], host_github.NoRedirect)
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, host_github.API + "/repos/" + REPO + "/pulls/7")
        self.assertEqual(request.get_header("Authorization"), "Bearer offline-token")

    def test_http_error_blocks(self):
        opener = mock.Mock()
        opener.open.side_effect = http_error(404)
        with mock.patch.object(host_github.urllib.request, "build_opener", return_value=opener):
            with self.assertRaisesRegex(host_github.Blocked, "HTTP 404"):
                self.provider.get("/pulls/7")

    def test_api_redirect_is_not_followed(self):
        opener = mock.Mock()
        opener.open.side_effect = http_error(302, "https://elsewhere.example/steal")
        with mock.patch.object(host_github.urllib.request, "build_opener", return_value=opener):
            with self.assertRaisesRegex(host_github.Blocked, "HTTP 302"):
                self.provider.get("/pulls/7")
        self.assertEqual(opener.open.call_count, 1)

    def test_artifact_redirect_requires_https(self):
        for location in ("http://cdn.example/artifact", "ftp://cdn.example/artifact",
                         "https://user:pass@cdn.example/artifact", "https:///artifact", "not-a-url"):
            with self.subTest(location=location):
                opener = mock.Mock()
                opener.open.side_effect = http_error(302, location)
                with mock.patch.object(host_github.urllib.request, "build_opener", return_value=opener):
                    with self.assertRaisesRegex(host_github.Blocked, "invalid artifact download redirect"):
                        self.provider.request("/repos/x/zip", redirect=True)

    def test_artifact_redirect_downloads_without_forwarding_the_token(self):
        target = "https://cdn.example/artifact?signature=abc"
        opener = mock.Mock()
        opener.open.side_effect = [http_error(302, target), FakeResponse(b"archive-bytes")]
        with mock.patch.object(host_github.urllib.request, "build_opener", return_value=opener):
            data = self.provider.request("/repos/x/zip", redirect=True)
        self.assertEqual(data, b"archive-bytes")
        self.assertEqual(opener.open.call_count, 2)
        self.assertEqual(opener.open.call_args_list[1].args[0], target)

    def test_oversized_response_blocks(self):
        opener = mock.Mock()
        opener.open.return_value = FakeResponse(b"x" * (host_github.MAX_RESPONSE + 1))
        with mock.patch.object(host_github.urllib.request, "build_opener", return_value=opener):
            with self.assertRaisesRegex(host_github.Blocked, "exceeds limit"):
                self.provider.get("/pulls/7")

    def test_read_bounded_enforces_the_limit(self):
        self.assertEqual(host_github.read_bounded(FakeResponse(b"abc"), limit=3), b"abc")
        with self.assertRaisesRegex(host_github.Blocked, "exceeds limit"):
            host_github.read_bounded(FakeResponse(b"abcd"), limit=3)

    def test_missing_token_blocks_provider_construction(self):
        with self.assertRaises(host_github.Blocked):
            host_github.GitHub(REPO, "")


class EnvironmentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.event_path = Path(directory.name) / "event.json"

    def environment(self, event, name="pull_request_target", sha_value=BASE):
        self.event_path.write_text(json.dumps(event), encoding="utf-8")
        values = {
            "GITHUB_SHA": sha_value, "GITHUB_RUN_ID": str(RUN), "GITHUB_RUN_ATTEMPT": str(ATTEMPT),
            "GITHUB_EVENT_NAME": name, "GITHUB_EVENT_PATH": str(self.event_path),
        }
        with mock.patch.dict(os.environ, values):
            return host_github.environment()

    def test_parses_pull_request_target_event(self):
        self.assertEqual(self.environment({"number": NUMBER}), (BASE, RUN, ATTEMPT, NUMBER))

    def test_parses_workflow_dispatch_event(self):
        event = {"inputs": {"pull_request": str(NUMBER)}}
        self.assertEqual(self.environment(event, name="workflow_dispatch"), (BASE, RUN, ATTEMPT, NUMBER))
        self.assertEqual(self.environment({"inputs": {"pull_request": NUMBER}}, name="workflow_dispatch"),
                         (BASE, RUN, ATTEMPT, NUMBER))

    def test_rejects_malformed_pr_numbers(self):
        for raw in ("0", "-3", "1.5", "seven", "", "12345678901", " 7", None):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(host_github.Blocked, "invalid pull request number"):
                    self.environment({"number": raw})
        with self.assertRaisesRegex(host_github.Blocked, "invalid pull request number"):
            self.environment({"inputs": {"pull_request": "0"}}, name="workflow_dispatch")

    def test_rejects_invalid_workflow_sha(self):
        with self.assertRaisesRegex(host_github.Blocked, "invalid full commit SHA"):
            self.environment({"number": NUMBER}, sha_value="xyz")


class FetchMergeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source, self.shas = make_merge_source(self.root)
        self.identity = {
            "repository": REPO, "candidate": self.shas["candidate"], "tree": self.shas["tree"],
            "base": self.shas["base"], "head": self.shas["head"],
        }
        self.bare = self.root / "bare"
        self.bare.mkdir()

    def fetch(self, identity, calls=None):
        with mock.patch.object(host_runner, "git", offline_git(self.source, calls)):
            host_runner.fetch_merge(self.bare, identity, NUMBER, "offline-token")

    def test_accepts_matching_merge_identity(self):
        calls = []
        self.fetch(self.identity, calls)
        fetched = run_git(self.bare, "rev-parse", "FETCH_HEAD").decode().strip()
        self.assertEqual(fetched, self.shas["candidate"])
        fetch_args, fetch_env = next(item for item in calls if item[0][0] == "fetch")
        self.assertIn("--no-recurse-submodules", fetch_args)
        self.assertIn("--no-tags", fetch_args)
        self.assertIn(f"refs/pull/{NUMBER}/merge", fetch_args)
        self.assertEqual(fetch_env["GIT_TERMINAL_PROMPT"], "0")

    def test_rejects_candidate_sha_drift(self):
        with self.assertRaisesRegex(host_github.Blocked, "differs from provider merge identity"):
            self.fetch(self.identity | {"candidate": self.shas["head"]})

    def test_rejects_tree_drift(self):
        base_tree = run_git(self.source, "rev-parse", self.shas["base"] + "^{tree}").decode().strip()
        with self.assertRaisesRegex(host_github.Blocked, "differs from provider merge identity"):
            self.fetch(self.identity | {"tree": base_tree})

    def test_rejects_reordered_parents(self):
        reversed_merge = run_git(
            self.source, "commit-tree", self.shas["tree"],
            "-p", self.shas["head"], "-p", self.shas["base"], "-m", "reordered",
        ).decode().strip()
        run_git(self.source, "update-ref", f"refs/pull/{NUMBER}/merge", reversed_merge)
        with self.assertRaisesRegex(host_github.Blocked, "differs from provider merge identity"):
            self.fetch(self.identity)

    def test_rejects_single_parent_merge(self):
        single = run_git(
            self.source, "commit-tree", self.shas["tree"], "-p", self.shas["base"], "-m", "single",
        ).decode().strip()
        run_git(self.source, "update-ref", f"refs/pull/{NUMBER}/merge", single)
        with self.assertRaisesRegex(host_github.Blocked, "differs from provider merge identity"):
            self.fetch(self.identity)


class CandidateSnapshotTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.destination = self.root / "snapshot"
        self.destination.mkdir()

    def snapshot(self, repo):
        host_runner.candidate_snapshot(repo, self.destination, "HEAD")

    def test_writes_regular_and_executable_blobs(self):
        repo = make_repo(self.root / "repo")
        (repo / "base.txt").write_bytes(b"base\n")
        nested = repo / "nested"
        nested.mkdir()
        (nested / "deep.txt").write_bytes(b"deep\n")
        script = repo / "run.sh"
        script.write_bytes(b"#!/bin/sh\n")
        script.chmod(0o755)
        commit_files(repo, "files")
        self.snapshot(repo)
        self.assertEqual((self.destination / "base.txt").read_bytes(), b"base\n")
        self.assertEqual((self.destination / "nested" / "deep.txt").read_bytes(), b"deep\n")
        self.assertEqual((self.destination / "run.sh").read_bytes(), b"#!/bin/sh\n")

    def test_rejects_symlink_mode(self):
        repo = make_repo(self.root / "repo")
        (repo / "base.txt").write_bytes(b"base\n")
        commit_files(repo, "base")
        os.symlink("base.txt", repo / "link.txt")
        commit_files(repo, "symlink")
        with self.assertRaisesRegex(host_github.Blocked, "unsupported or oversized"):
            self.snapshot(repo)

    def test_rejects_gitlink_mode(self):
        repo = make_repo(self.root / "repo")
        (repo / "base.txt").write_bytes(b"base\n")
        head = commit_files(repo, "base")
        run_git(repo, "update-index", "--add", "--cacheinfo", f"160000,{head},vendor/sub")
        run_git(repo, "commit", "-qm", "gitlink")
        with self.assertRaisesRegex(host_github.Blocked, "unsupported or oversized"):
            self.snapshot(repo)

    def test_rejects_oversized_blob(self):
        repo = make_repo(self.root / "repo")
        (repo / "big.bin").write_bytes(b"x" * (host_runner.MAX_BLOB + 1))
        commit_files(repo, "big")
        with self.assertRaisesRegex(host_github.Blocked, "unsupported or oversized"):
            self.snapshot(repo)

    def test_rejects_unsafe_real_paths(self):
        repo = make_repo(self.root / "repo")
        for name in ("back\\slash.txt", "colon:name.txt", "comma,name.txt", "ctrl\x01char.txt"):
            (repo / name).write_bytes(b"x")
        commit_files(repo, "unsafe")
        with self.assertRaisesRegex(host_github.Blocked, "unsafe path"):
            self.snapshot(repo)

    def test_rejects_unsafe_synthetic_paths(self):
        for path in ("../evil.txt", ".git/config", "/etc/passwd", "a/../b.txt", "a//b.txt", "./a.txt"):
            with self.subTest(path=path):
                listing = tree_entry(path)
                with mock.patch.object(host_runner, "git", return_value=listing):
                    with self.assertRaisesRegex(host_github.Blocked, "unsafe path"):
                        host_runner.candidate_snapshot(self.root, self.destination, "HEAD")

    def test_rejects_oversized_listing(self):
        listing = b"x" * (host_runner.MAX_TREE + 1)
        with mock.patch.object(host_runner, "git", return_value=listing):
            with self.assertRaisesRegex(host_github.Blocked, "listing exceeds size limit"):
                host_runner.candidate_snapshot(self.root, self.destination, "HEAD")

    def test_rejects_total_tree_budget_and_entry_count(self):
        oversized = b"".join(tree_entry(f"part{index:03d}.bin", size=host_runner.MAX_BLOB)
                             for index in range(host_runner.MAX_TREE // host_runner.MAX_BLOB + 1))
        with mock.patch.object(host_runner, "git", return_value=oversized):
            with self.assertRaisesRegex(host_github.Blocked, "tree exceeds size limits"):
                host_runner.candidate_snapshot(self.root, self.destination, "HEAD")
        many = b"".join(tree_entry(f"f{index:05d}.txt") for index in range(4002))
        with mock.patch.object(host_runner, "git", return_value=many):
            with self.assertRaisesRegex(host_github.Blocked, "tree exceeds size limits"):
                host_runner.candidate_snapshot(self.root, self.destination, "HEAD")


class ScopeStatusTests(unittest.TestCase):
    def setUp(self):
        self.settings = host_runner.config()
        self.allowed = {str(Path(self.settings["feature_dir"]) / name) for name in host_runner.INPUTS.values()}
        self.allowed.update(str(Path(self.settings["module"]) / name)
                            for name in ("main.go", "label.txt", "gen/label_gen.go"))

    def test_passes_only_within_the_allowed_set(self):
        self.assertEqual(host_runner.scope_status(set(self.allowed), self.settings), "pass")
        self.assertEqual(host_runner.scope_status(set(), self.settings), "pass")
        self.assertEqual(host_runner.scope_status({str(Path(self.settings["module"]) / "main.go")}, self.settings), "pass")

    def test_fails_any_out_of_scope_path(self):
        extras = [
            "README.md",
            str(Path(self.settings["module"]) / "main_test.go"),
            str(Path(self.settings["module"]) / "go.mod"),
            ".github/workflows/verification-gate.yml",
            "tools/sdlc/host/runner.py",
            str(Path(self.settings["feature_dir"]) / "extra.md"),
            "../escape.md",
        ]
        for extra in extras:
            with self.subTest(extra=extra):
                changes = set(self.allowed) | {extra}
                self.assertEqual(host_runner.scope_status(changes, self.settings), "fail")


class PipeStream:
    def __init__(self, fd):
        self.fd = fd

    def fileno(self):
        return self.fd


class FakeProcess:
    """Popen stand-in whose stdout is a pipe fed by a writer thread, so no docker is needed."""

    def __init__(self, output, exit_code, wait_error=None):
        self.exit_code = exit_code
        self.wait_error = wait_error
        self.killed = False
        read_fd, self.write_fd = os.pipe()
        self.stdout = PipeStream(read_fd)
        self.thread = threading.Thread(target=self._feed, args=(output,), daemon=True)
        self.thread.start()

    def _feed(self, output):
        view = memoryview(output)
        try:
            while view:
                view = view[os.write(self.write_fd, view):]
        except OSError:
            pass
        finally:
            os.close(self.write_fd)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        os.close(self.stdout.fd)
        self.thread.join(timeout=5)
        return False

    def wait(self, timeout=None):
        if self.wait_error is not None:
            raise self.wait_error
        return self.exit_code

    def poll(self):
        return self.exit_code

    def kill(self):
        self.killed = True


class SandboxRunTests(unittest.TestCase):
    def setUp(self):
        self.settings = host_runner.config()
        self.source = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.source)
        self.sandbox = host_runner.Sandbox(self.settings, self.source)

    def run_sandbox(self, process, monotonic=None):
        with contextlib.ExitStack() as stack:
            popen = stack.enter_context(
                mock.patch.object(host_runner.subprocess, "Popen", return_value=process))
            docker_rm = stack.enter_context(mock.patch.object(host_runner.subprocess, "run"))
            if monotonic is not None:
                stack.enter_context(mock.patch.object(host_runner.time, "monotonic", side_effect=monotonic))
            status, output = self.sandbox.run("/source", "go", "test", "./...")
        return status, output, popen, docker_rm

    def test_constructs_a_locked_down_docker_command(self):
        process = FakeProcess(b"ok", 0)
        secrets_env = {"GH_TOKEN": "secret", "GITHUB_TOKEN": "secret", "ACTIONS_RUNTIME_TOKEN": "secret"}
        with mock.patch.dict(os.environ, secrets_env):
            status, output, popen, _ = self.run_sandbox(process)
        self.assertEqual((status, output), ("pass", b"ok"))
        args = popen.call_args.args[0]
        env = popen.call_args.kwargs["env"]
        self.assertEqual(args[:3], ["docker", "run", "--rm"])
        for flag in ("--pull=never", "--network=none", "--read-only", "--cap-drop=ALL",
                     "--security-opt=no-new-privileges", "--user=65534:65534", "--ipc=none",
                     "--pids-limit=128", "--memory=2g", "--log-driver=none", "--env=HOME=/tmp"):
            self.assertIn(flag, args)
        mounts = [args[index + 1] for index, value in enumerate(args) if value == "--mount"]
        self.assertEqual(sorted(mounts), sorted([
            f"type=bind,source={self.source},target=/source,readonly",
            f"type=bind,source={host_runner.PILOT},target=/oracle,readonly",
            f"type=bind,source={host_runner.GUARDRAILS},target=/guardrails,readonly",
        ]))
        self.assertEqual(args[args.index("--workdir") + 1], "/source")
        self.assertEqual(args[-4:], [self.settings["image"], "go", "test", "./..."])
        self.assertLessEqual(set(env), {"PATH", "HOME", "DOCKER_HOST"})
        for key in secrets_env:
            self.assertNotIn(key, env)
        self.assertEqual(env["PATH"], os.environ["PATH"])

    def test_exit_classification(self):
        cases = [(0, "pass"), (1, "fail"), (2, "fail"), (125, "error"), (126, "error"),
                 (127, "error"), (-9, "error")]
        for exit_code, expected in cases:
            with self.subTest(exit_code=exit_code):
                status, output, _, _ = self.run_sandbox(FakeProcess(b"ok", exit_code))
                self.assertEqual(status, expected)
                self.assertEqual(output, b"ok" if expected in ("pass", "fail") else b"")

    def test_oversized_output_is_an_error(self):
        status, output, _, _ = self.run_sandbox(FakeProcess(b"x" * (host_runner.MAX_BLOB + 1), 0))
        self.assertEqual((status, output), ("error", b""))

    def test_deadline_expiry_is_a_timeout_and_cleans_up(self):
        process = FakeProcess(b"", None)
        status, output, popen, docker_rm = self.run_sandbox(process, monotonic=[0.0, 200.0])
        self.assertEqual((status, output), ("timeout", b""))
        self.assertTrue(process.killed)
        name = popen.call_args.args[0][popen.call_args.args[0].index("--name") + 1]
        docker_rm.assert_called_once()
        self.assertEqual(docker_rm.call_args.args[0], ["docker", "rm", "-f", name])

    def test_wait_timeout_is_a_timeout(self):
        process = FakeProcess(b"", 0, wait_error=subprocess.TimeoutExpired("docker", 1))
        status, output, _, _ = self.run_sandbox(process)
        self.assertEqual((status, output), ("timeout", b""))


class StubSandbox:
    def __init__(self, behavior_correct=True, behavior_status="pass", overrides=None):
        self.behavior_correct = behavior_correct
        self.behavior_status = behavior_status
        self.overrides = {} if overrides is None else overrides
        self.calls = []

    def run(self, workdir, *command):
        self.calls.append((workdir, command))
        if workdir == "/oracle/behavior":
            samples = command[3:]
            expected = json.dumps([[sample, "bolt", "bolt"] for sample in samples],
                                  separators=(",", ":")).encode() + b"\n"
            output = expected if self.behavior_correct else expected.replace(b'"bolt"', b'"nut"')
            return self.behavior_status, output
        if command[0] == "python3":
            return self.overrides.get(("guard", command[-1]), "pass"), b""
        if command[:2] == ("go", "test"):
            return self.overrides.get("go.race", "pass"), b""
        if command[:2] == ("go", "vet"):
            return self.overrides.get("go.lint", "pass"), b""
        raise AssertionError(f"unexpected sandbox command: {command}")


class ExecuteTests(unittest.TestCase):
    def setUp(self):
        self.settings = host_runner.config()
        self.changes = {str(Path(self.settings["feature_dir"]) / "spec.md"),
                        str(Path(self.settings["module"]) / "main.go")}

    def execute(self, sandbox, changes=None):
        return host_runner.execute(sandbox, self.changes if changes is None else changes, self.settings)

    def test_all_pass_maps_registry_discovery_labels(self):
        results = self.execute(StubSandbox())
        expected = [{"id": check, "status": "pass", "discovered": [oracle]}
                    for check, oracle in self.settings["checks"].items()]
        self.assertEqual(results, expected)

    def test_zero_exit_with_wrong_bytes_fails_the_behavior_oracle(self):
        results = {item["id"]: item for item in self.execute(StubSandbox(behavior_correct=False))}
        self.assertEqual(results["pilot.lifecycle"]["status"], "fail")
        self.assertEqual(results["pilot.lifecycle"]["discovered"], [])
        self.assertEqual(results["go.race"]["status"], "pass")

    def test_behavior_exit_status_maps_through(self):
        for status in ("fail", "error", "timeout"):
            with self.subTest(status=status):
                results = {item["id"]: item for item in self.execute(StubSandbox(behavior_status=status))}
                self.assertEqual(results["pilot.lifecycle"]["status"], status)
                self.assertEqual(results["pilot.lifecycle"]["discovered"], [])

    def test_guard_and_go_statuses_map_through_result(self):
        overrides = {("guard", "gen"): "fail", ("guard", "go"): "error",
                     "go.race": "timeout", "go.lint": "fail"}
        results = {item["id"]: item for item in self.execute(StubSandbox(overrides=overrides))}
        self.assertEqual(results["gen.reproduce"]["status"], "fail")
        self.assertEqual(results["go.guardrails"]["status"], "error")
        self.assertEqual(results["go.race"]["status"], "timeout")
        self.assertEqual(results["go.lint"]["status"], "fail")
        for item in results.values():
            if item["status"] != "pass":
                self.assertEqual(item["discovered"], [])

    def test_out_of_scope_changes_fail_scope_review(self):
        results = {item["id"]: item for item in self.execute(StubSandbox(), changes={"README.md"})}
        self.assertEqual(results["scope.review"]["status"], "fail")
        self.assertEqual(results["pilot.lifecycle"]["status"], "pass")

    def test_commands_run_in_the_protected_workdirs(self):
        sandbox = StubSandbox()
        self.execute(sandbox)
        guard_calls = [(workdir, command) for workdir, command in sandbox.calls if command[0] == "python3"]
        self.assertEqual([command[-1] for _, command in guard_calls], ["gen", "go"])
        for workdir, command in guard_calls:
            self.assertEqual(workdir, "/source")
            self.assertEqual(command[:6], ("python3", "/guardrails/check.py", "tree", "--root", "/source", "--policy"))
        module_dir = "/source/" + self.settings["module"]
        self.assertIn((module_dir, ("go", "test", "-race", "-count=1", "./...")), sandbox.calls)
        self.assertIn((module_dir, ("go", "vet", "./...")), sandbox.calls)
        behavior = [(workdir, command) for workdir, command in sandbox.calls if workdir == "/oracle/behavior"]
        self.assertEqual(len(behavior), 1)
        samples = behavior[0][1][3:]
        self.assertEqual(len(samples), 4)
        self.assertIn("", samples)
        self.assertIn("two words", samples)

    def test_result_attaches_discovery_only_on_pass(self):
        self.assertEqual(host_runner.result("go.race", "go-race-oracle", "pass"),
                         {"id": "go.race", "status": "pass", "discovered": ["go-race-oracle"]})
        for status in ("fail", "skipped", "error", "timeout", "unavailable"):
            self.assertEqual(host_runner.result("go.race", "go-race-oracle", status)["discovered"], [])


class ProtectedIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.settings = host_runner.config()
        cls.data = pilot_packet()
        cls.stack = contextlib.ExitStack()
        cls.addClassCleanup(cls.stack.close)
        cls.root = cls.stack.enter_context(pinned_fixture_tree())

    def protected_identity(self, data=None, current=None):
        return host_runner.protected_identity(
            merge_identity_value() if current is None else current,
            self.settings, self.data if data is None else data)

    def test_binds_registry_policy_fixtures_and_inputs(self):
        identity = self.protected_identity()
        expected = merge_identity_value() | {
            "feature": self.settings["feature"],
            "runner": self.settings["runner"],
            "registry": host_github.digest(host_runner.REGISTRY.read_bytes()),
            "policy": host_github.digest(host_runner.CONFIG.read_bytes() + b"\0" + host_runner.POLICY.read_bytes()),
            "fixtures": host_runner.digest_tree(
                [self.root / "pilot", self.root / "guardrails", self.root / self.settings["module"]]),
            "inputs": input_digests(self.data),
        }
        self.assertEqual(identity, expected)

    def test_input_byte_change_alters_the_digest(self):
        original = self.protected_identity()
        changed = self.protected_identity(data=self.data | {"spec": self.data["spec"] + b"\n"})
        self.assertNotEqual(changed["inputs"]["spec"], original["inputs"]["spec"])
        for kind in ("plan", "tasks", "contract", "design"):
            self.assertEqual(changed["inputs"][kind], original["inputs"][kind])

    def test_registry_policy_and_fixture_changes_alter_the_digest(self):
        original = self.protected_identity()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry = root / "registry.json"
            registry.write_bytes(host_runner.REGISTRY.read_bytes() + b"\n")
            config = root / "host.json"
            config.write_bytes(host_runner.CONFIG.read_bytes() + b"\n")
            with mock.patch.object(host_runner, "REGISTRY", registry):
                self.assertNotEqual(self.protected_identity()["registry"], original["registry"])
            with mock.patch.object(host_runner, "CONFIG", config):
                self.assertNotEqual(self.protected_identity()["policy"], original["policy"])
        pilot = self.root / "alt-pilot"
        pilot.mkdir()
        (pilot / "extra.txt").write_bytes(b"changed fixture")
        self.addCleanup(shutil.rmtree, pilot)
        with mock.patch.object(host_runner, "PILOT", pilot):
            self.assertNotEqual(self.protected_identity()["fixtures"], original["fixtures"])

    def test_digest_tree_binds_paths_and_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tree = root / "tree"
            tree.mkdir()
            (tree / "a.txt").write_bytes(b"one")
            with mock.patch.object(host_runner, "ROOT", root):
                baseline = host_runner.digest_tree([tree])
                (tree / "a.txt").write_bytes(b"two")
                self.assertNotEqual(host_runner.digest_tree([tree]), baseline)
                (tree / "a.txt").write_bytes(b"one")
                (tree / "b.txt").write_bytes(b"extra")
                self.assertNotEqual(host_runner.digest_tree([tree]), baseline)
                (tree / "b.txt").unlink()
                (tree / "renamed.txt").write_bytes(b"one")
                (tree / "a.txt").unlink()
                self.assertNotEqual(host_runner.digest_tree([tree]), baseline)

    def test_digest_tree_excludes_pycache_and_is_order_independent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tree = root / "tree"
            tree.mkdir()
            (tree / "a.txt").write_bytes(b"one")
            (tree / "b.txt").write_bytes(b"two")
            with mock.patch.object(host_runner, "ROOT", root):
                baseline = host_runner.digest_tree([tree])
                (tree / "a.txt").unlink()
                (tree / "b.txt").unlink()
                (tree / "b.txt").write_bytes(b"two")
                (tree / "a.txt").write_bytes(b"one")
                self.assertEqual(host_runner.digest_tree([tree]), baseline)
                cache = tree / "__pycache__"
                cache.mkdir()
                (cache / "a.cpython-310.pyc").write_bytes(b"compiled")
                self.assertEqual(host_runner.digest_tree([tree]), baseline)


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.settings = host_runner.config()
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(pinned_fixture_tree())
        self.raw = runner_evidence(self.settings, pilot_packet(), merge_identity_value())
        self.raw_bytes = json.dumps(self.raw, sort_keys=True).encode()
        self.archive = evidence_zip(self.raw_bytes)
        self.routes, self.page_routes = artifact_routes(FakeProvider(), self.archive)
        self.provider = FakeProvider(self.routes, self.page_routes)

    def artifact(self):
        return host_publish.artifact(self.provider, BASE, RUN, ATTEMPT, ARTIFACT_ID,
                                     host_github.digest(self.archive))

    def test_accepts_the_valid_provenance_chain(self):
        self.assertEqual(self.artifact(), self.raw)
        zip_calls = [call for call in self.provider.calls
                     if call[0] == "request" and call[1].endswith("/zip")]
        self.assertEqual(len(zip_calls), 1)
        self.assertTrue(zip_calls[0][3])

    def test_rejects_wrong_run_metadata(self):
        path = f"/actions/runs/{RUN}/attempts/{ATTEMPT}"
        controls = [
            {"id": RUN + 1}, {"run_attempt": ATTEMPT + 1},
            {"repository": {"full_name": "elsewhere/kit"}}, {"head_sha": "f" * 40},
            {"path": ".github/workflows/other.yml@refs/heads/main"}, {"event": "push"},
        ]
        for change in controls:
            with self.subTest(change=change):
                self.provider.routes[path] = self.routes[path] | change
                with self.assertRaisesRegex(host_github.Blocked, "not a current protected workflow attempt"):
                    self.artifact()

    def test_rejects_wrong_producer_job(self):
        path = f"/actions/runs/{RUN}/attempts/{ATTEMPT}/jobs"
        variants = [
            {"jobs": []},
            {"jobs": [{"name": "Protected sandbox runner", "conclusion": "success"},
                      {"name": "Protected sandbox runner", "conclusion": "success"}]},
            {"jobs": [{"name": "Protected sandbox runner", "conclusion": "failure"}]},
            {"jobs": [{"name": "Untrusted runner", "conclusion": "success"}]},
        ]
        for jobs in variants:
            with self.subTest(jobs=jobs):
                self.provider.page_routes[path] = jobs
                with self.assertRaisesRegex(host_github.Blocked, "runner job did not succeed"):
                    self.artifact()

    def test_rejects_wrong_artifact_binding(self):
        path = f"/actions/runs/{RUN}/artifacts"
        variants = [
            {"artifacts": []},
            {"artifacts": [{"name": f"verification-runner-{ATTEMPT}", "id": ARTIFACT_ID},
                           {"name": f"verification-runner-{ATTEMPT}", "id": ARTIFACT_ID + 1}]},
            {"artifacts": [{"name": f"verification-runner-{ATTEMPT}", "id": ARTIFACT_ID + 1}]},
            {"artifacts": [{"name": "verification-runner-99", "id": ARTIFACT_ID}]},
        ]
        for artifacts in variants:
            with self.subTest(artifacts=artifacts):
                self.provider.page_routes[path] = artifacts
                with self.assertRaisesRegex(host_github.Blocked, "does not belong to protected run attempt"):
                    self.artifact()

    def test_rejects_wrong_artifact_metadata(self):
        path = f"/actions/artifacts/{ARTIFACT_ID}"
        controls = [
            {"id": ARTIFACT_ID + 1}, {"expired": True},
            {"workflow_run": {"id": RUN + 1, "head_sha": BASE}},
            {"workflow_run": {"id": RUN, "head_sha": "f" * 40}},
            {"digest": "sha256:" + "0" * 64},
        ]
        for change in controls:
            with self.subTest(change=change):
                self.provider.routes[path] = self.routes[path] | change
                with self.assertRaisesRegex(host_github.Blocked, "metadata does not bind"):
                    self.artifact()

    def test_rejects_zip_byte_digest_mismatch(self):
        self.provider.routes[self.provider.prefix + f"/actions/artifacts/{ARTIFACT_ID}/zip"] = self.archive + b"x"
        with self.assertRaisesRegex(host_github.Blocked, "ZIP digest does not match"):
            self.artifact()

    def test_rejects_unexpected_archive_members(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(host_publish.RAW_NAME, self.raw_bytes)
            archive.writestr("extra.txt", b"smuggled")
        two_members = buffer.getvalue()
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("wrong-name.json", self.raw_bytes)
        wrong_name = buffer.getvalue()
        oversized = evidence_zip(b"x" * (8 * host_runner.MAX_BLOB + 1))
        for archive in (two_members, wrong_name, oversized):
            with self.subTest(size=len(archive)):
                provider = FakeProvider(*artifact_routes(FakeProvider(), archive))
                with self.assertRaisesRegex(host_github.Blocked, "unexpected archive members"):
                    host_publish.artifact(provider, BASE, RUN, ATTEMPT, ARTIFACT_ID, host_github.digest(archive))


class PhaseEventsTests(unittest.TestCase):
    def setUp(self):
        self.settings = host_runner.config()
        self.events = fixture_events(input_digests(pilot_packet()), HEAD)
        self.record_data = json.dumps(approval_record(self.events)).encode()
        self.provider = FakeProvider(phase_events_routes(FakeProvider(), self.record_data))
        self.provider.protection = mock.Mock()

    def phase_events(self):
        return host_publish.phase_events(self.provider, NUMBER, self.settings)

    def test_accepts_valid_record_from_the_protected_branch(self):
        revision, record_digest, events = self.phase_events()
        self.assertEqual(revision, APPROVAL_REVISION)
        self.assertEqual(record_digest, host_github.digest(self.record_data))
        self.assertEqual(events, self.events)
        self.provider.protection.assert_called_once_with(self.settings["approval_branch"])

    def contents_route(self):
        return f"/contents/.verification/approvals/{NUMBER}.json?ref={APPROVAL_REVISION}"

    def test_rejects_missing_or_oversized_record(self):
        for change in ({"type": "dir"}, {"encoding": "none"}, {"size": host_runner.MAX_BLOB + 1}):
            with self.subTest(change=change):
                self.provider.routes[self.contents_route()] = \
                    phase_events_routes(FakeProvider(), self.record_data)[self.contents_route()] | change
                with self.assertRaisesRegex(host_github.Blocked, "missing or oversized"):
                    self.phase_events()

    def test_rejects_size_mismatch(self):
        route = self.contents_route()
        self.provider.routes[route] = self.provider.routes[route] | {"size": len(self.record_data) + 1}
        with self.assertRaisesRegex(host_github.Blocked, "invalid size"):
            self.phase_events()

    def test_rejects_invalid_base64(self):
        route = self.contents_route()
        self.provider.routes[route] = self.provider.routes[route] | {"content": "!!!not-base64!!!"}
        with self.assertRaises(ValueError):
            self.phase_events()

    def test_rejects_wrong_schema_keys(self):
        variants = [
            approval_record(self.events) | {"extra": True},
            {key: value for key, value in approval_record(self.events).items() if key != "events"},
            approval_record(self.events) | {"schema_version": 2},
            [approval_record(self.events)],
        ]
        for record in variants:
            with self.subTest(record=record):
                data = json.dumps(record).encode()
                provider = FakeProvider(phase_events_routes(FakeProvider(), data))
                provider.protection = mock.Mock()
                with self.assertRaisesRegex(host_github.Blocked, "does not bind this pull request"):
                    host_publish.phase_events(provider, NUMBER, self.settings)

    def test_rejects_wrong_pull_request_or_repository_binding(self):
        for record in (approval_record(self.events, number=NUMBER + 1),
                       approval_record(self.events, repository="elsewhere/kit")):
            with self.subTest(record=record):
                data = json.dumps(record).encode()
                provider = FakeProvider(phase_events_routes(FakeProvider(), data))
                provider.protection = mock.Mock()
                with self.assertRaisesRegex(host_github.Blocked, "does not bind this pull request"):
                    host_publish.phase_events(provider, NUMBER, self.settings)


class GateResultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.settings = host_runner.config()
        cls.data = pilot_packet()
        cls.current = merge_identity_value()
        cls.events = fixture_events(input_digests(cls.data), HEAD)

    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(pinned_fixture_tree())
        self.raw = runner_evidence(self.settings, self.data, self.current)

    def gate(self, raw=None, events=None, current=None):
        return host_publish.gate_result(
            self.raw if raw is None else raw, self.current if current is None else current,
            self.settings, RUN, ATTEMPT, NUMBER, ARTIFACT_ID,
            self.events if events is None else events, IMPLEMENTER)

    def test_pass_with_hosted_authority(self):
        report = self.gate()
        self.assertEqual(report["decision"], "PASS", report)
        self.assertEqual(report["authority"], "hosted")
        self.assertEqual(report["phase"], "review")
        self.assertEqual(len(report["checks"]), 6)
        self.assertTrue(report["trace"])
        self.assertEqual(report["trace"][0]["results"][0]["artifact_id"], str(ARTIFACT_ID))
        self.assertEqual(report["trace"][0]["results"][0]["run_id"], str(RUN))

    def test_rejects_invalid_envelope(self):
        variants = [
            [],
            self.raw | {"extra": True},
            {key: value for key, value in self.raw.items() if key != "results"},
            self.raw | {"schema_version": 2},
            self.raw | {"attempt": ATTEMPT + 1},
            self.raw | {"pull_request": NUMBER + 1},
            self.raw | {"inputs": {"spec": self.raw["inputs"]["spec"]}},
        ]
        for raw in variants:
            with self.subTest(keys=sorted(raw) if isinstance(raw, dict) else raw):
                with self.assertRaisesRegex(host_github.Blocked, "envelope is invalid"):
                    self.gate(raw=raw)

    def test_rejects_oversized_inputs(self):
        raw = deepcopy(self.raw)
        raw["inputs"]["spec"] = base64.b64encode(b"x" * (host_runner.MAX_BLOB + 1)).decode()
        with self.assertRaisesRegex(host_github.Blocked, "bounded design bytes"):
            self.gate(raw=raw)

    def test_rejects_plan_design_mismatch(self):
        raw = deepcopy(self.raw)
        raw["inputs"]["design"] = base64.b64encode(self.data["plan"] + b"\n").decode()
        with self.assertRaisesRegex(host_github.Blocked, "bounded design bytes"):
            self.gate(raw=raw)

    def test_rejects_identity_mismatch(self):
        for field, value in (("head", "f" * 40), ("base", "f" * 40), ("candidate", "f" * 40),
                             ("tree", "f" * 40), ("workflow", "f" * 40), ("run_id", "999"),
                             ("policy", "sha256:" + "0" * 64), ("registry", "sha256:" + "0" * 64),
                             ("fixtures", "sha256:" + "0" * 64), ("runner", "other-runner")):
            with self.subTest(field=field):
                raw = deepcopy(self.raw)
                raw["identity"][field] = value
                with self.assertRaisesRegex(host_github.Blocked, "does not bind current revisions"):
                    self.gate(raw=raw)
        raw = deepcopy(self.raw)
        raw["identity"]["inputs"]["spec"] = "sha256:" + "0" * 64
        with self.assertRaisesRegex(host_github.Blocked, "does not bind current revisions"):
            self.gate(raw=raw)

    def test_failed_check_yields_fail_decision(self):
        raw = deepcopy(self.raw)
        for item in raw["results"]:
            if item["id"] == "pilot.lifecycle":
                item["status"] = "fail"
                item["discovered"] = []
        report = self.gate(raw=raw)
        self.assertEqual(report["decision"], "FAIL")
        self.assertIn("pilot.lifecycle", report["reason"])

    def test_wrong_feature_events_block(self):
        events = fixture_events(input_digests(self.data), HEAD, feature="OTHER-1")
        report = self.gate(events=events)
        self.assertEqual(report["decision"], "BLOCKED")
        self.assertIn("different repository or feature", report["reason"])

    def test_missing_implementation_approval_blocks(self):
        events = [event for event in self.events if event["id"] != "event-6"]
        report = self.gate(events=events)
        self.assertEqual(report["decision"], "BLOCKED")
        self.assertIn("implementation approval is required", report["reason"])

    def test_hosted_pr_phase_requires_two_current_reviews_including_owner(self):
        with tempfile.TemporaryDirectory() as directory:
            feature = Path(directory)
            for kind, filename in host_runner.INPUTS.items():
                (feature / filename).write_bytes(self.data[kind])
            contract = load_contract(feature, host_runner.REGISTRY)
        identity = self.raw["identity"] | {"artifact_id": str(ARTIFACT_ID)}
        events = self.events + [
            {"id": "event-9", "kind": "phase", "repository": REPO, "feature": "PILOT-1",
             "actor": IMPLEMENTER, "role": "implementer", "timestamp": "2026-11-30T06:00:00Z",
             "revision": HEAD, "target": "review"},
            {"id": "event-10", "kind": "phase", "repository": REPO, "feature": "PILOT-1",
             "actor": IMPLEMENTER, "role": "implementer", "timestamp": "2026-11-30T06:00:00Z",
             "revision": HEAD, "target": "pr"},
        ]
        context = {
            "schema_version": 1, "identity": identity, "profile": self.settings["profile"],
            "minimum_risk": self.settings["minimum_risk"], "events": events,
            "implementer": IMPLEMENTER, "approvers": [OWNER, "human-user"], "owners": [OWNER],
        }
        evidence = {"schema_version": 1, "identity": identity, "results": self.raw["results"]}
        reviews = [
            {"id": "provider-1", "actor": OWNER, "revision": HEAD, "decision": "approved"},
            {"id": "provider-2", "actor": "human-user", "revision": HEAD, "decision": "approved"},
        ]
        context["reviews"] = reviews
        report = evaluate_gate(contract, context, evidence, hosted=True)
        self.assertEqual(report["decision"], "PASS", report)
        self.assertEqual(report["phase"], "pr")
        self.assertEqual(report["authority"], "hosted")
        context["reviews"] = [reviews[0]]
        self.assertEqual(evaluate_gate(contract, context, evidence, hosted=True)["decision"], "REVIEW")
        context["reviews"] = [reviews[0], reviews[1] | {"revision": "f" * 40}]
        self.assertEqual(evaluate_gate(contract, context, evidence, hosted=True)["decision"], "REVIEW")
        context["reviews"] = [reviews[0], reviews[1] | {"actor": IMPLEMENTER}]
        self.assertEqual(evaluate_gate(contract, context, evidence, hosted=True)["decision"], "BLOCKED")
        context["reviews"] = [reviews[0], reviews[1] | {"decision": "changes_requested"}]
        self.assertEqual(evaluate_gate(contract, context, evidence, hosted=True)["decision"], "REVIEW")


class MainTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(pinned_fixture_tree())
        self.settings = host_runner.config()
        self.data = pilot_packet()
        self.current = merge_identity_value()
        self.pull = pull_value()
        self.events = fixture_events(input_digests(self.data), HEAD)
        self.record_data = json.dumps(approval_record(self.events)).encode()
        self.raw = runner_evidence(self.settings, self.data, self.current)
        self.archive = evidence_zip(json.dumps(self.raw, sort_keys=True).encode())
        self.review_ids = [(101, "zarqax"), (102, "human-user")]
        self.provider = FakeProvider(*artifact_routes(FakeProvider(), self.archive))
        self.provider.merge_identity = mock.Mock(return_value=(self.current, self.pull))
        self.writer = FakeProvider(phase_events_routes(FakeProvider(), self.record_data))
        self.writer.protection = mock.Mock()
        self.writer.reviewers = mock.Mock(return_value=self.review_ids)
        self.writer.check = mock.Mock(return_value=self.check_response("success"))
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.event_path = Path(directory.name) / "event.json"
        self.event_path.write_text(json.dumps({"number": NUMBER}), encoding="utf-8")
        self.environ = {
            "GITHUB_REPOSITORY": REPO, "GITHUB_SHA": BASE, "GITHUB_RUN_ID": str(RUN),
            "GITHUB_RUN_ATTEMPT": str(ATTEMPT), "GITHUB_EVENT_NAME": "pull_request_target",
            "GITHUB_EVENT_PATH": str(self.event_path), "VERIFICATION_APP_ID": str(APP_ID),
            "RUNNER_ARTIFACT_ID": str(ARTIFACT_ID),
            "RUNNER_ARTIFACT_DIGEST": host_github.digest(self.archive)[len("sha256:"):],
            "GH_TOKEN": "reader-token", "VERIFICATION_APP_TOKEN": "app-token",
        }

    def check_response(self, conclusion):
        return {"id": 555, "app": {"id": APP_ID}, "head_sha": CANDIDATE,
                "conclusion": conclusion, "name": host_github.CHECK}

    def run_main(self):
        def make_provider(repository, token):
            return self.provider if token == "reader-token" else self.writer

        with mock.patch.dict(os.environ, self.environ), \
                mock.patch.object(host_publish, "GitHub", side_effect=make_provider), \
                contextlib.redirect_stdout(io.StringIO()):
            return host_publish.main()

    def posted_report(self):
        summary = self.writer.check.call_args.args[3]
        return json.loads(summary.removeprefix("~~~json\n").removesuffix("\n~~~"))

    def test_pass_posts_success_and_binds_reviews_and_approvals(self):
        self.assertEqual(self.run_main(), 0)
        self.writer.check.assert_called_once()
        args = self.writer.check.call_args.args
        self.assertEqual(args[0], CANDIDATE)
        self.assertEqual(args[1], "success")
        self.assertIn(f"/actions/runs/{RUN}/attempts/{ATTEMPT}", args[2])
        self.assertEqual(args[4], f"{NUMBER}:{RUN}:{ATTEMPT}:{ARTIFACT_ID}")
        report = self.posted_report()
        self.assertEqual(report["decision"], "PASS")
        self.assertEqual(report["authority"], "hosted")
        self.assertEqual(report["reviews"], [list(item) for item in self.review_ids])
        self.assertEqual(report["approval_revision"], APPROVAL_REVISION)
        self.assertEqual(report["approval_digest"], host_github.digest(self.record_data))
        self.assertEqual(self.provider.merge_identity.call_count, 2)
        approval_branch = self.settings["approval_branch"]
        self.assertEqual(self.writer.protection.call_args_list, [
            mock.call(BRANCH, APP_ID), mock.call(approval_branch),
            mock.call(BRANCH, APP_ID), mock.call(approval_branch),
        ])
        self.assertEqual(self.writer.reviewers.call_count, 2)

    def test_candidate_change_between_reads_blocks(self):
        drifted = self.current | {"candidate": "f" * 40}
        self.provider.merge_identity.side_effect = [(self.current, self.pull), (drifted, self.pull)]
        with self.assertRaisesRegex(host_github.Blocked, "changed during publication"):
            self.run_main()
        self.writer.check.assert_not_called()

    def test_check_response_with_wrong_identity_blocks(self):
        variants = [
            self.check_response("success") | {"app": {"id": APP_ID + 1}},
            self.check_response("success") | {"head_sha": "f" * 40},
            self.check_response("failure"),
            self.check_response("success") | {"name": "Other Gate"},
        ]
        for response in variants:
            with self.subTest(response=response):
                self.writer.check.return_value = response
                with self.assertRaisesRegex(host_github.Blocked, "unexpected App, revision or conclusion"):
                    self.run_main()

    def test_fail_posts_failure_and_exits_one(self):
        raw = deepcopy(self.raw)
        for item in raw["results"]:
            if item["id"] == "pilot.lifecycle":
                item["status"] = "fail"
                item["discovered"] = []
        archive = evidence_zip(json.dumps(raw, sort_keys=True).encode())
        self.provider = FakeProvider(*artifact_routes(FakeProvider(), archive))
        self.provider.merge_identity = mock.Mock(return_value=(self.current, self.pull))
        self.environ["RUNNER_ARTIFACT_DIGEST"] = host_github.digest(archive)[len("sha256:"):]
        self.writer.check.return_value = self.check_response("failure")
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.writer.check.call_args.args[1], "failure")
        self.assertEqual(self.posted_report()["decision"], "FAIL")
        self.writer.reviewers.assert_not_called()

    def test_blocked_posts_failure_and_exits_one(self):
        self.environ["RUNNER_ARTIFACT_DIGEST"] = "0" * 64
        self.writer.check.return_value = self.check_response("failure")
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.writer.check.call_args.args[1], "failure")
        report = self.posted_report()
        self.assertEqual(report["decision"], "BLOCKED")
        self.assertIn("metadata", report["reason"])

    def test_review_change_during_publication_blocks(self):
        self.writer.reviewers.side_effect = [self.review_ids, self.review_ids[:1]]
        with self.assertRaisesRegex(host_github.Blocked, "reviews changed during publication"):
            self.run_main()
        self.writer.check.assert_not_called()

    def test_approval_record_change_during_publication_blocks(self):
        route = f"/contents/.verification/approvals/{NUMBER}.json?ref={APPROVAL_REVISION}"
        original = self.writer.routes[route]
        changed_record = json.dumps(approval_record(self.events[:-1])).encode()
        changed = phase_events_routes(FakeProvider(), changed_record)[route]
        responses = iter([original, changed])
        self.writer.routes[route] = lambda: next(responses)
        with self.assertRaisesRegex(host_github.Blocked, "phase decisions changed during publication"):
            self.run_main()
        self.writer.check.assert_not_called()

    def test_rejects_invalid_publisher_environment(self):
        variants = [
            {"GITHUB_REPOSITORY": "elsewhere/kit"},
            {"VERIFICATION_APP_ID": "0"},
            {"RUNNER_ARTIFACT_ID": "0"},
            {"RUNNER_ARTIFACT_DIGEST": "not-a-digest"},
        ]
        for change in variants:
            with self.subTest(change=change):
                with mock.patch.dict(os.environ, self.environ | change):
                    with self.assertRaises(host_github.Blocked):
                        host_publish.main()


if __name__ == "__main__":
    unittest.main()
