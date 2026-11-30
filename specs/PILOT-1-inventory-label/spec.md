# PILOT-1 inventory-label verification pilot

Status: approved packet for the hosted verification pilot. The protected behavior oracle freezes the observable output of the pilot module; this feature exercises the gate, not a business change.

## Outcome

Demonstrate the protected Verification Gate on the generic Go pilot module `fixtures/verification/pilot`. A behavior-preserving candidate within the protected scope passes every required check and receives a current hosted PASS with two human reviews. Deliberately broken behavior, out-of-scope changes and stale evidence are rejected before merge. The pilot runs without production access, secrets or external services.

## Acceptance criteria

| ID | Observable outcome |
|---|---|
| AC-001 | A behavior-preserving candidate confined to the protected scope passes generation reproduction, typed guardrails, race tests, vet, the behavior oracle and scope review, and the gate reports PASS bound to the exact merge candidate. |
| AC-002 | A candidate that changes observable behavior (wrong or missing SKU/label) or constructs a partial domain literal is rejected with the failing check and rule identified. |
| AC-003 | A candidate touching paths outside the protected scope fails scope review, and evidence bound to a superseded revision cannot authorize the current candidate. |

## Scope and assumptions

- Protected scope: this packet's four input files plus `fixtures/verification/pilot/main.go`, `label.txt` and `gen/label_gen.go`. Everything else is owner-reviewed bootstrap surface.
- The protected oracle expects every sampled product to keep ID equal to the request and SKU and label equal to `bolt`. Regeneration with a different label is a behavior change and must fail the oracle until the oracle itself is changed through owner review.
- Risk is medium: the pilot changes no production system, but it exercises the trust boundary, so the protected minimum risk applies and human merge and release remain mandatory.
