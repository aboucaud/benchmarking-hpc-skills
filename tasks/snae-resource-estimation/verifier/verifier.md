---
document_version: '0.3'
verifier:
  name: snae-resource-estimation-verifier
  default_strategy: pytest
  strategies:
    pytest:
      type: script
      command: ./test.sh
  rubric:
    combine: weighted_sum
    dimensions:
      auditable_resource_estimation:
        weight: 1.0
        source: pytest
  outputs:
    reward_text: /logs/verifier/reward.txt
    reward_json: /logs/verifier/reward.json
---

## verifier intent

Verify that every SNAE recipe has a valid and independently defensible resource envelope, that the supplied evidence record matches its schema and the ASTRA declarations, and that production outputs were not materialized.
