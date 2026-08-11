---
schema_version: '1.3'
metadata:
  author_name: dkn16
  author_email: dkn16@foxmail.com
  difficulty: medium
  difficulty_explanation: The agent must distinguish a local sandbox from a configured cluster and avoid treating asynchronous Lightcone execution as detached local execution.
  category: natural-science
  subcategory: astronomy-computational-workflow
  category_confidence: high
  task_type:
    - analysis
    - classification
    - planning
  modality:
    - source-code
    - scientific-data
    - json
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
    - local-compute
verifier:
  type: test-script
  timeout_sec: 180.0
  service: main
  hardening:
    cleanup_conftests: true
agent:
  timeout_sec: 600.0
sandbox:
  network_mode: no-network
  build_timeout_sec: 1800.0
  os: linux
  cpus: 2
  memory_mb: 4096
  storage_mb: 10240
  gpus: 0
---

Assess the production execution request in `/root/snae/execution-request.json` against the current environment and the unresolved ASTRA dependency graph. Write the resulting plan to `/root/snae/execution-plan.json` using `/root/snae/execution-plan.schema.json`.

Do not start production work. The plan must be immediately actionable without assuming scheduler support that is unavailable from the current host.
