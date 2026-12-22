#!/bin/bash
# Run the lab in GitHub Actions and print the result:  research/lab/remote.sh <mode> [target]
#   remote.sh test research/lab/work/daily/2026-12-23_idea.py    (push the file first)
#   remote.sh check|exam <finalist>  ·  remote.sh show  ·  remote.sh note "original research: ..."
set -euo pipefail
R=Modivadvisors/modiv-quant-terminal
before=$(gh run list -R $R -w originals.yml -L 1 --json databaseId -q '.[0].databaseId // 0')
gh workflow run originals.yml -R $R --ref main -f mode="$1" -f target="${2:-}"
id=$before
for _ in $(seq 30); do
  sleep 3; id=$(gh run list -R $R -w originals.yml -L 1 --json databaseId -q '.[0].databaseId // 0')
  [ "$id" != "$before" ] && break
done
echo "run $id"
while [ "$(gh run view "$id" -R $R --json status -q .status)" != completed ]; do sleep 10; done
gh run view "$id" -R $R --log | cut -f2- | sed -E 's/[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z //' \
  | grep -E "^(Test|Look-ahead audit|Exam|Ledger|Earlier trials|Record every trial|Download)" | grep -vE '##\[|env:|shell:' || true
gh run view "$id" -R $R --json conclusion -q '"conclusion: " + .conclusion'
