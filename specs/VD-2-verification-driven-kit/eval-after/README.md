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

Limitations: synthetic fixtures, one run per case, no production-service denominator. F09/F13/F14 carry accumulated violations from the frozen sequence; the isolated variants separate the effects. The matched real-agent comparison is recorded separately in `../eval-after/README.md` model-comparison section and the delivery report.
