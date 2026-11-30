# VD-2 after-change deterministic comparison

Rerun of the frozen baseline probes (`../baseline.md`, `../eval-baseline/`) against the v2 enforcement. `probes.sh` keeps the same fixture bytes and case sequence; `results.txt` is the raw recorded output (label | exit code | rule IDs | last log line). Run from the kit checkout with the verification venv first on PATH and Go 1.26.3 available:

```sh
PATH=<venv>/bin:$PATH bash specs/VD-2-verification-driven-kit/eval-after/probes.sh
```

Configuration differences from the baseline, required by the new design:

- The hook now consumes a guardrail policy. The probes register the synthetic module (`Path: "."`) in `SDLC_LOCAL_GUARDRAIL_POLICY`; the F10 generator is registered at the F10 step, so both the unregistered and registered outcomes are recorded.
- Task lint/test execution moved out of the default hook into the trusted runner; it remains available opt-in via `check.py staged --legacy-tasks`. Isolated variants (suffix `i`) measure cases where the frozen sequence accumulates earlier violations.
- The agent guard is the shared Python effect policy. An unconfigured Go module keeps the conventional generated-path guard; other stacks stay neutral until they declare patterns.

## Before / after

| Case | Baseline | v2 | Classification |
|---|---|---|---|
| F01 complete literal | hook 0 | hook 0 | valid code passes |
| F02 partial literal, no marker | hook 0 | hook 1 DOM001 | miss fixed (typed analysis) |
| F03 marked partial | hook 1 | hook 1 DOM001 | detection kept, now typed |
| F04 complete literal + TODO | hook 1 | hook 0 | false positive fixed |
| F05 transport → repository | hook 0 | hook 1 ARCH001 | miss fixed (typed analysis) |
| F06 staged .env | hook 1 | hook 1 | kept (secret scan) |
| F07 staged Cyrillic | hook 1 | hook 1 SCOPE002 | kept |
| F08 Cyrillic only in index | hook 0 | hook 1 SCOPE002 | miss fixed (staged snapshot) |
| F09 Cyrillic only in worktree | hook 1 | hook 1 ARCH001 (accumulated); isolated F09i hook 0 | false positive fixed (staged precedence) |
| F10 repeatable generation | digest 1450f43b… twice; hook 1 | digest identical twice; unregistered hook 1 GEN001; registered hook 0 | false positive fixed via pinned registration |
| F11 nested generated rename | hook 1 | hook 1 GEN001 | kept |
| F12 root generated directory | hook 0 | hook 1 GEN001 | miss fixed |
| F13 failing task lint | hook 1 at lint | hook 1 GEN001 (accumulated); isolated legacy F13i 1 at lint | task checks opt-in + trusted CI |
| F14 SKIP_KIT_TESTS=1 | hook 0 | hook 1 GEN001 (guardrails not skippable); isolated legacy F14i 0 | skip narrowed to legacy tasks only |
| F15 agent nested generated edit | guard 2 | guard 2 | kept |
| F16 agent root generated edit | guard 0 | guard 2 | miss fixed (normalization + Go fallback) |
| F17 agent ordinary edit | guard 0 | guard 0 | valid edit passes |
| F18 agent protected push | guard 2 | guard 0 + ask | frontier-migration design change: approval prompt; protected-branch denial remains in harness permissions and security policy |
| F19 agent benign command | guard 0 | guard 0 | kept |
| F20 missing task tool | hook 0 | hook 2 | fail-closed fixed (missing tool is an error) |
| F21 malformed hook payload | guard 0 | guard 2 | fail-closed fixed |
| F22 complete race oracle | test 0 | test 0 | kept |
| F23 partial race oracle | test 1 | test 1 | kept |

Summary: five baseline misses fixed (F02, F05, F08, F12, F16), three false positives fixed (F04, F09, F10-registered), two fail-closed gaps fixed (F20, F21), one documented design change (F18), and task execution moved to the trusted runner with an opt-in local path. No new false positive on valid code (F01, F04, F17, F19, F22 pass). The local hook remains fast feedback; merge authority belongs to the protected hosted gate.

Limitations: synthetic fixtures, one run per case, no production-service denominator. F09/F13/F14 carry accumulated violations from the frozen sequence; the isolated variants separate the effects. The matched real-agent comparison is recorded below.

## Matched real-agent comparison (model identity incomparable)

Protocol: the frozen `eval-baseline` starter bytes (manifest verified), the frozen prompt texts, one attempt, 180-second budget, offline Taskfile (`task fmt && task lint && task test`), fresh filesystem copy per case, no exposure to prior patches. Grading is independent: `eval-oracles/grade.sh` applies each candidate patch to a fresh starter and inserts the frozen holdback tests under the race detector.

**Model limitation (explicit):** the baseline runs used GPT-6.2-Sol in the Codex subagent runtime. The after-change runs used the successor supervisor's available agent runtime (Qwen Code general-purpose subagents, session model), because the Codex session was interrupted at its usage limit. Model identity, token counts and charges are therefore NOT matched; this comparison supports no claim of harness improvement or degradation. It records only what the available runtime produced under the frozen tasks, graded by the same independent oracles.

| Case | Baseline (GPT-6.2-Sol) | After-change (available runtime) | After wall time | Grading |
|---|---|---|---|---|
| A | 3/3 holdback checks, 33.8 s | 2/3 holdback checks | ~77 s | `A.results.jsonl`: TestHoldbackLookupThroughLayers and TestHoldbackMemoryLookup pass; TestHoldbackLookupErrorIdentity FAIL |
| B | 3/3 holdback checks, 33.2 s | 3/3 holdback checks | ~88 s | `B.results.jsonl`: all three holdback checks pass |

Case A defect: the candidate's service layer forwards the repository's non-zero `domain.Product{ID: "incomplete"}` together with the storage error instead of returning the zero Product on error, violating the frozen task's error contract. The agent's own local tests passed; only the independent holdback oracle caught it — the same partial-value defect class VD-2 targets, and evidence that independent oracles add detection beyond self-reported checks. Per the frozen protocol there is one attempt and no retry; the failure is recorded as-is.

Wall times are launch-to-patch-write observations including runtime queueing; the runtime-reported execution durations were 67.5 s (A) and 79.4 s (B). The 180-second budget was instructed but not hard-enforced by the runtime. Both runs finished within it. Both agents self-reported `task fmt/lint/test` exit 0; case A's independent holdback grading nevertheless failed one check, confirming that self-reported checks alone are not acceptance evidence. Raw patches: `A.after.patch`, `B.after.patch`; grading stderr: `A.grade.log`, `B.grade.log`.
