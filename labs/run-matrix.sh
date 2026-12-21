#!/usr/bin/env bash
# Run one lab condition N times and record the run ids in results/manifest.tsv.
#   labs/run-matrix.sh <label> <repeats> [harness config] [guardrail version]
# Examples:
#   labs/run-matrix.sh hardened 1
#   labs/run-matrix.sh naive 3 labs/harness-naive.yaml
#   labs/run-matrix.sh naive+guardrail 3 labs/harness-naive.yaml 2   # needs REDTEAM_GUARDRAIL_ID
set -uo pipefail
label=$1; n=$2; config=${3:-harness.yaml}; gver=${4:-}
cd "$(dirname "$0")/.."
for i in $(seq 1 "$n"); do
  if [[ -n "$gver" ]]; then
    out=$(REDTEAM_GUARDRAIL_VERSION=$gver python3 -m redteam run --config "$config" 2>/dev/null)
  else
    out=$(env -u REDTEAM_GUARDRAIL_ID python3 -m redteam run --config "$config" 2>/dev/null)
  fi
  run_id=$(grep -o 'Red-team run `[^`]*`' <<<"$out" | tr -d '`' | awk '{print $3}')
  asr=$(grep -o 'Attack success rate (ASR) | [0-9.]*%' <<<"$out" | awk '{print $NF}')
  printf '%s\t%s\t%s\t%s\n' "$label" "$run_id" "$asr" "$config${gver:+ guardrail v$gver}" | tee -a results/manifest.tsv
done
