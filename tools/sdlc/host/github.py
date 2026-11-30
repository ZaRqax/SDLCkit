"""Provider reads and validation for the protected Verification Gate."""

import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

CHECK = "Verification Gate"
WORKFLOW = ".github/workflows/verification-gate.yml"
API = "https://api.github.com"
SHA = re.compile(r"[0-9a-f]{40}")
MAX_RESPONSE = 8 * 1024 * 1024


class Blocked(ValueError):
    """No authoritative decision is available."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha(value):
    if not isinstance(value, str) or not SHA.fullmatch(value):
        raise Blocked("invalid full commit SHA")
    return value


def read_bounded(response, limit=MAX_RESPONSE):
    data = response.read(limit + 1)
    if len(data) > limit:
        raise Blocked("provider response exceeds limit")
    return data


class GitHub:
    def __init__(self, repository, token):
        if not token:
            raise Blocked("GitHub provider token is unavailable")
        self.repo = repository
        self.token = token
        self.prefix = "/repos/" + repository

    def request(self, path, payload=None, redirect=False):
        request = urllib.request.Request(
            API + path,
            data=None if payload is None else json.dumps(payload).encode(),
            headers={
                "Authorization": "Bearer " + self.token,
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "sdlckit-verification-gate",
            },
        )
        try:
            with urllib.request.build_opener(NoRedirect()).open(request, timeout=30) as response:
                return json.loads(read_bounded(response))
        except urllib.error.HTTPError as error:
            if redirect and error.code == 302:
                target = error.headers.get("Location", "")
                parsed = urllib.parse.urlsplit(target)
                if parsed.scheme != "https" or not parsed.hostname or parsed.username:
                    raise Blocked("invalid artifact download redirect") from error
                # The signed download URL is its own credential. Never forward the API token.
                with urllib.request.build_opener(NoRedirect()).open(target, timeout=30) as response:
                    return read_bounded(response)
            raise Blocked(f"GitHub API request failed with HTTP {error.code}: {path}") from error

    def get(self, path):
        return self.request(self.prefix + path)

    def pages(self, path, key=None):
        for page in range(1, 11):
            data = self.get(f"{path}?per_page=100&page={page}")
            items = data if key is None else data[key]
            yield from items
            if len(items) < 100:
                return
        raise Blocked("GitHub pagination limit exceeded")

    def merge_identity(self, number, branch, workflow):
        pull = self.get(f"/pulls/{number}")
        base = sha(pull["base"]["sha"])
        head = sha(pull["head"]["sha"])
        candidate = sha(pull["merge_commit_sha"])
        if (
            pull["state"] != "open"
            or pull["draft"]
            or pull["mergeable"] is not True
            or pull["base"]["ref"] != branch
            or pull["base"]["repo"]["full_name"] != self.repo
            or self.get(f"/git/ref/heads/{branch}")["object"]["sha"] != base
            or base != workflow
        ):
            raise Blocked("pull request or protected base changed or is not mergeable")
        commit = self.get(f"/git/commits/{candidate}")
        if commit["sha"] != candidate or [p["sha"] for p in commit["parents"]] != [base, head]:
            raise Blocked("GitHub merge commit parents do not match the current pull request")
        return {
            "repository": self.repo,
            "head": head,
            "base": base,
            "candidate": candidate,
            "tree": sha(commit["tree"]["sha"]),
            "workflow": workflow,
        }, pull

    def protection(self, branch, app_id=None):
        value = self.get(f"/branches/{branch}/protection")
        reviews = value.get("required_pull_request_reviews") or {}
        status = value.get("required_status_checks") or {}
        if (
            value.get("enforce_admins", {}).get("enabled") is not True
            or value.get("allow_force_pushes", {}).get("enabled") is not False
            or value.get("allow_deletions", {}).get("enabled") is not False
            or reviews.get("required_approving_review_count", 0) < 2
            or reviews.get("require_code_owner_reviews") is not True
            or reviews.get("dismiss_stale_reviews") is not True
            or reviews.get("require_last_push_approval") is not True
            or any((reviews.get("bypass_pull_request_allowances") or {}).values())
            or (app_id is not None and (status.get("strict") is not True
                or {"context": CHECK, "app_id": app_id} not in status.get("checks", [])))
        ):
            raise Blocked("active branch protection does not require current human reviews or bind the required App")

    def reviewers(self, number, pull, owners):
        head = pull["head"]["sha"]
        author = pull["user"]["login"].casefold()
        latest = {}
        for review in self.pages(f"/pulls/{number}/reviews"):
            actor = review["user"]
            login = actor["login"].casefold()
            if actor["type"] == "User" and login != author and review["state"] in {
                "APPROVED", "CHANGES_REQUESTED", "DISMISSED"
            }:
                latest[login] = review
        approved = sorted(
            (review["id"], login) for login, review in latest.items()
            if review["state"] == "APPROVED" and review["commit_id"] == head
            and self.get(f"/collaborators/{login}/permission")["permission"] in {"admin", "maintain", "write"}
        )
        if len(approved) < 2 or not ({login for _, login in approved} & {owner.casefold() for owner in owners}):
            raise Blocked("two eligible current-head human PR reviews including the configured owner are required")
        return approved

    def check(self, sha_value, conclusion, url, summary, external_id):
        return self.request(self.prefix + "/check-runs", {
            "name": CHECK, "head_sha": sha_value, "status": "completed", "conclusion": conclusion,
            "details_url": url, "external_id": external_id,
            "output": {"title": CHECK, "summary": summary},
        })


def environment():
    workflow = sha(os.environ["GITHUB_SHA"])
    run = int(os.environ["GITHUB_RUN_ID"])
    attempt = int(os.environ["GITHUB_RUN_ATTEMPT"])
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as source:
        event = json.load(source)
    raw_number = event.get("number") if os.environ["GITHUB_EVENT_NAME"] == "pull_request_target" else event["inputs"]["pull_request"]
    if not re.fullmatch(r"[1-9][0-9]{0,9}", str(raw_number)):
        raise Blocked("invalid pull request number")
    return workflow, run, attempt, int(raw_number)
