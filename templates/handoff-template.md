# Handoff — <Work ID>

- State: <queued | running | blocked | failed | completed | cancelled>
- Stage: <selected recipe stage>
- Workflow: <recipe>
- Projects / worktrees: <IDs, paths, owners and input revisions>
- Next action / owner: <concrete action>
- Updated at: <UTC timestamp>
- Requested delivery / result: <target and artifact or URL>

## Progress and evidence

| Task / stage | State | Evidence / exit code | Next dependency |
|---|---|---|---|
| <id> | <pending/running/passed/failed/skipped/unavailable> | <path> | <id> |

## Verification gate (contract-driven features)

- Decision: <PASS | FAIL | BLOCKED | REVIEW>; authority: local (the hosted Verification Gate decides merge)
- Run / artifact identity: <runner, run_id, artifact_id>
- Provenance: <head/base/candidate/tree/workflow SHAs; policy/registry/fixtures digests; approved input digests>
- Approvals: <spec approval id + spec digest; implementation approval id + spec/plan/tasks/contract digests>
- Evidence: <evidence JSON path; note invalidation after any approved-input or code change>

## Decisions, authorization and blockers

<Scope, approvals, outstanding questions, unavailable checks and retry/reconciliation notes. Never include credentials.>

## Log

- <UTC> <stage/owner>: <observed change, evidence and next action>
