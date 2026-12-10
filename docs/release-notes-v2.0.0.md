# SDLCkit v2.0.0 — Verification-Driven SDLC

v2.0.0 adds a protected verification layer to the configurable workspace introduced by the frontier migration. Quality responsibility moves from instructions alone to executable contracts, deterministic guardrails and an independent gate, while human approval and merge remain mandatory.

## What is new

- **Verification contract** (`specs/<id>/verification.yaml`, schema version 1): stable acceptance IDs bound to tasks and registered checks, a risk level and a protected profile. Strict parsing rejects duplicate keys, aliases, unknown checks, arbitrary commands and downgraded required checks.
- **Revision-bound approvals and phase gate** (`tools/sdlc/engine_contract.py`, `engine_gate.py`, `verify.py`): two human decisions bound to SHA-256 digests of the exact inputs; editing approved inputs voids the affected approval; code changes invalidate evidence. The local CLI reports PASS / FAIL / BLOCKED / REVIEW and never grants hosted authority.
- **Deterministic Go guardrails** (`tools/sdlc/guardrails/`): staged-snapshot generation reproduction (GEN001), typed domain-literal completeness (DOM001) and transport-to-repository architecture checks (ARCH001), plus staged scope rules (SCOPE001/SCOPE002). Legitimate regeneration passes; hand edits, drift and partial literals fail with rule, location and corrective action.
- **Protected hosted gate** (`.github/workflows/verification-gate.yml`, `tools/sdlc/host/`): an unprivileged sandbox runner evaluates the exact merge candidate; a separate publisher revalidates provenance and posts the App-owned `Verification Gate` check. Missing, empty, skipped, malformed, stale or forged outcomes cannot authorize merge.
- **Go pilot and rehearsal** (`fixtures/verification/pilot/`, `tools/sdlc/pilot/rehearse.py`, `specs/PILOT-1-inventory-label/`): a representative module with a protected behavior oracle; the local rehearsal proves valid PASS, mutant FAIL, partial-literal FAIL, out-of-scope FAIL and stale-evidence BLOCKED.
- **Bootstrap runbook** (`docs/verification-bootstrap.md`): owner-gated protection, approval records, required-check activation, hosted pilot and release verification.

## Compatibility

- Native PowerShell supports scoped setup, doctor, uninstall and local prompt or text-file intake. See the [Windows quick start](../INSTALL.md#native-windows-powershell). The parallel worker coordinator and managed subprocess adapters require POSIX.

- The eight retained runbooks (`/spec`, `/clarify`, `/plan`, `/tasks`, `/implement`, `/test`, `/review`, `/pr`) and `/deliver` remain composable; contract-driven features add the verification gate on top.
- Neutral roles (`roles/`), workflow recipes, the Python runtime, installer and adapters from the frontier migration are preserved. Claude and Pi paths consume the same verification contract and gate.
- The local pre-commit hook now runs the staged guardrails before the structural kit check; it is fast feedback, not the trust boundary.

## Upgrade

1. Pull v2.0.0 and run `./setup.sh` for your harness; the hook and adapters are reinstalled idempotently.
2. Install the declared dependencies: `python3 -m pip install -r requirements.txt`.
3. For a contract-driven feature, copy `templates/verification-template.yaml` into `specs/<id>/verification.yaml` and obtain the two human approvals before implementation.
4. Repository owners activate the hosted gate by following `docs/verification-bootstrap.md`; until then, local verification remains advisory.

## Known limitations

- The hosted required check is enforceable only after owner bootstrap (GitHub App, protected approval branch, branch protection). A repository with a single eligible reviewer cannot satisfy the two-human-review policy; arrange a second reviewer before the hosted pilot.
- The frozen before/after model comparison used GPT-6.2-Sol for the baseline; after-change runs use the available agent runtime and are labeled incomparable for model identity. Deterministic probe comparisons are fully reproducible.
- Quint formal models, the runtime scenario library, the Go MBT trace driver and risk-based autonomous delivery are deferred (VD-11–VD-15); L2 verified delivery with human merge is the supported autonomy level.
- Local gate output and `handoff.md` are readable projections; only the protected hosted check and provider review records carry merge authority.
