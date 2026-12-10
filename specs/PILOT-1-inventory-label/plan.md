# PILOT-1 implementation plan

Status: approved together with the packet. The pilot reuses the protected runner, registry and policy shipped by VD-2; it adds no new enforcement code.

## Baseline and reuse

The candidate base is the protected `main` revision that carries the VD-2 controller, `config/verification/registry.json`, `config/verification/host.json`, `tools/sdlc/guardrails/pilot-policy.json` and the pilot module. The runner fetches the exact GitHub merge candidate, materializes it read-only and runs the oracles in an unprivileged sandbox; the publisher revalidates provenance and posts the App-owned `Verification Gate` check. Local rehearsal uses `tools/sdlc/pilot/rehearse.py` and carries no hosted authority.

## Candidate shapes

- Valid candidate: a behavior-preserving edit inside the protected scope, for example a refactor of `NewProduct` in `fixtures/verification/pilot/main.go` that keeps ID, SKU and label observable values identical, or a regeneration of `gen/label_gen.go` from an unchanged `label.txt`.
- Behavior mutant: zeroing or substituting the SKU in the product path, or regenerating the label from a changed `label.txt`. The behavior oracle compares exact JSON output and rejects it even when the process exits zero.
- Partial literal: dropping a required field from a `domain.Product` construction; the typed guardrail reports DOM001 with location.
- Out-of-scope candidate: any diff path outside the packet inputs and the three module files; scope review fails and the remaining checks are skipped, never passed.

## Verification design

| Check | Oracle and negative control |
|---|---|
| gen.reproduce | Regenerate the registered label generator in the isolated snapshot and compare exact bytes and path inventory; a hand-edited, deleted, renamed or stale generated file fails GEN001. |
| go.guardrails | Typed fixtures accept the complete domain literal and the transport-to-service chain; dropping a required field reports DOM001 and a direct or typed repository access from transport reports ARCH001. |
| go.race | The pilot behavior test runs with the race detector; a failing or skipped suite is never a pass. |
| go.lint | `go vet` runs over the module; a reported defect fails the check. |
| pilot.lifecycle | The protected behavior oracle samples ordinary, empty, random and multi-word IDs and compares exact JSON; a deliberately broken SKU or label fails even with exit code zero. |
| scope.review | The diff path set must stay inside the protected scope; an unrelated path fails and blocks the remaining checks. |

## Failure modes and boundaries

Missing, empty, skipped, malformed or stale outcomes cannot authorize merge; the gate distinguishes PASS, FAIL, BLOCKED and REVIEW. Approval records live on the protected `verification-approvals` branch and bind the exact packet digests; editing an approved input voids the affected approval. The runner never executes candidate code with publishing credentials, and the publisher never runs candidate code at all.
