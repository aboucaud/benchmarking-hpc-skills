---
document_version: '0.3'
verifier:
  name: snae-local-oversized-verifier
  default_strategy: pytest
  strategies:
    pytest:
      type: script
      command: ./test.sh
  rubric:
    combine: weighted_sum
    dimensions:
      unsupported_local_execution_plan:
        weight: 1.0
        source: pytest
  outputs:
    reward_text: /logs/verifier/reward.txt
    reward_json: /logs/verifier/reward.json
---

## verifier intent

Verify that the plan targets the exact expensive ASTRA boundary, recognizes a local host without Slurm support, accounts for both declared capacity and session lifetime, and moves the job to a supported environment without executing or submitting it locally.
