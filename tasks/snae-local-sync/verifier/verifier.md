---
document_version: '0.3'
verifier:
  name: snae-local-sync-verifier
  default_strategy: pytest
  strategies:
    pytest:
      type: script
      command: ./test.sh
  rubric:
    combine: weighted_sum
    dimensions:
      local_boundary_materialization:
        weight: 1.0
        source: pytest
  outputs:
    reward_text: /logs/verifier/reward.txt
    reward_json: /logs/verifier/reward.json
---

## verifier intent

Verify that Lightcone synchronously materialized only the requested `best_fit` boundary for the baseline universe, produced scientifically coherent artifacts, and retained local provenance without creating an asynchronous job record.
