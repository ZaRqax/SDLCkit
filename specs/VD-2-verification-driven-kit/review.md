# VD-2 evidence-centered review

Local review by the successor supervisor (Qwen Code) after taking over interrupted session 01a22b54. Hosted review and merge remain human gates. This review cross-checks spec ↔ plan ↔ tasks ↔ code and records the evidence behind each acceptance criterion.

## Acceptance coverage

| AC | Work | Executable check | Evidence |
|---|---|---|---|
| AC-001 | T01, T10 | baseline.comparison | baseline.md (23 before-change probes, 2 graded Sol tasks); eval-after/probes.sh + results.txt (same cases after); eval-after/README.md before/after classification; matched after-change task runs graded by eval-oracles/grade.sh |
| AC-002 | T02 | gen.reproduce | tools/sdlc/guardrails/check.py generation(); tests/test_guardrails.py (clean, regen, drift, staged precedence, frozen F10 interpreter); probes F10–F12 |
| AC-003 | T03 | go.guardrails | tools/sdlc/guardrails/main.go typed analyzer; tests/test_guardrails.py (DOM001/ARCH001, aliases, optional fields, composition roots); probes F02–F05 |
| AC-004 | T04 | ci.authority | .github/workflows/verification-gate.yml; tools/sdlc/host/{runner,publish,github}.py; tests/test_host_verification.py (95 offline trust-boundary tests). Hosted enforcement awaits owner bootstrap |
| AC-005 | T05 | contract.validate | tools/sdlc/engine_contract.py; config/verification/{contract.schema.json,registry.json}; ContractTests (ambiguous/weak inputs rejected) |
| AC-006 | T06 | trace.coverage | load_contract trace resolution; tests (removed task edge and renamed design check rejected); approved design fixed before implementation |
| AC-007 | T07 | flow.transitions | engine_gate.py Flow/replay; GateTests (self-approval, stale inputs, cross-feature replay, return routes, revocation) |
| AC-008 | T08 | evidence.gate | evaluate_gate provenance comparison; tests (every identity field, missing/duplicate/forged/empty/skipped/error/timeout outcomes) |
| AC-009 | T09 | kit.parity | AGENTS.md/FLOW.md/roles/runbooks/templates + regenerated Claude/pi/opencode adapters; tests/test_kit_parity.py (both legacy CI checks, identical references, identical good/stale decisions) |
| AC-010 | T10 | pilot.lifecycle | specs/PILOT-1-inventory-label packet; tools/sdlc/pilot/rehearse.py + rehearsal-report.json (valid PASS, mutant FAIL, partial FAIL, out-of-scope FAIL, stale BLOCKED). Hosted pilot PR awaits owner activation |

## Findings fixed during review

1. The frozen F10 `go:generate` directive uses `\"` escapes; the trusted printf grammar rejected them and did not unescape quotes. Fixed the grammar and unescaping in check.py; the frozen digest 1450f43b… reproduces exactly.
2. Revision-mode generation comparison crashed on a dict/set operand mismatch. Fixed; revision and tree modes now agree.
3. verification-gate.yml had an unquoted colon that broke YAML parsing (actionlint). Quoted the pip install command; actionlint clean.
4. The shared agent guard lost generated-path blocking for unconfigured Go repositories (baseline F15/F16 regression). Added a conventional Go fallback with a regression test; other stacks stay neutral.
5. Probe rerun hygiene: the frozen sequence accumulates violations and a trailing blank line; isolated variants and fixture normalization separate the effects without changing case semantics.

## Verification runs (local authority)

- `bash scripts/check-kit.sh --test`: structural checks + full unittest suite green (runtime, engine, guardrails, host trust boundaries, parity).
- `python3 tools/sdlc/pilot/rehearse.py`: 5/5 scenarios matched, authority local.
- `eval-after/probes.sh`: recorded in results.txt; five baseline misses fixed, three false positives fixed, two fail-closed gaps fixed, one documented design change (F18 approval prompt), task checks moved to the trusted runner.
- `actionlint` on both workflows: clean. Identifier scan: clean.

## Residual risks and limitations

- The hosted gate is proven offline only; real GitHub enforcement begins after owner bootstrap (App, approval branch, protection, required-check activation). The bootstrap runbook includes a wrong-source rejection proof before activation.
- One collaborator currently has write access; the two-human-review policy needs a second eligible reviewer before the hosted pilot can pass.
- The matched after-change agent runs use the available runtime, not GPT-6.2-Sol; they are labeled incomparable for model identity and support no improvement claim.
- The literal generator grammar is intentionally narrow (the frozen printf form); new generator shapes require a registered kind, not ad-hoc shell.
- Local gate output and this handoff are projections; only the protected hosted check and provider review records carry merge authority.

## Verdict

No open local blockers. Ready for the evidence-centered bootstrap PR; merge, bootstrap, hosted pilot and release remain explicit human/owner decisions.
