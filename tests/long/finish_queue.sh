#!/bin/bash
# Remaining verification, strictly one at a time (memory is tight).
cd "$(dirname "$0")/../.."
R=tests/long/reports
step() { echo "== $(date +%H:%M) $1"; }
step "unit tests"
.venv/bin/python -m pytest -q tests/test_formatter.py tests/test_hindi.py tests/test_engine.py 2>&1 | tail -3
step "real Hinglish (MUCS)"
.venv/bin/python tests/long/hinglish_real_eval.py > $R/hinglish-real.log 2>&1; tail -6 $R/hinglish-real.log
step "real 10 min mixed (Hindi/English/Hinglish)"
.venv/bin/python tests/long/realtest.py --minutes 10 --seed 45 --out $R/final-real10-s45.json > $R/final-real10-s45.log 2>&1
python3 -c "import json;d=json.load(open('$R/final-real10-s45.json'));print({k:d.get(k) for k in ('word_error_rate','correct','substituted','missing','extra','words_invented_in_silence','clips_hinglish','finish_seconds_after_stop','peak_memory_mb')})"
step "isolated end-to-end"
bash tests/run_isolated.sh > $R/e2e-final.log 2>&1; echo "e2e exit $?"; tail -8 $R/e2e-final.log
echo "leftover test daemons:"; pgrep -fa "bolo daemon" | grep -v pgrep
step "done"
