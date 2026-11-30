# VD-2 delivery tasks

Draft for the second human gate. Implementation starts after the human approves the exact plan, tasks, contract and verification design against the already approved spec. [P] means the work has independent files once prerequisites land.

| Task | RFC scope | AC | Work and completion |
|---|---|---|---|
| T01 | VD-01 | AC-001 | Inventory hooks, existing CI/configuration, adapters, graph and PR #1 interfaces. Record immutable starting revision, planned pilot, case manifest, equal-budget Sol eval protocol, and actual pre-change fixture and Sol measurements. |
| T02 [P] | VD-02 | AC-002 | After T01, implement staged-snapshot generation comparison with pinned tools and corrective GEN001 diagnostics. Exercise clean, generated, and drift fixtures. |
| T03 [P] | VD-03 | AC-003 | After T01, implement typed Go policy and DOM001/ARCH001 diagnostics with positive and negative package fixtures. |
| T04 | VD-04 | AC-004 | After T02/T03, configure protected baseline, independent isolated runner and protected publisher. Include Go race, lint, generation, architecture and applicable security/scope controls. Verify required source and branch enforcement after owner bootstrap. |
| T05 [P] | VD-05 | AC-005 | After T01, implement strict versioned contract/schema and protected registry validation. Reject fixture variants in the plan. |
| T06 | VD-06 | AC-006 | After T05, implement traceability across ACs, tasks, registered oracles and report references. Apply the human-approved design fixed before implementation. |
| T07 | VD-07 | AC-007 | After T05, implement revision-bound approval records and a fail-closed phase controller. Test authority, freshness, valid edges and return paths. |
| T08 | VD-08 | AC-008 | After T04/T05/T07, implement evidence collection and gate evaluation. Verify candidate identity, provenance, artifact binding and unsuccessful outcome classes. |
| T09 | VD-09 | AC-009 | After T06/T08, update canonical documentation, templates, runbooks, roles, setup and adapters. Regenerate Canonical-derived Pi files if required and validate Claude/Pi parity. Repair the existing Qwen identifier-scan failure at its canonical source and run full CI. |
| T10 | VD-10 | AC-010, AC-001 | After T09, run lifecycle rehearsal and rerun both deterministic cases and matched real Sol tasks. Prepare the evidence-centered bootstrap PR, release manifest, plugin version and notes. After owner activation, run a separate hosted pilot PR with a negative and corrected revision. Humans review and merge. Verify merged main and have the authorized operator publish and verify v2.0.0 and its GitHub release. |

Baseline measurements collect case outcome, wall time and false-pass/false-fail classification. Record cost only where the harness exposes it. Keep raw run links, exit codes and limitations; a planned case has no recorded outcome until executed.
