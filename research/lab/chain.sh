#!/bin/bash
# Resumable: downloads what is missing, then builds the panels. Safe to run again after a restart.
cd "$(dirname "$0")/../.." || exit 1
set -a; . ./.env; set +a
PY=${PY:-/home/user/.venvs/mqt/bin/python}; R=engine/.cache/research; export OMP_NUM_THREADS=1
while pgrep -f "fetch.py daily" > /dev/null; do sleep 5; done
$PY research/lab/fetch.py daily && [ -f $R/panel/exam/meta.parquet ] || $PY research/lab/build.py
$PY research/lab/fetch.py halfhour && $PY research/lab/fetch.py news && $PY research/lab/fetch.py halfhour_exam && $PY research/lab/fetch.py news_exam
echo CHAIN_DONE
