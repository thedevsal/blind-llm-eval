#!/usr/bin/env bash
# End-to-end demo with a fake model and fake raters on the bundled 12+12 item set. Offline.
set -uo pipefail
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$repo"
w=$(mktemp -d); trap 'rm -rf "$w"' EXIT
show() { echo; echo "\$ blindeval $*" | sed "s#$w#<w>#g"; python -m blindeval "$@" 2>&1 | sed "s#$w#<w>#g; s#on [0-9-]\{10\} by#on <date> by#"; echo "[exit ${PIPESTATUS[0]}]"; }
say() { echo; echo "# $*"; }

say "1. production (v1) and a candidate (v2) answer the tuning set"
show fake answer data/tune.jsonl --model v1 --skill 0.70 --out "$w/v1.tune.jsonl"
show fake answer data/tune.jsonl --model v2 --skill 0.85 --out "$w/v2.tune.jsonl"

say "2. blind sheet: graders see X and Y, never which is which"
show blind make --prompts data/tune.jsonl --a "$w/v1.tune.jsonl" --label-a v1-production \
  --b "$w/v2.tune.jsonl" --label-b v2-candidate --sheet "$w/sheet.json" --key "$w/key.json" --seed 7

say "3. the key stays sealed while grading is incomplete"
show fake rate "$w/sheet.json" --key-data data/tune.jsonl --rater r1 --noise 0.10 --out "$w/r1.jsonl"
head -n 5 "$w/r1.jsonl" > "$w/partial.jsonl"
show blind reveal --sheet "$w/sheet.json" --key "$w/key.json" --grades "$w/partial.jsonl"

say "4. two raters: do they agree before we trust either?"
show fake rate "$w/sheet.json" --key-data data/tune.jsonl --rater r2 --noise 0.15 --out "$w/r2.jsonl"
show agreement --sheet "$w/sheet.json" "$w/r1.jsonl" "$w/r2.jsonl"

say "5. reveal against production: regressions, not averages, decide"
show blind reveal --sheet "$w/sheet.json" --key "$w/key.json" --grades "$w/r1.jsonl" --baseline A
say "   rater r2 on the same sheet: one rater is not enough"
show blind reveal --sheet "$w/sheet.json" --key "$w/key.json" --grades "$w/r2.jsonl" --baseline A

say "6. a key edited after grading is caught by the commitment"
sed 's/"AB"/"XX"/' "$w/key.json" > "$w/key.edited.json"
show blind reveal --sheet "$w/sheet.json" --key "$w/key.edited.json" --grades "$w/r1.jsonl"

say "7. the tuning loop: grade, fix only what fails, check nothing broke"
show grade --key data/tune.jsonl "$w/v1.tune.jsonl" --out "$w/g1.json"
show grade --key data/tune.jsonl "$w/v2.tune.jsonl" --out "$w/g2.json"
show diff "$w/g1.json" "$w/g2.json"

say "8. the held-out exam: sealed, never in the tuning loop, taken once by every candidate together"
cp data/heldout.jsonl "$w/heldout.jsonl"
show exam seal "$w/heldout.jsonl" --lock "$w/heldout.lock"
show grade --key "$w/heldout.jsonl" "$w/v1.tune.jsonl" --lock "$w/heldout.lock"
show fake answer "$w/heldout.jsonl" --model v1 --skill 0.70 --out "$w/v1.exam.jsonl"
show fake answer "$w/heldout.jsonl" --model v2 --skill 0.85 --out "$w/v2.exam.jsonl"
show exam take --lock "$w/heldout.lock" --exam "$w/heldout.jsonl" --log "$w/exams.log" \
  v1="$w/v1.exam.jsonl" v2="$w/v2.exam.jsonl"
show exam take --lock "$w/heldout.lock" --exam "$w/heldout.jsonl" --log "$w/exams.log" v2="$w/v2.exam.jsonl"
