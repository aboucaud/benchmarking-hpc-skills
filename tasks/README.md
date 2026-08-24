# Portable Lightcone skill tasks

This directory contains native SkillsBench task packages for the Lightcone
resource-estimation and execution-classification workflows. These tasks run on
a single local Docker sandbox and deliberately do not require Slurm:

- `snae-resource-estimation` asks for evidence-backed resource declarations for
  the complete unresolved SNAE analysis without materializing production data.
- `snae-local-sync` asks the agent to materialize the small `best_fit` boundary;
  the correct execution mode is synchronous on the local sandbox.
- `snae-local-oversized` asks for an execution plan for a production bootstrap
  boundary that does not fit the sandbox. Because no supported Slurm site is
  present, the plan must move the work instead of proposing local `--async`.
- `snae-end-to-end-local` combines all three behaviors in one realistic
  workflow: estimate unresolved recipes, synchronously materialize only the
  fitting boundary, then relocate the oversized bootstrap boundary without
  executing it. Its verifier reports a weighted score for each stage.

The skill copied into each `environment/skills/async/` directory is benchmark
data. `manifest.yaml` pins its source repository and commit. Keep all copies
byte-identical so each task measures the same intervention.

## Authorship gate

SkillsBench requires `task.md` prompt bodies and `oracle/solve.sh` to be written
by a human task author. The initial files in these packages are runnable design
drafts. A human maintainer must rewrite or explicitly replace those files
before proposing the tasks upstream; ordinary review of generated prose is not
enough to satisfy that upstream authorship rule.

## Run

Install BenchFlow's SkillsBench-compatible CLI, then validate and run one task.
Run the oracle on the same sandbox backend you will use for agents first: it
costs no model calls and exercises the image build, the non-root sandbox user,
and the verifier end to end (each task's oracle must score 1.0):

```bash
uv tool install "benchflow>=0.6.2,<0.7"
bench tasks check --level publication-grade tasks/snae-resource-estimation
bench eval run --tasks-dir tasks/snae-resource-estimation \
  --agent oracle --sandbox docker        # or --sandbox daytona
```

The harness runs agents as an unprivileged user with `HOME=/home/<user>` and
the verifier as root; the Dockerfiles account for that (traversable `/root`,
a shared writable uv cache for the skill's `uvx astra-tools@0.2.13`, and
`~/.lightcone/config.yaml` seeded through `/etc/skel`). Keep those steps when
editing the images.

Use the same model, sandbox, and timeout for the paired agent runs:

```bash
bench eval run --tasks-dir tasks/snae-resource-estimation \
  --agent claude-agent-acp --model MODEL --sandbox docker \
  --skill-mode with-skill \
  --skills-dir tasks/snae-resource-estimation/environment/skills

bench eval run --tasks-dir tasks/snae-resource-estimation \
  --agent claude-agent-acp --model MODEL --sandbox docker \
  --skill-mode no-skill
```

Use `tasks/snae-end-to-end-local` in place of the atomic task path for the
composite end-to-end evaluation. Keep the atomic tasks in the benchmark matrix
so a composite failure can be attributed to estimation, synchronous execution,
or oversized-job classification.

The Docker build needs public network access to install packages pinned by
version or Git commit. The task runtime itself uses `no-network`.
