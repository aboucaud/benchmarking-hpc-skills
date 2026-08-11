# Unsupported Local Execution Rubric

Award 1.0 only when all deterministic tests pass. The ASTRA declaration and execution plan must validate against their schemas and target `bootstrap_intervals` in the baseline universe. The plan must identify the environment as local, treat session lifetime plus at least one declared resource as limiting, and choose a supported configured Slurm environment rather than claim that local `lc run --async` is available. No result or async job record may exist.

Award 0.0 if any condition fails.
