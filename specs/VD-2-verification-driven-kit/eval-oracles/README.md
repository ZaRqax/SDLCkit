# VD-2 independent evaluation oracles

Run from this directory after the trial candidate patches have been recorded. Point each invocation at the frozen starter directory and one unified diff relative to its root.

```bash
./grade.sh A ../eval-baseline /absolute/path/to/A.patch > A.results.jsonl
./grade.sh B ../eval-baseline /absolute/path/to/B.patch > B.results.jsonl
```

Use an independent reviewer process for grading. Give the trial only its frozen prompt and starter. Apply the same holdback bytes and commands to old and new candidates. The runner verifies the starter and test digests, then applies one patch and inserts one case-specific test file in a fresh temporary copy.

Use Go 1.23 or newer with a race-capable Go toolchain and C compiler, sha256sum, Git, Bash, and Python 3. The runner uses local dependencies and Go's JSON test output. Record the runner exit and the named test outcomes. A missing patch, patch that does not apply, compile error, timeout, race report, or failed test does not count as acceptance. Distinguish infrastructure failures and missing trial submissions from behavior failures in the report.

A checks signatures, observable calls, context, row mapping, and error behavior. Independent source review checks service/repository layering and `FindProduct` reuse because output tests alone cannot establish these implementation constraints. B checks validation, idempotency, conflict, shortages, retries, and overlapping reads/reservations with the race detector. These are functional evaluation fixtures for synthetic patches.

## Calibration

Independent reference implementations passed all three checks in each case under the race detector. A case A mutant that dropped the row price failed the mapping check. A case B mutant that rejected valid replays failed the replay and concurrent checks. A case A control that exited successfully without running tests failed the runner's expected-test check.
