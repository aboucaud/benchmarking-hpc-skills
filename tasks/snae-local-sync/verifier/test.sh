#!/bin/bash
set +e

mkdir -p /logs/verifier
python3 -m pytest /verifier/test_outputs.py -rA -v \
  > /logs/verifier/output.txt 2>&1
rc=$?
cat /logs/verifier/output.txt

cp -a /root/snae/results/baseline/best_fit /logs/verifier/best_fit 2>/dev/null || true

if [ "$rc" -eq 0 ]; then
  reward=1.0
else
  reward=0.0
fi
printf '%s\n' "$reward" > /logs/verifier/reward.txt
printf '{"reward": %s}\n' "$reward" > /logs/verifier/reward.json
exit 0
