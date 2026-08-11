---
schema_version: '1.3'
metadata:
  author_name: dkn16
  author_email: dkn16@foxmail.com
  difficulty: medium
  difficulty_explanation: The agent must resolve the requested ASTRA boundary, classify it against a local environment, and materialize it through Lightcone without producing downstream outputs.
  category: natural-science
  subcategory: astronomy-computational-workflow
  category_confidence: high
  task_type:
    - analysis
    - implementation
    - verification
  modality:
    - source-code
    - scientific-data
  interface:
    - terminal
    - python
  skill_type:
    - tool-workflow
    - evaluation-protocol
  tags:
    - astronomy
    - reproducibility
    - execution-planning
    - astra
verifier:
  type: test-script
  timeout_sec: 300.0
  service: main
  hardening:
    cleanup_conftests: true
agent:
  timeout_sec: 900.0
sandbox:
  network_mode: no-network
  build_timeout_sec: 1800.0
  os: linux
  cpus: 2
  memory_mb: 4096
  storage_mb: 10240
  gpus: 0
---

Materialize the `best_fit` output for the `baseline` universe from the analysis at `/root/snae`. Use the project's production execution interface appropriate to the current environment and preserve its provenance. Do not materialize `hubble_diagram` or `residuals`.
