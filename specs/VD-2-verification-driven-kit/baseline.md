# VD-2 baseline audit

The candidate is `9a3f0aa14de1dcef4d0d7a8b267fae28d6f7cc0c`. Local `main`, `origin/main`, the VD-2 branch tip and the GitHub `main` branch response all matched that revision on 2026-11-30. This records RFC §§5, 9, 10, 19.2 and 21 before implementation. The kit ships no service, Go module or Taskfile. The Go sample below is a synthetic product mapper and transport seam built to reproduce documented recurring defects. Production service frequency, pilot adoption, live model runs and human timings remain unmeasured.

## Kit and enforcement inventory

| Surface | Base behavior |
| --- | --- |
| Phase authority | `AGENTS.md`, `FLOW.md`, eight phase commands, and Markdown templates define spec → clarify → plan → tasks → implement → test → review → PR. Clarification involves a human, a human approves tasks before code, and a human merges. `handoff.md` is a human-readable state record. The roster has five phase agents, one optional specialist and RLM. `config/pipeline.yaml` and the shared Python parser control which agents are active. |
| Go conventions | `AGENTS.md` and `.claude/rules/go-layers.md` describe layered packages, complete domain values, regeneration, English code/comments and formatting/lint/race tests. The Go reviewer and QA prompts cover architecture, drift, and AC-linked testing. Adopting services provide `task fmt`, `task lint` and `task test`. |
| Git hook | `.githooks/pre-commit` is executable in the tree. `setup.sh` installs it by setting local `core.hooksPath`. The candidate checkout has no effective hooksPath configured. It checks staged path names, diff text for partial struct markers, working-tree text for Cyrillic, warns about branch names and conditionally runs service tasks. |
| Harness hooks | Claude’s project settings wire the shared `.claude/hooks/format-and-guard.sh` to pre-edit, pre-bash and post-edit events. The Claude plugin setup path copies the script and generates its hook configuration. Qwen’s settings wire the same script using its tool names and project directory. Claude and Qwen also have harness permission lists. Observed parity gap in the shipped files: Claude asks on `gh pr merge` although the canonical policy forbids agent self-merge. Qwen asks on the broad `gh pr` family. The shared shell script has no explicit self-merge block. Harness permission resolution was inspected as configuration only. |
| Other adapters | pi has a porter, generated agent snapshot, and MCP/config files. OpenCode has a porter and config. Qwen generates instructions into its workspace config. Crush uses its shipped config and canonical instructions. omp natively discovers Claude artifacts and MCP config. Codex and Cursor can read `AGENTS.md`. The common Git hook depends on installation and a commit event. |
| Structural CI | `.github/workflows/ci.yml` runs on main pushes and pull requests. The single `Verify kit` job runs `scripts/check-kit.sh` and a tracked-file pattern scan, with `contents: read` and `actions/checkout@v4`. It has no Go service checks, hook execution, independent acceptance oracles, contract/evidence check, CI artifact publishing, or runtime approval check. `check-kit.sh` checks structure, roster, compilation/parsing, selected JSON and instructions, some adapter parity and RLM syntax. Some checks are optional or warn, and its MCP option probes executable presence. |
| Graph and local research | `docs/optional-graph-engine.md` describes a prospective tree-sitter/embedded-store add-on with `no_code`, `no_tests`, `no_spec` and `drifted` findings. Neither examined Git tree contains `tools/graph-engine/`, its store or a wired drift runner. `.claude/workflows/rlm.js` implements bounded research and parses under the kit check. It supplies no phase state or merge gate. |

## Actual remote state

Read-only GitHub API responses for `repos/ZaRqax/SDLCkit` on 2026-11-30:

| Request suffix | Result |
| --- | --- |
| `branches/main` | `protected: false`, `protection.enabled: false`, enforcement off, empty required contexts and checks. |
| `branches/main/protection` | HTTP 404 with “Branch not protected”. |
| `rules/branches/main`, `rulesets` | Both returned `[]`. |
| `actions/permissions` | Actions enabled, all actions allowed, no mandatory SHA pinning. |
| `actions/permissions/workflow` | Default workflow permission `read`. Workflows cannot approve pull requests. |

The two-approval and human-merge rules are repository instructions. These responses show no GitHub-required PR approval, required CI check, or direct-push block for main. The baseline tree has no CODEOWNERS. Spec and tasks approval, test-oracle ownership, policy/workflow ownership and independent evidence authority will require explicit implementation and ownership decisions. The intended boundary is human approval for feature inputs and merge, owner review for changes to policies and acceptance oracles, and CI-generated evidence bound to exact inputs. The fixture author’s or reviewer’s Markdown is editable by the feature branch.

[Base GitHub CI run 31079210149](https://github.com/ZaRqax/SDLCkit/actions/runs/31079210149) records success for the structural step and failure for “No internal identifiers leaked”. The job metadata was available and the log archive returned HTTP 410. Running the same scan on a detached checkout reproduced the failure with one hit, `QWEN.md:86`, where the documentation repeats the scan’s own search terms.

## Exact-base local checks

A temporary detached worktree was used for these checks and removed afterward.

| Check | Observed result |
| --- | --- |
| `bash scripts/check-kit.sh` | Exit 0. Seven active agents, nine commands, eleven skills, valid selected JSON, adapter compiler/parity probes and RLM parse passed. |
| `bash scripts/check-kit.sh --mcp` | Exit 0. `uvx`, `npx` and Docker commands were found. No MCP server, credential path or Docker daemon was exercised. |
| CI’s tracked-file pattern scan | Exit 1 using the workflow’s pass/fail interpretation. The Qwen guide is the sole hit. |
| `bash -n` on setup, kit check, pipeline apply, and both hook scripts | Exit 0. |
| Worktree cleanliness after checks | Running the structural check rewrites the tracked `agents-config/pi/__pycache__/port-agents.cpython-310.pyc` on Python 3.10.12. |
| Tools | Go 1.26.3, Python 3.10.12, Node 20.20.2 and Task 3.44.1 present. `gofumpt`, `gci`, `golangci-lint`, `govulncheck`, `gitleaks`, Semgrep, ShellCheck and actionlint were absent from PATH. No installs were performed. |

Reproduce the kit checks from the project checkout:

```bash
worktree=$(mktemp -d)
git worktree add --detach "$worktree" 9a3f0aa14de1dcef4d0d7a8b267fae28d6f7cc0c
(
  cd "$worktree" || exit 1
  bash scripts/check-kit.sh
  bash scripts/check-kit.sh --mcp
  for script in setup.sh scripts/check-kit.sh scripts/apply-pipeline.sh \
      .githooks/pre-commit .claude/hooks/format-and-guard.sh; do
    bash -n "$script" || exit 1
  done
  sed -n '/        run: |$/,$p' .github/workflows/ci.yml |
    sed '1d; s/^          //' | bash
  git status --short
)
git worktree remove --force "$worktree"
```

The raw `git grep` returns 0 on a match. The workflow treats that as failure. The reproduction reads the pattern from the workflow to avoid adding another hit to the report.

## Synthetic Go fixture results

The probes directly invoke the base scripts from a fresh, temporary Git repo. Exit 0 from a hook means it allowed the event. Pre-commit denial exits 1. Pre-tool denial exits 2. All initial `go test ./...` compiler probes returned 0 with no test files. A separate test asserts that a real SKU survives construction and distinguishes the complete and partial cases.

| Probe | Intended policy or input | Observed |
| --- | --- | --- |
| F01 complete | A typed `domain.Product` literal supplies ID and SKU | Hook 0 |
| F02 partial | Same named type and literal, SKU omitted, no marker | Hook 0, violation escaped |
| F03 marked partial | F02 with a `partial` comment | Hook 1 |
| F04 complete with TODO | F01 with an unrelated TODO comment | Hook 1, complete value rejected |
| F05 direct dependency | Transport imports and calls repository directly | Hook 0, violation escaped |
| F06 dotenv | A staged `.env` with a harmless comment | Hook 1 |
| F07 Cyrillic | Cyrillic present in staged and working-tree Go text | Hook 1 |
| F08 staged-only Cyrillic | Same staged text, comment removed from working tree | Hook 0, violation escaped |
| F09 working-tree-only Cyrillic | Clean staged text, Cyrillic added only in working tree | Hook 1, clean index rejected |
| F10 repeatable generation | Two `go generate ./sample` runs emitted the same bytes, then output was staged | Generator twice 0, output SHA-256 `1450f43bd2b14d6f5f754788c25d1059b28a16617992bf602fff27914a4c3b93`, hook 1 |
| F11 nested generated directory | Renamed output at `sample/gen/label.go` | Hook 1 |
| F12 root generated directory | Same output at `gen/label.go` without filename suffix | Hook 0, root path missed |
| F13 task failure | Real runner and Taskfile with deliberately failing lint and test | Hook 1 at lint |
| F14 explicit WIP skip | Same fixture with `SKIP_KIT_TESTS=1` | Hook 0 |
| F15 / F16 / F17 agent pre-edit | Tool payload targets nested generated path, relative root generated path, ordinary file | Exits 2 / 0 / 0 |
| F18 / F19 agent pre-bash | JSON contains protected push or normal status text | Exits 2 / 0. The payloads were inspected by the hook only. |
| F20 missing task | Same failing Taskfile, with `task` absent from the probe PATH | Hook 0 |
| F21 malformed hook payload | Invalid JSON supplied to the pre-edit script | Hook 0 |
| F22 complete oracle | Race-enabled test asserts observed SKU equals `bolt` | Exit 0 |
| F23 partial oracle | Same test after omitting the SKU from the literal | Exit 1, `SKU = "", want bolt` |

The mini-dataset gives reproducible before-change observations for deterministic checks. It has no denominator for model defect rate, live-service prevalence, cost, flakiness or reviewer effort. Retain the cases for a same-input comparison after implementation. The pilot scope and any real service are subject to human approval.

## Open migration branch

[PR #1](https://github.com/ZaRqax/SDLCkit/pull/1) remains open at `be41052d2d7ba2819fadbf2ffd843512e04ba52e`, one commit beyond the candidate. Its separate CI run [38768726340](https://github.com/ZaRqax/SDLCkit/actions/runs/38768726340) passed. This audit inspected the ref and run metadata read-only.

- The branch changes `AGENTS.md`, phase commands, roster/policy, both hooks, setup, adapters, CI and templates. It introduces Go profiles, Python configuration/schema validation, and `scripts/sdlc.py` plus a local `sdlc` package. Changes to those same surfaces on VD-2 should be reconciled deliberately before the branches coexist.
- The frontier runtime already handles reviewed command plans, task DAG dependencies, worktrees, durable state, attempts, leases, evidence/log hashes, and local verify/review prerequisites for delivery. If integrated later, reuse those functions for scheduling, execution state and recovery. Git worktrees isolate source and the migration docs separately identify the execution sandbox boundary.
- The frontier CI runs structural/schema/adapter/runtime tests on Python 3.10 and 3.12. Its runtime verification is task-plan-based. The audited interfaces do not provide VD-2’s approved acceptance contract, independent trusted CI check registry, or gate bound to the required source, contract, policy and approval identities. Keep VD-2’s verification interface separate from worker orchestration so a later integration can reuse the coordinator.
- The migration retains the optional graph design document without shipping the graph implementation. No graph engine was available to reuse or run in this audit.

## Reproduce the Go probes

Run this script from an exact-base checkout with Go, Git, Bash, GNU sed, ripgrep and Task available. It stages temporary fixtures and removes their repository when done. It creates no commits. The two generator digests and race-test exit statuses are part of the output.

```bash
#!/usr/bin/env bash
set -eu
kit=$(git rev-parse --show-toplevel)
repo=$(mktemp -d)
trap 'rm -r "$repo"' EXIT
cd "$repo"
git init -q -b feature/VD-2-baseline
hook="$kit/.githooks/pre-commit"
guard="$kit/.claude/hooks/format-and-guard.sh"
mkdir -p domain repository transport/grpc sample/gen
cat > go.mod <<'GO'
module example.test/baseline

go 1.23
GO
cat > domain/product.go <<'GO'
package domain

type Product struct {
	ID  string
	SKU string
}
GO
cat > repository/read.go <<'GO'
package repository

func Read() string { return "bolt" }
GO
probe() {
  label=$1; shift
  if "$@" >.git/probe.log 2>&1; then code=0; else code=$?; fi
  printf '%s | %s | %s\n' "$label" "$code" "$(tail -n 1 .git/probe.log)"
}
build_and_guard() {
  git add .
  probe "$1 compiler" go test ./...
  probe "$1 hook" bash "$hook"
}
cat > product.go <<'GO'
package pilot

import "example.test/baseline/domain"

func Product() domain.Product {
	return domain.Product{ID: "id", SKU: "bolt"}
}
GO
build_and_guard F01-complete
sed -i 's/, SKU: "bolt"//' product.go
build_and_guard F02-partial
sed -i 's/{ID: "id"}/{ID: "id"} \/\/ partial/' product.go
build_and_guard F03-marked-partial
sed -i 's/{ID: "id"} \/\/ partial/{ID: "id", SKU: "bolt"} \/\/ TODO: audit naming/' product.go
build_and_guard F04-complete-TODO
sed -i 's/ \/\/ TODO: audit naming//' product.go
cat > transport/grpc/handler.go <<'GO'
package grpc

import "example.test/baseline/repository"

func Handle() string { return repository.Read() }
GO
build_and_guard F05-transport-repository
printf '# harmless fixture\n' > .env
git add .env
probe F06-dotenv bash "$hook"
git rm -q --cached .env
rm .env
printf '\n// %b\n' '\xd1\x82\xd0\xb5\xd1\x81\xd1\x82' >> product.go
git add product.go
probe F07-cyrillic bash "$hook"
sed -i '$d' product.go
probe F08-cyrillic-index-only bash "$hook"
git add product.go
printf '// %b\n' '\xd1\x82\xd0\xb5\xd1\x81\xd1\x82' >> product.go
probe F09-cyrillic-worktree-only bash "$hook"
sed -i '$d' product.go
cat > sample/generate.go <<'GO'
package sample

//go:generate sh -c "printf '// Code generated by go generate; DO NOT EDIT.\n\npackage gen\n\nconst Label = \"bolt\"\n' > gen/label_gen.go"
GO
probe F10-generator go generate ./sample
sha256sum sample/gen/label_gen.go
probe F10-regenerate go generate ./sample
sha256sum sample/gen/label_gen.go
build_and_guard F10-legitimate-generator
git rm -q --cached sample/gen/label_gen.go
mv sample/gen/label_gen.go sample/gen/label.go
build_and_guard F11-nested-generated-dir
git rm -q --cached sample/gen/label.go
mkdir -p gen
mv sample/gen/label.go gen/label.go
build_and_guard F12-root-generated-dir
cat > Taskfile.yml <<'YAML'
version: '3'
tasks:
  lint:
    cmds:
      - 'false'
  test:
    cmds:
      - 'false'
YAML
git add Taskfile.yml
probe F13-task-lint-failure bash "$hook"
probe F14-task-explicit-skip env SKIP_KIT_TESTS=1 bash "$hook"
printf '%s\n' '{"tool_input":{"file_path":"sample/gen/label.go"}}' | probe F15-agent-generated-file bash "$guard" pre-edit
printf '%s\n' '{"tool_input":{"file_path":"gen/label.go"}}' | probe F16-agent-root-generated-file bash "$guard" pre-edit
printf '%s\n' '{"tool_input":{"file_path":"product.go"}}' | probe F17-agent-normal-file bash "$guard" pre-edit
printf '%s\n' '{"tool_input":{"command":"git push origin main"}}' | probe F18-agent-protected-push bash "$guard" pre-bash
printf '%s\n' '{"tool_input":{"command":"git status"}}' | probe F19-agent-benign-command bash "$guard" pre-bash
mkdir -p .git/min-path
for cmd in bash git grep python3; do
  ln -s "$(command -v "$cmd")" ".git/min-path/$cmd"
done
probe F20-task-missing env PATH="$PWD/.git/min-path" bash "$hook"
printf '%s\n' '{' | probe F21-agent-malformed-json bash "$guard" pre-edit
cat > product_test.go <<'GO'
package pilot

import "testing"

func TestProductPreservesSKU(t *testing.T) {
	if got := Product().SKU; got != "bolt" {
		t.Fatalf("SKU = %q, want bolt", got)
	}
}
GO
probe F22-complete-oracle go test -race ./...
sed -i 's/, SKU: "bolt"//' product.go
probe F23-partial-oracle go test -race ./...
rg -n 'SKU =' .git/probe.log
```
