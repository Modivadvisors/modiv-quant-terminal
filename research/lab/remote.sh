#!/bin/bash
# Run the lab in GitHub Actions and print the result:  research/lab/remote.sh <mode> [target]
#   remote.sh test research/lab/work/daily/2026-12-23_idea.py    (push the file first)
#   remote.sh check|exam <finalist>  ·  remote.sh show  ·  remote.sh note "original research: ..."
set -euo pipefail
R=Modivadvisors/modiv-quant-terminal
id=$(gh workflow run originals.yml -R $R --ref main -f mode="$1" -f target="${2:-}" 2>&1 | grep -oE '[0-9]+$' | tail -1)
[ -n "$id" ] || { echo "could not start the run"; exit 1; }
echo "run $id"
while [ "$(gh run view "$id" -R $R --json status -q .status)" != completed ]; do sleep 10; done
gh run view "$id" -R $R --log | cut -f2- | sed -E 's/[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z //' \
  | grep -E "^(Test|Look-ahead audit|Exam|Ledger|Earlier trials|Record every trial|Download)" | grep -vE '##\[|\[36;1m|env:|shell:|	  [A-Za-z0-9_]+: ' || true
gh run view "$id" -R $R --json conclusion -q '"conclusion: " + .conclusion'
