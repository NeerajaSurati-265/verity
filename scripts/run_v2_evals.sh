#!/bin/bash
# India rerun, then the four domain characters, on Gemini. Each run stops cleanly on the daily quota and
# prints its resume command (logs in .cache/). Free tier: about 500 requests a day.
cd /data/verity
export GEMINI_MODEL=gemini-3.5-flash-lite GEMINI_MAX_RPM=10 PYTHONPATH=
.venv/bin/python -m evals.run --provider gemini --character verity --classifier both --tag gemini > .cache/eval-india.log 2>&1
for c in gina meera alistair max; do
  .venv/bin/python -m evals.run_domains --character $c --provider gemini --tag gemini > .cache/eval-$c.log 2>&1
done
echo ALL_DONE >> .cache/eval-max.log
