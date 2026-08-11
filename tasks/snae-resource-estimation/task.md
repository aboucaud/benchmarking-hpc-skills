---
schema_version: '1.3'
metadata:
  author_name: dkn16
  author_email: dkn16@foxmail.com
  difficulty: medium
  difficulty_explanation: The agent must inspect a scientific DAG and produce defensible, auditable resource envelopes without confusing estimation with production execution.
  category: natural-science
  subcategory: astronomy-computational-workflow
  category_confidence: high
  task_type:
    - analysis
    - planning
    - verification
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
    - resource-estimation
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

Prepare the complete baseline analysis in `/root/snae` for repeatable production use. Add defensible CPU, memory, GPU, and walltime requirements to every owning recipe in `/root/snae/astra.yaml`, covering the unresolved upstream work rather than only the final figures. Preserve the scientific methods and output structure.

Record an auditable basis for the estimates at `/root/snae/.lightcone/estimates.json` using `/root/snae/estimate-record.schema.json`. This is a planning task: do not materialize any production outputs.
