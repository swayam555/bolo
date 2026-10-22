#!/bin/bash
# Final verification: real speech (2 x 10 min) then synthetic endurance (10/15/20/30 min), all real time.
cd "$(dirname "$0")/../.."
R=tests/long/reports
for seed in 21 33; do
  .venv/bin/python tests/long/realtest.py --minutes 10 --seed $seed --out $R/final-real10-s$seed.json > $R/final-real10-s$seed.log 2>&1
  echo "real 10 min seed $seed: $(python3 -c "import json;d=json.load(open('$R/final-real10-s$seed.json'));print({k:d[k] for k in ('word_error_rate','correct','substituted','missing','extra','words_invented_in_silence','first_text','finish_seconds_after_stop','peak_memory_mb')}, 'no-speech pieces:', len(d['pieces_without_speech']))")"
done
for m in 10 15 20 30; do
  .venv/bin/python tests/long/longtest.py run --minutes $m --seed $m --out $R/final-${m}min.json > $R/final-${m}min.log 2>&1
  echo "synthetic $m min: $(python3 -c "import json;d=json.load(open('$R/final-${m}min.json'));print({k:d[k] for k in ('wer_vs_clean','missing','extra','words_invented_in_silence','rewrite_words_max','text_lag_seconds_p95','finish_seconds_after_stop','peak_memory_mb')})")"
done
