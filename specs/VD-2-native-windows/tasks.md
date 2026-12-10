# Native Windows onboarding and bootstrap merge

A developer with Windows PowerShell, Python 3.10+ and Git for Windows can onboard an existing repository, inspect the generated Codex adapter, work locally and uninstall it. Keep the existing transaction, recovery and conflict semantics. The owner has suspended path-based CODEOWNERS review. The hosted pilot and release retain their separate approval requirements.

- [x] Use the shared Python renderer from PowerShell. Support preview, install, doctor, repeat setup and uninstall on NTFS.
- [x] Exercise the Windows path through the native executable, including paths with spaces and preservation of user files. Cover it in CI and document the commands and supported scope.
- [x] Suspend automatic CODEOWNERS requests and the corresponding bootstrap protection field. Keep the existing eligible-review and App checks.
- [x] Verify the integration candidate locally and prepare it for [PR #2](https://github.com/ZaRqax/SDLCkit/pull/2).

Delivery evidence for the CI run, merge and native checkout belongs to the PR and delivery report.
