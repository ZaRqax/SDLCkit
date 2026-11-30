"""Release verification and publication for the kit manifest.

verify --main-commit <sha>   check manifest/plugin/tag agreement on a verified main revision
publish --main-commit <sha>  create or reconcile the tag and GitHub release (remote write)
verify --published           re-check the published tag and release against the recorded evidence

Publication is an explicit operator action; nothing here runs during local verification.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "config" / "release.json"
EVIDENCE = ROOT / "specs" / "VD-2-verification-driven-kit" / "release-evidence.json"


class Blocked(ValueError):
    """Release identity cannot be verified."""


def require(condition, message):
    if not condition:
        raise Blocked(message)


def sha256(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True).strip()


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def manifest_at(revision=None):
    def read(relative):
        if revision:
            return git("show", f"{revision}:{relative}")
        return (ROOT / relative).read_text(encoding="utf-8")

    manifest = json.loads(read("config/release.json"))
    plugin = json.loads(read(manifest["plugin_manifest"]))
    notes = read(manifest["notes"])
    require(manifest["schema_version"] == 1, "unsupported release manifest schema")
    require(plugin["version"] == manifest["version"], "plugin version differs from release manifest")
    require(manifest["tag"] == "v" + manifest["version"], "tag name does not match the manifest version")
    require(bool(notes.strip()), "release notes are empty")
    return manifest, notes


def remote_tag_sha(manifest):
    refs = git("ls-remote", "--tags", "origin", "refs/tags/" + manifest["tag"])
    if not refs:
        return None
    return refs.split()[0]


def verify_main(revision):
    git("fetch", "origin", "main")
    require(subprocess.run(["git", "-C", str(ROOT), "merge-base", "--is-ancestor", revision, "origin/main"]).returncode == 0,
            "release commit is not on origin/main")
    manifest, notes = manifest_at(revision)
    return {"decision": "PASS", "version": manifest["version"], "tag": manifest["tag"],
            "main_commit": revision, "notes_sha256": sha256(notes.encode())}


def publish(revision):
    report = verify_main(revision)
    manifest, notes = manifest_at(revision)
    repository = manifest["repository"]
    tag = manifest["tag"]
    existing = remote_tag_sha(manifest)
    if existing is None:
        git("tag", "-a", tag, revision, "-m", f"SDLCkit {manifest['version']}")
        git("push", "origin", "refs/tags/" + tag)
    else:
        require(existing == revision, "existing tag points at a different revision; publication blocked")
    published = remote_tag_sha(manifest)
    require(published == revision, "published tag does not match the verified main commit")
    try:
        release = json.loads(gh("api", f"repos/{repository}/releases/tags/{tag}"))
    except subprocess.CalledProcessError:
        release = json.loads(gh("api", "-X", "POST", f"repos/{repository}/releases",
                                "-f", f"tag_name={tag}", "-f", f"name=SDLCkit {manifest['version']}",
                                "-f", f"body={notes}"))
    require(release["tag_name"] == tag, "release targets a different tag")
    require(release["body"].strip() == notes.strip(), "release notes differ; publication blocked")
    evidence = {
        "schema_version": 1, "version": manifest["version"], "tag": tag,
        "main_commit": revision, "tag_sha": published, "release_id": release["id"],
        "notes_sha256": sha256(notes.encode()),
        "published_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    EVIDENCE.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    return report | {"release_id": release["id"], "tag_sha": published}


def verify_published():
    require(EVIDENCE.is_file(), "no recorded release evidence; publish first")
    evidence = json.loads(EVIDENCE.read_text())
    manifest, notes = manifest_at()
    require(evidence["version"] == manifest["version"] and evidence["tag"] == manifest["tag"],
            "recorded evidence differs from the manifest")
    published = remote_tag_sha(manifest)
    require(published == evidence["tag_sha"] == evidence["main_commit"],
            "remote tag does not match the verified main commit")
    release = json.loads(gh("api", f"repos/{manifest['repository']}/releases/tags/{manifest['tag']}"))
    require(release["id"] == evidence["release_id"], "release identity differs from the recorded evidence")
    require(release["tag_name"] == manifest["tag"], "release targets a different tag")
    require(release["target_commitish"] in (manifest["tag"], evidence["main_commit"]),
            "release target is neither the tag nor the verified main commit")
    require(sha256(release["body"].encode()) == evidence["notes_sha256"] == sha256(notes.encode()),
            "published notes differ from the approved notes")
    return {"decision": "PASS", "version": manifest["version"], "tag": manifest["tag"],
            "main_commit": evidence["main_commit"], "release_id": release["id"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    verify = commands.add_parser("verify")
    verify.add_argument("--main-commit")
    verify.add_argument("--published", action="store_true")
    commands.add_parser("publish").add_argument("--main-commit", required=True)
    args = parser.parse_args()
    try:
        if args.command == "publish":
            report = publish(args.main_commit)
        elif args.published:
            report = verify_published()
        else:
            require(bool(args.main_commit), "verify requires --main-commit or --published")
            report = verify_main(args.main_commit)
    except (Blocked, subprocess.CalledProcessError, OSError, ValueError, KeyError) as error:
        report = {"decision": "BLOCKED", "reason": str(error)}
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["decision"] == "PASS" else 2


if __name__ == "__main__":
    sys.exit(main())
