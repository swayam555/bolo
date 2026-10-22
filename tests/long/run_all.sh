#!/bin/bash
# Real-time long dictation runs: 10, 15, 20 and 30 minutes back to back (~80 min).
cd "$(dirname "$0")/../.."
mkdir -p tests/long/reports
for m in 10 15 20 30; do
  .venv/bin/python tests/long/longtest.py run --minutes $m --seed $m --out tests/long/reports/${m}min.json > tests/long/reports/${m}min.log 2>&1
  echo "$m min done: $(python3 -c "import json;d=json.load(open('tests/long/reports/${m}min.json'));print({k:d[k] for k in ('wer_vs_clean','missing','extra','words_invented_in_silence','rewrite_words_max','text_lag_seconds_p95','finish_seconds_after_stop','peak_memory_mb')})")"
done
