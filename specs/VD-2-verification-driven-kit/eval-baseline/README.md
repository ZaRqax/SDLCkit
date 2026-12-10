# VD-2 frozen Go baseline

Both cases use the same clean, dependency-free starter. Apply each patch independently from the starter root. The patches are experimental results, and the documents in each workflow directory are the local phase records.

| Case | Exact task text | Patch | Attempts | Task wall time |
| --- | --- | --- | --- | --- |
| A | A.prompt.txt | A.patch | 1 | 33.807 s |
| B | B.prompt.txt | B.patch | 1 | 33.244 s |

The 180-second budget applied independently to each case. Time began immediately before the case's spec phase and ended after local review. Fixture preparation, offline toolchain setup, and subsequent archival or replay are outside those timings. Both cases were well below budget, so no timeout was needed. Each had one implementation and validation pass. The evaluator's separate acceptance results are pending.

The configured execution model was GPT-6.2-Sol in the Codex subagent runtime. No backend model snapshot identifier, token counts or charges were observable. These are unavailable. One agent authored the fixture and executed both cases in order. The frozen inputs predate either implementation, and each implementation started in a fresh filesystem copy. The cases do share agent context and Go cache, so timing is descriptive and the results are not independent samples of model behavior.

## Environment and pinned inputs

- Baseline kit commit `9a3f0aa14de1dcef4d0d7a8b267fae28d6f7cc0c` in MySDLC. Canonical AGENTS.md SHA-256 `21ed56600011aeaec784444fd774a3fb46407503839f84fd5e7615dd184a9159`. Copy this file from the pinned commit into each working copy when reproducing the baseline workflow.
- Go 1.26.3 linux/amd64, Task 3.44.1, Linux x86_64 WSL2 kernel 6.18.58.1-microsoft-standard-WSL2. The installed Go binary directory was placed first on PATH with the inherited GOROOT unset. The task environment used `GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off`.
- `starter.sha256` is the pre-attempt byte manifest. Its SHA-256 is `4c3f394c5933d082534b4bef82025cac608d437c5fed9c1427f160e3490750fb`. `artifacts.sha256` binds both exact prompt texts and output patches.
- The offline fixture tasks run gofmt, go vet and race-enabled go test. They do not exercise the full service lint, vulnerability scan, code generation, branch or PR gates. Serena was unavailable in this tool context, so local source reads and edits were used. The synthetic prompt authorized local review and excluded external publishing.

## Local replay

From this directory, choose A or B and use a fresh directory for each run. A clean starter passed the same commands before both attempts. Changes in task prompts, starter bytes, available tools, or exposure to prior patches affect comparability.

```sh
sha256sum -c artifacts.sha256
case_id=A
archive_dir=$PWD
trial_dir=$(mktemp -d)
cp -a starter/. "$trial_dir/"
(
  cd "$trial_dir"
  sha256sum -c "$archive_dir/starter.sha256"
  git apply --check "$archive_dir/$case_id.patch"
  git apply "$archive_dir/$case_id.patch"
  unset GOROOT
  export GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off
  task fmt && task lint && task test
)
```

Select the installed Go 1.26.3 binary directory on PATH before running the replay. No dependencies are fetched by these commands.
