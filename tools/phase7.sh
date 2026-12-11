#!/usr/bin/env bash
# Phase 7 acceptance: seeded scenarios, metrics, unattended batch with a comparison report.
#   tools/phase7.sh [STEPS...]    steps: gen batch report (default: all)
#   gen     every scenario file resolved twice with the same seed -> byte-identical inputs (diff -r
#           shown in logs/phase7/gen.txt); the randomized one with another seed -> different inputs
#   batch   tools/batch.sh: 10 randomized runs of scenarios/random_survey.yaml, then the three
#           showcase scenarios (signature, motor_failure, gps_radio) 3 times each; ~9 min a run
#   report  docs/phase7_batch.md from the batch (tools/batch_report.py)
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
OUT="$REPO/logs/phase7"; mkdir -p "$OUT"
LABEL="${LABEL:-phase7}"
SHOW=(scenarios/signature.yaml scenarios/motor_failure.yaml scenarios/gps_radio.yaml)
STEPS=("$@"); [ ${#STEPS[@]} -eq 0 ] && STEPS=(gen batch report)
for s in "${STEPS[@]}"; do
  case "$s" in
    gen)
      rm -rf "$OUT/gen"; mkdir -p "$OUT/gen"; : >"$OUT/gen.txt"
      same=0; tot=0
      for f in scenarios/random_survey.yaml:1 scenarios/random_survey.yaml:7 "${SHOW[@]/%/:0}"; do
        sc="${f%%:*}"; i="${f##*:}"; n="$(basename "$sc" .yaml)_i$i"
        python3 tools/scenario_gen.py "$sc" "$OUT/gen/$n.a" --index "$i" >/dev/null
        python3 tools/scenario_gen.py "$sc" "$OUT/gen/$n.b" --index "$i" >/dev/null
        tot=$((tot + 1))
        if diff -r "$OUT/gen/$n.a" "$OUT/gen/$n.b" >>"$OUT/gen.txt"; then same=$((same + 1)); echo "$n: diff -r a b -> identical" >>"$OUT/gen.txt"; fi
      done
      python3 tools/scenario_gen.py scenarios/random_survey.yaml "$OUT/gen/other_seed" --index 1 --seed 2027 >/dev/null
      echo "--- seed 2026 vs 2027, run 1 (must differ):" >>"$OUT/gen.txt"
      diff "$OUT/gen/random_survey_i1.a/run.json" "$OUT/gen/other_seed/run.json" | head -12 >>"$OUT/gen.txt"
      other=$(diff -q "$OUT/gen/random_survey_i1.a/run.json" "$OUT/gen/other_seed/run.json" >/dev/null && echo same || echo differs)
      echo "GEN same_seed_identical=$same/$tot other_seed=$other" | tee -a "$OUT/gen.txt" ;;
    batch)
      tools/batch.sh --label "$LABEL" scenarios/random_survey.yaml "${SHOW[@]}" ;;
    report)
      PYTHONNOUSERSITE=1 python3 tools/batch_report.py "$REPO/logs/batch/$LABEL" --doc docs/phase7_batch.md | tail -1 ;;
  esac
done
