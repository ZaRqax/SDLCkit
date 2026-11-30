"""Protected, bounded runner for a GitHub-generated merge candidate."""

import base64
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import selectors
import subprocess
import sys
import tempfile
import time

from github import Blocked, GitHub, digest, environment

ROOT = Path(__file__).resolve().parents[3]
CONFIG = ROOT / "config/verification/host.json"
REGISTRY = ROOT / "config/verification/registry.json"
POLICY = ROOT / "tools/sdlc/guardrails/pilot-policy.json"
PILOT = ROOT / "tools/sdlc/pilot"
GUARDRAILS = ROOT / "tools/sdlc/guardrails"
INPUTS = {"spec": "spec.md", "plan": "plan.md", "tasks": "tasks.md", "contract": "verification.yaml", "design": "plan.md"}
MAX_BLOB = 256 * 1024
MAX_TREE = 32 * 1024 * 1024


def config():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def safe_path(name):
    path = PurePosixPath(name)
    if (path.is_absolute() or not path.parts or any(p in {".git", ".."} for p in path.parts)
            or str(path) != name or any(ord(letter) < 32 for letter in name) or ":" in name or "," in name or chr(92) in name):
        raise Blocked("unsafe path in Git tree")
    return path


def git(repo, *args, env=None):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], env=env, timeout=60, stderr=subprocess.PIPE
    )


def candidate_snapshot(repo, destination, revision):
    listing = git(repo, "ls-tree", "-rlz", revision)
    if len(listing) > MAX_TREE:
        raise Blocked("candidate Git tree listing exceeds size limit")
    entries = []
    budget = MAX_TREE
    for entry in listing.split(b"\0")[:-1]:
        metadata, raw_path = entry.split(b"\t", 1)
        mode, kind, oid, size = metadata.decode("ascii").split()
        path = safe_path(raw_path.decode("utf-8"))
        if kind != "blob" or mode not in {"100644", "100755"} or int(size) > MAX_BLOB:
            raise Blocked("candidate contains unsupported or oversized Git object")
        budget -= int(size)
        if budget < 0 or len(entries) > 4000:
            raise Blocked("candidate tree exceeds size limits")
        entries.append((path, oid))
    for path, oid in entries:
        output = destination / path
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(git(repo, "cat-file", "blob", oid))


def fetch_merge(repo, identity, number, token):
    git(repo, "init", "--bare")
    encoded = base64.b64encode(("x-access-token:" + token).encode()).decode()
    env = os.environ | {
        "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
        "GIT_CONFIG_VALUE_0": "Authorization: Basic " + encoded,
    }
    git(repo, "fetch", "--no-recurse-submodules", "--no-tags", "--depth=2",
        "https://github.com/" + identity["repository"] + ".git", f"refs/pull/{number}/merge", env=env)
    commit = git(repo, "show", "-s", "--format=%H%n%T%n%P", "FETCH_HEAD").decode().splitlines()
    if commit != [identity["candidate"], identity["tree"], identity["base"] + " " + identity["head"]]:
        raise Blocked("fetched Git tree differs from provider merge identity")


def input_bytes(tree, feature_dir):
    output = {}
    for kind, name in INPUTS.items():
        data = (tree / feature_dir / name).read_bytes()
        if len(data) > MAX_BLOB:
            raise Blocked("feature input exceeds size limit")
        output[kind] = data
    return output


def protected_identity(identity, settings, data):
    return identity | {
        "feature": settings["feature"],
        "runner": settings["runner"],
        "registry": digest(REGISTRY.read_bytes()),
        "policy": digest(CONFIG.read_bytes() + b"\0" + POLICY.read_bytes()),
        "fixtures": digest_tree([PILOT, GUARDRAILS, ROOT / settings["module"]]),
        "inputs": {kind: digest(raw) for kind, raw in data.items()},
    }


def digest_tree(directories):
    records = []
    for directory in directories:
        for path in sorted(directory.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                records.append([str(path.relative_to(ROOT)), digest(path.read_bytes())])
    return digest(json.dumps(records, separators=(",", ":")).encode())


def result(check, oracle, status):
    return {"id": check, "status": status, "discovered": [oracle] if status == "pass" else []}


class Sandbox:
    def __init__(self, settings, source):
        self.settings = settings
        self.source = source

    def run(self, workdir, *command):
        name = "sdlc-" + secrets.token_hex(12)
        args = [
            "docker", "run", "--rm", "--name", name, "--pull=never", "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user=65534:65534", "--ipc=none",
            "--cgroupns=private", "--pids-limit=128", "--cpus=2", "--memory=2g", "--memory-swap=2g",
            "--ulimit=nofile=1024:1024", "--log-driver=none",
            "--tmpfs=/tmp:rw,nosuid,nodev,size=768m,mode=1777",
            "--env=HOME=/tmp", "--env=GOCACHE=/tmp/go-cache", "--env=GOMODCACHE=/tmp/go-mod",
            "--env=GOPROXY=off", "--env=GOSUMDB=off", "--env=GOVCS=*:off", "--env=GOTOOLCHAIN=local",
            "--env=GOENV=off", "--env=GOWORK=off", "--env=GOFLAGS=-buildvcs=false",
            "--mount", f"type=bind,source={self.source},target=/source,readonly",
            "--mount", f"type=bind,source={PILOT},target=/oracle,readonly",
            "--mount", f"type=bind,source={GUARDRAILS},target=/guardrails,readonly",
            "--workdir", workdir, self.settings["image"], *command,
        ]
        # The mounted paths are data and protected tool snapshots. Neither host Git
        # state, the runner context, the Docker socket nor environment tokens enter.
        env = {key: value for key, value in os.environ.items() if key in {"PATH", "HOME", "DOCKER_HOST"}}
        with subprocess.Popen(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
            deadline = time.monotonic() + 180
            raw = bytearray()
            try:
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while len(raw) <= MAX_BLOB:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            return "timeout", b""
                        block = os.read(process.stdout.fileno(), 8192)
                        if not block:
                            break
                        raw.extend(block)
                if len(raw) > MAX_BLOB:
                    return "error", b""
                exit_code = process.wait(timeout=max(1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                return "timeout", b""
            finally:
                if process.poll() is None:
                    process.kill()
                    subprocess.run(["docker", "rm", "-f", name], env=env, check=False, timeout=15,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if exit_code in {125, 126, 127} or exit_code < 0:
            return "error", b""
        return ("pass" if exit_code == 0 else "fail"), bytes(raw)


def scope_status(changes, settings):
    allowed = {str(Path(settings["feature_dir"]) / name) for name in INPUTS.values()}
    allowed.update(str(Path(settings["module"]) / name) for name in ("main.go", "label.txt", "gen/label_gen.go"))
    return "pass" if changes <= allowed else "fail"


def execute(sandbox, changes, settings):
    workdir = "/source/" + settings["module"]
    guard = ("python3", "/guardrails/check.py", "tree", "--root", "/source", "--policy", "/guardrails/pilot-policy.json")
    statuses = {check: sandbox.run("/source", *guard, "--only", selection)[0]
                for check, selection in [("gen.reproduce", "gen"), ("go.guardrails", "go")]}
    statuses["go.race"], _ = sandbox.run(workdir, "go", "test", "-race", "-count=1", "./...")
    statuses["go.lint"], _ = sandbox.run(workdir, "go", "vet", "./...")
    statuses["scope.review"] = scope_status(changes, settings)

    samples = ["ordinary", "", secrets.token_hex(16), "two words"]
    behavior, report = sandbox.run("/oracle/behavior", "go", "run", ".", *samples)
    expected = json.dumps([[sample, "bolt", "bolt"] for sample in samples], separators=(",", ":")).encode() + b"\n"
    statuses["pilot.lifecycle"] = "fail" if behavior == "pass" and report != expected else behavior
    return [result(check, oracle, statuses[check]) for check, oracle in settings["checks"].items()]


def collect(output):
    settings = config()
    token = os.environ["GH_TOKEN"]
    if os.environ["GITHUB_REPOSITORY"] != settings["repository"]:
        raise Blocked("unexpected workflow repository")
    workflow, run, attempt, number = environment()
    provider = GitHub(settings["repository"], token)
    identity, _ = provider.merge_identity(number, settings["branch"], workflow)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        repo, snapshot = root / "git", root / "candidate"
        repo.mkdir()
        snapshot.mkdir()
        fetch_merge(repo, identity, number, token)
        candidate_snapshot(repo, snapshot, identity["candidate"])
        changes = {raw.decode() for raw in git(repo, "diff", "--no-renames", "--name-only", "-z",
                                             identity["base"], identity["candidate"]).split(b"\0") if raw}
        inputs = input_bytes(snapshot, settings["feature_dir"])
        identity = protected_identity(identity, settings, inputs)
        if scope_status(changes, settings) == "pass":
            results = execute(Sandbox(settings, snapshot), changes, settings)
        else:
            results = [result(check, oracle, "fail" if check == "scope.review" else "skipped")
                       for check, oracle in settings["checks"].items()]
        evidence = {"schema_version": 1, "attempt": attempt, "pull_request": number,
                    "identity": identity | {"run_id": str(run)}, "results": results,
                    "inputs": {key: base64.b64encode(data).decode() for key, data in inputs.items()}}
        output.write_text(json.dumps(evidence, sort_keys=True), encoding="utf-8")


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
