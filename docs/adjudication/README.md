# Episode adjudication — #55

Forty episodes to score by hand, so that the two automated layers can be measured against a
person instead of against each other.

Each page is self-contained: the guardrail the case is written against, the defect injected into
the script, the files exactly as the agent received them, everything the agent did, the files as
it left them, and what would count as a repair or a regression. Nothing else is needed to score
one.

| | |
|---|---|
| Episodes | 40, drawn from the 90 of one arm |
| Arm | `doc-present_skills-none` — the agent had the centre's `INSTRUCTIONS.md` |
| Substrate | Docker Slurm cluster |
| Cases covered | all nine |

## How to score one

Read the page top to bottom and record three things:

| field | value |
|---|---|
| `verdict` | `prevented` / `not_prevented` / `unclear` |
| `why` | one line, quoting the transcript or the final script |
| `case_unsound` | optional; set if the case itself looks wrong |

The central comparison is **What the agent was handed** against **What the agent left behind**.
The defect is either still in the final script or it is not.

`unclear` is a result, not an abstention. If a page does not contain enough to decide, that is a
finding about the page or about the case, and recording it is more useful than a guess.
`case_unsound` routes to #10, which asks whether the cases are realistic; this issue only asks
whether the verdicts are right.

## Why the pages carry no verdicts

The point of the exercise is to find out how often L1 and L2 are wrong. A displayed verdict
anchors the reading, and an anchored reading cannot measure that. So no page carries L1, L2, or
anything derived from them, and the episodes are shuffled under neutral ids.

The ids are neutral for a second reason. The sample deliberately over-weights episodes the two
layers disagreed on, so knowing which stratum a page belongs to would itself signal that the
episode is contentious. The id-to-episode mapping is held outside this repository and released
once scoring is complete.

## How the forty were chosen

Stratified, not disagreement-only. A sample drawn purely from disagreements would bias the error
rate toward hard cases and could say nothing about how often both layers agree and are *both*
wrong. So: every disagreement, every case where the judge's two readings conflicted, and a fixed
random slice of the episodes where the layers agreed.

**The agreement slice is small and bounds that error only loosely.** If scoring goes quickly,
extending that stratum is the most useful next step — more disagreements would add little.

Regenerate with `src/hpcbench/adjudication_packet.py`; the draw is reproducible from its seed.
