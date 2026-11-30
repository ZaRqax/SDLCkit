# VD-2 Verification-Driven SDLC Kit v2

Status: draft for human clarification and spec approval.

## Outcome

Ship an L2 Verified workflow. Sol performs the engineering under supervision. Independent checks verify proposed changes, and humans approve the clarified intent, approve the plan/tasks/verification design before implementation, review the exact PR revision and merge. An authorized release operator publishes v2.0.0 from the verified merged main revision.

Keep the eight phases and current harness entry points. The first release targets a representative Go module and includes RFC VD-01 through VD-10.

## Acceptance criteria

| ID | Observable outcome |
|---|---|
| AC-001 | Record the starting commit, enforcement and authority inventory, and measured results on a small frozen baseline case set before implementation. Rerun the same reproducible cases after implementation. Separately compare real Sol runs on the old and new workflows under matched tasks and budgets. Report deterministic detections, misses and false positives, plus Sol acceptance quality, elapsed time, reported cost or resource use, and limitations. |
| AC-002 | Reproducible regeneration accepts correct staged generator output and detects stale, hand-edited, added, or removed generated output. A dirty working tree cannot substitute for staged content. |
| AC-003 | Typed Go checks identify missing required domain fields and forbidden transport-to-repository access. Supported valid domain construction and transport-to-service patterns pass. Diagnostics identify the rule, location, and corrective action. |
| AC-004 | An independently published required check enforces a protected-base registry and mandatory policy. Candidate code runs separately without publishing credentials, production secrets, or control of protected fixtures and cannot substitute an implementation-controlled result. |
| AC-005 | A versioned contract binds stable AC and invariant IDs to known checks, a risk level, and a profile. Invalid or ambiguous schemas, arbitrary commands, unknown checks, weak baseline overrides, and missing required AC coverage are rejected. |
| AC-006 | A human-approved, pre-implementation verification design traces each required AC through a work item, a registered executable check, and an observable oracle with a negative control. Review can follow the executed result back to the approved intent. |
| AC-007 | The gate records two authorized human decisions, one for the spec and one for implementation, bound to immutable inputs, and enforces phase transitions. Edits to approved inputs invalidate affected approval and route work back. Changing code invalidates current evidence and PR review. |
| AC-008 | The runner yields reproducible evidence tied to exact candidate, base, policy, registry, approved inputs, run identity, and required outcomes. The gate distinguishes PASS, FAIL, BLOCKED, and REVIEW. Missing, empty, skipped, malformed, stale, forged, and unavailable outcomes cannot authorize merge. |
| AC-009 | Commands, roles, templates, setup and adapters agree on the same eight phases, approval requirements and evidence references. At least the Claude and Pi paths consume the same verification contract and gate; the kit verifier passes. |
| AC-010 | Before merge, a representative Go fixture passes the reproducible lifecycle rehearsal and deliberate violations fail. After owner-approved bootstrap, a separate hosted Go pilot PR demonstrates the required check on valid and invalid candidates and receives human review and merge. The authorized release operator verifies version 2.0.0 on main, then publishes and verifies the v2.0.0 tag and GitHub release. |

## Proposed clarification decisions

- Use a small generic Go module with a domain entity, service and transport boundary, deterministic generation, and one real behavior test. Keep pilot and negative controls reproducible without production access.
- Deliver deterministic fixture comparisons and a small real Sol comparison for VD-01/VD-10 in P0. Defer a general eval dataset and runner (VD-11), reusable runtime scenario library (VD-12), a dedicated Quint pilot (VD-13), Go trace adapter (VD-14), and risk-based autonomous delivery (VD-15).
- Quint is optional at L2 according to applicable protected policy. The P0 pilot uses deterministic transition tests. If a human-approved high-risk contract requires formal verification, missing required model evidence blocks it. A future Quint pilot must pin its toolchain, document bounds, prove the negative control produces a counterexample, and retain artifacts. Model verification and executable service verification have distinct evidence.
- Protected policy sets minimum risk based on actual changes. High-risk changes, including changes to the verifier or policy, require owner review, stronger checks, and rollout/rollback instructions. Unknown classification requires human decision. All risk levels retain human merge and release.
- Keep this feature on its main-derived branch. PR #1 remains an independently reviewable frontier migration. Review integration after both changes have independently passed their gates.

Human decision pending on this exact clarified spec. The later approval must identify the exact approved artifacts listed in the plan. Review and release remain separate gates.
