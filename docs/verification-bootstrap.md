# Verification bootstrap runbook

Owner-gated activation of the protected Verification Gate for `ZaRqax/SDLCkit`. The shipped configuration lives in `config/verification/host.json`; the controller is `.github/workflows/verification-gate.yml`. Local rehearsal (`python3 tools/sdlc/pilot/rehearse.py`) exercises the same semantics with fixture approvals and carries no hosted authority. Every stage below records the actor, revision and before/after settings; keep that log in the bootstrap PR description.

## Trust model

- The sandbox runner fetches the exact GitHub merge candidate, runs the oracles without publishing credentials, and uploads runner-owned evidence.
- The publisher revalidates provenance in a clean context, reads human decisions from the protected `verification-approvals` branch, and posts the `Verification Gate` check under a dedicated GitHub App identity.
- Branch protection must require that App as the check source; a same-named check from any other integration has no authority.
- Two eligible human PR reviews on the current head, including the configured owner, are required. The PR author cannot approve their own PR. With a single collaborator the hosted pilot cannot pass; arrange a second eligible reviewer before Stage 5.

## Prerequisites

1. Owner account with admin access (configured owner: `ZaRqax`).
2. Create a GitHub App named for example `SDLCkit Verification Gate`:
   - Repository permissions: Checks **Read and write**, Contents **Read**, Pull requests **Read**, Administration **Read**.
   - Subscribe to no events; install it on this repository only.
   - Record the App ID and generate a private key.
3. Create the environment `verification-publisher` with required reviewers (the owner). Add:
   - secret `VERIFICATION_APP_PRIVATE_KEY` (the private key PEM),
   - variable `VERIFICATION_APP_ID` (the numeric App ID).

## Stage 0 — inventory current settings

```sh
gh api repos/ZaRqax/SDLCkit/branches/main --jq '{protected, sha: .commit.sha}'
gh api repos/ZaRqax/SDLCkit/branches/main/protection
gh api repos/ZaRqax/SDLCkit/collaborators --jq 'map({login, role_name})'
```

Record the output in the bootstrap PR. If protection already exists, diff it against Stage 1 before changing anything.

## Stage 1 — baseline branch protection

Enable the human-review baseline while the required check is not yet enforceable:

```sh
gh api -X PUT repos/ZaRqax/SDLCkit/branches/main/protection --input - <<'JSON'
{
  "required_status_checks": null,
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "required_approving_review_count": 2,
    "require_code_owner_reviews": false,
    "dismiss_stale_reviews": true,
    "require_last_push_approval": true
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_conversation_resolution": true
}
JSON
```

Do not add bypass allowances. The bootstrap PR itself merges under the settings that existed before this stage; record that exception explicitly with the owner decision.

## Stage 2 — merge the bootstrap change

The bootstrap PR installs the controller, registry, policy, fixtures, guardrails and this runbook. Before merging:

1. `PATH=<venv>/bin:$PATH bash scripts/check-kit.sh --test` is green.
2. `python3 tools/sdlc/pilot/rehearse.py` reports every scenario matched (valid PASS, behavior mutant FAIL, partial literal FAIL, out-of-scope FAIL, stale evidence BLOCKED).
3. Record the owner decision for this bootstrap merge. Path-based CODEOWNERS review is currently suspended.

Merge it, then record the merged main SHA.

## Stage 3 — protected approval records

Create an orphan branch `verification-approvals` containing only `.verification/approvals/`. Protect it so only the owner can push (owner-only push restriction, no force pushes). For each pilot PR write `.verification/approvals/<PR number>.json`:

```json
{
  "schema_version": 1,
  "pull_request": 2,
  "repository": "ZaRqax/SDLCkit",
  "events": [
    {"id": "event-1", "kind": "revision", "repository": "ZaRqax/SDLCkit", "feature": "PILOT-1",
     "actor": "<pr-author>", "role": "implementer", "timestamp": "2026-11-30T12:00:00Z",
     "revision": "<pr-head-sha>",
     "inputs": {"spec": "sha256:<spec.md>", "plan": "sha256:<plan.md>", "tasks": "sha256:<tasks.md>",
                 "contract": "sha256:<verification.yaml>", "design": "sha256:<plan.md>"}},
    {"id": "event-2", "kind": "phase", "repository": "ZaRqax/SDLCkit", "feature": "PILOT-1",
     "actor": "<pr-author>", "role": "implementer", "timestamp": "2026-11-30T12:00:01Z",
     "revision": "<pr-head-sha>", "target": "clarify"},
    {"id": "event-3", "kind": "approval", "repository": "ZaRqax/SDLCkit", "feature": "PILOT-1",
     "actor": "<owner>", "role": "owner", "timestamp": "2026-11-30T12:01:00Z",
     "target": "spec", "inputs": {"spec": "sha256:<spec.md>"}},
    {"id": "event-4", "kind": "phase", "repository": "ZaRqax/SDLCkit", "feature": "PILOT-1",
     "actor": "<pr-author>", "role": "implementer", "timestamp": "2026-11-30T12:01:01Z",
     "revision": "<pr-head-sha>", "target": "plan"},
    {"id": "event-5", "kind": "phase", "repository": "ZaRqax/SDLCkit", "feature": "PILOT-1",
     "actor": "<pr-author>", "role": "implementer", "timestamp": "2026-11-30T12:01:02Z",
     "revision": "<pr-head-sha>", "target": "tasks"},
    {"id": "event-6", "kind": "approval", "repository": "ZaRqax/SDLCkit", "feature": "PILOT-1",
     "actor": "<owner>", "role": "owner", "timestamp": "2026-11-30T12:02:00Z",
     "target": "implementation", "prior": "event-3",
     "inputs": {"spec": "sha256:<spec.md>", "plan": "sha256:<plan.md>", "tasks": "sha256:<tasks.md>",
                 "contract": "sha256:<verification.yaml>", "design": "sha256:<plan.md>"}},
    {"id": "event-7", "kind": "phase", "repository": "ZaRqax/SDLCkit", "feature": "PILOT-1",
     "actor": "<pr-author>", "role": "implementer", "timestamp": "2026-11-30T12:02:01Z",
     "revision": "<pr-head-sha>", "target": "implement"},
    {"id": "event-8", "kind": "phase", "repository": "ZaRqax/SDLCkit", "feature": "PILOT-1",
     "actor": "<pr-author>", "role": "implementer", "timestamp": "2026-11-30T12:02:02Z",
     "revision": "<pr-head-sha>", "target": "test"}
  ]
}
```

Rules enforced by the gate:

- Compute each digest over the exact bytes carried by the candidate: `sha256sum specs/PILOT-1-inventory-label/<file>`; `design` equals `plan`.
- Events are chronological, bind one repository and feature, and the revision must equal the current PR head. The implementer actor must equal the PR author; human decisions cannot be self-approved.
- Editing an approved input voids the affected approval: a changed spec routes back to clarify, a changed plan/tasks/contract voids the implementation approval. Rewrite the record with fresh digests and decisions after any such edit.
- A new head SHA requires a new revision event and fresh evidence; old records never authorize a new candidate.

## Stage 4 — activate the required check

1. Confirm the workflow ran on main and the publisher environment exists.
2. Prove the rule rejects a wrong source before activating: post a same-named `Verification Gate` check run from a different integration (or a local `gh api` check run under the user token) against a test commit and observe that a ruleset requiring the App does not accept it.
3. Add the required status check bound to the App, with strict (up-to-date) branches:

```sh
gh api -X PUT repos/ZaRqax/SDLCkit/branches/main/protection --input - <<'JSON'
{
  "required_status_checks": {
    "strict": true,
    "checks": [{"context": "Verification Gate", "app_id": <VERIFICATION_APP_ID>}]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "required_approving_review_count": 2,
    "require_code_owner_reviews": false,
    "dismiss_stale_reviews": true,
    "require_last_push_approval": true
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "required_conversation_resolution": true
}
JSON
```

Record the activation timestamp, the App ID and the before/after protection JSON.

## Stage 5 — hosted pilot

1. Open a separate PR against `main` for `PILOT-1` with a behavior-preserving candidate inside the protected scope (for example a refactor of `fixtures/verification/pilot/main.go` that keeps ID, SKU and label observable values identical).
2. Write the approval record (Stage 3) for that PR number and head SHA.
3. Observe the required check: the sandbox job runs the oracles, the publisher posts PASS bound to the exact merge candidate.
4. Push a deliberately broken revision (zero the SKU in `NewProduct`); observe FAIL with `pilot.lifecycle` named. Push the corrected revision; observe PASS again.
5. Collect two eligible human reviews on the current head including the owner; the author cannot be one of them.
6. The owner merges. Record the PR number, the rejected and accepted revisions, the check run IDs and the review IDs.

## Stage 6 — release

After the pilot merges, the authorized release operator verifies and publishes v2.0.0:

```sh
python3 tools/sdlc/release.py verify --main-commit <merged-main-sha>
python3 tools/sdlc/release.py publish --main-commit <merged-main-sha>
python3 tools/sdlc/release.py verify --published
```

The manifest (`config/release.json`) and `.claude-plugin/plugin.json` must agree on 2.0.0; the tag `v2.0.0` must point at the verified main commit; the GitHub release must target that tag with matching notes. A conflicting existing tag or release blocks publication.

## Rollback

Retain the last approved controller/policy revision and its evidence references. Restore a known working controller through a separately reviewed protected change; required checks stay active and incomplete runs remain blocked while the owner restores service. Record the rollback actor, revision and reason.

## Audit log template

| Stage | Actor | Timestamp (UTC) | Revision | Before | After |
|---|---|---|---|---|---|
| 0 inventory | | | | | |
| 1 baseline protection | | | | | |
| 2 bootstrap merge | | | | | |
| 3 approval branch | | | | | |
| 4 required check activation | | | | | |
| 5 hosted pilot merge | | | | | |
| 6 release publication | | | | | |
