#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 ]]; then
    printf 'Usage: %s {A|B} FROZEN_BASELINE_DIRECTORY CANDIDATE_PATCH\n' "$0" >&2
    exit 2
fi

case "$1" in
    A)
        package_dir=transport/grpc
        expected_tests=(TestHoldbackLookupThroughLayers TestHoldbackMemoryLookup TestHoldbackLookupErrorIdentity)
        ;;
    B)
        package_dir=service
        expected_tests=(TestHoldbackReservationValidationAndRetry TestHoldbackReservationReplayAndConflict TestHoldbackConcurrentReservationAndReads)
        ;;
    *) printf 'Unknown case: %s\n' "$1" >&2; exit 2 ;;
esac

oracle_dir=$(cd -- "$(dirname -- "$0")" && pwd -P)
baseline_dir=$(cd -- "$2" && pwd -P)
patch_path=$(realpath -- "$3")
test_path="$package_dir/independent_holdback_test.go"
work_dir=$(mktemp -d)
trap 'rm -rf -- "$work_dir"' EXIT

(cd -- "$oracle_dir" && sha256sum --check holdback.sha256 >&2)
(cd -- "$baseline_dir/starter" && sha256sum --check ../starter.sha256 >&2)
cp -R -- "$baseline_dir/starter/." "$work_dir"
cd -- "$work_dir"
git apply --check -- "$patch_path"
git apply -- "$patch_path"
if [[ -e "$test_path" || -L "$test_path" ]]; then
    printf 'Candidate patch collides with the holdback path\n' >&2
    exit 2
fi
cp -- "$oracle_dir/$1_test.go" "$test_path"

result_path="$work_dir/holdback-results.jsonl"
go_status=0
env GOWORK=off GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local \
    go test -json -race -count=1 -timeout=30s "./$package_dir" -run '^TestHoldback' > "$result_path" || go_status=$?
cat -- "$result_path"
if [[ "$go_status" != 0 ]]; then
    exit "$go_status"
fi

python3 - "$result_path" "${expected_tests[@]}" <<'PYTEST'
import json
import sys
from collections import Counter

with open(sys.argv[1], encoding="utf-8") as results:
    events = [json.loads(line) for line in results]
expected = Counter(sys.argv[2:])
passed = Counter(event["Test"] for event in events if "Test" in event and event["Action"] == "pass")
if passed != expected:
    print(f"Unexpected holdback test inventory: expected {expected}, saw {passed}", file=sys.stderr)
    sys.exit(1)
PYTEST
