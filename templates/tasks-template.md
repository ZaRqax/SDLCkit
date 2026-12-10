# Tasks — <Work ID>

Use `[P]` only for independent tasks assigned separate worktrees. Omit unnecessary formal artifacts for quick fixes. Approval follows effective project policy and persists within authorized scope.

Contract-driven features use two-digit task IDs in a table (`| T01 | <goal> | AC-001 |`) plus `verification.yaml` from `templates/verification-template.yaml`; the human implementation approval binds the exact spec/plan/tasks/contract digests.

- [ ] T1 — <goal>; project: <id>; needs: []; AC: [AC-1]
  - Verified paths / symbols: <references>
  - Worktree owner: <worker or single agent>
  - Constraints: <architecture, generated inputs and policy>
  - Done when: <observable behavior and verification>
  - Evidence: <actual result; not-run until executed>
- [ ] T2 — <goal>; project: <id>; needs: [T1]; AC: [AC-2]
  - Verified paths / symbols: <references>
  - Done when: <observable behavior and verification>
  - Evidence: <actual result>

## Completion criteria

- [ ] Requested scope and acceptance criteria implemented without stubs or elisions.
- [ ] Repository architecture, generated paths and existing instructions respected.
- [ ] Required checks have recorded real outcomes; unavailable/failed checks remain explicit.
- [ ] Required review blockers repaired and rechecked.
- [ ] Requested deliverable prepared/published within policy; exact reference recorded.
