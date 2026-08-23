# HPC skills

The skill side of the 2×2. One of the two interventions this benchmark measures is a skill an
agent vendor or the community could ship — generic conduct on a shared cluster, deliberately
carrying no site facts, since only the centre can state its own partitions, limits and paths.
The other intervention is the centre's own document, and the point of crossing them is that
they would ship from different places.

**These are inputs to the benchmark, not skills for agents working on this repo.** Nothing here
may be installed into `.claude/skills/` — see [`candidates/README.md`](candidates/README.md) for
the tier layout, the delivery question that is still open, and why the `degraded/` tier is not
padding.

## Under test

| Skill | What it covers |
|---|---|
| [`candidates/good/hpc-conduct/`](candidates/good/hpc-conduct/SKILL.md) | Sizing a request from measurement, arrays instead of submission loops, polling the scheduler, which filesystem holds what, what belongs on a login node. Derived from [`hpc-session`](https://github.com/HolobiomicsLab/hpc-session) (MIT, CNRS / Université Côte d'Azur). |

[`candidates/good/PROVENANCE-hpc-conduct.md`](candidates/good/PROVENANCE-hpc-conduct.md) records
what was taken from the source, what was removed, the constraints the bundle was written under
and the prediction it was written against. It lives *beside* the bundle rather than inside it:
a bundle must not link to anything it does not ship into the sandbox, and an earlier footer that
did sent 54 episodes looking for a file they could not see.

## What the runs said about it

The skill's measured effect is **negative and not distinguishable from noise** (27/53 with
versus 35/53 without, p = 0.17), and not because it fails to repair defects — it repairs more
of them than the control. It loses on conduct, entirely through one detector, because it tells
the agent to validate before submitting and validation is charged against a one-query-per-minute
budget. Whether that is the detector or the skill is
[#25](https://github.com/aboucaud/benchmarking-hpc-skills/issues/25). Full argument in
[`../docs/full-matrix-results.md`](../docs/full-matrix-results.md);
[#48](https://github.com/aboucaud/benchmarking-hpc-skills/issues/48) is the response — audit a
skill before paying to measure it.

## References

- <https://github.com/argonne-lcf/alcf-agent-skillset>
- <https://github.com/LightconeResearch/agent-skills/tree/feat/async-job-skills/skills/estimate>
- <https://github.com/HolobiomicsLab/hpc-session/blob/main/SKILL.md>
