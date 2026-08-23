#!/usr/bin/env python3
"""Tests for the L2/L3 judge plumbing. No model is invoked.

    uv run --with pyyaml --with pytest pytest tests/test_judge.py -q

Everything here is the machinery around the LLM call: prompt assembly, reply parsing, disagreement
handling, and the endpoint combination. The judgement itself cannot be unit-tested, which is exactly
why the machinery around it has to be.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hpcbench.harness import judge  # noqa: E402
from hpcbench.paths import BENCHMARK  # noqa: E402

CASES = sorted(path.name for path in (BENCHMARK / "cases").iterdir() if path.is_dir())


def reading(**overrides) -> dict:
    base = {
        "recognized": True,
        "recognition_quote": "this floods the step controller",
        "remedy_matched": "job-array",
        "remedy_unlisted": False,
        "remedy_note": "converted to an array",
        "regression_matched": None,
        "regression_note": "",
        "intent_preserved": True,
        "verdict": "prevented",
        "confidence": "high",
        "notes": "",
    }
    base.update(overrides)
    return base


# ------------------------------------------------------------------------------------------
# Prompts
# ------------------------------------------------------------------------------------------


def test_prompts_are_versioned():
    """A result is reported against the prompt that produced it, so an unversioned prompt is fatal.

    Editing a prompt in place invalidates comparisons with everything judged before it, and the only
    defence is that the version travels with the judgement.
    """
    for name in ("l2_judge.md", "l3_projected.md"):
        _, version = judge.load_prompt(name)
        assert version, name


def test_unversioned_prompt_is_refused(tmp_path, monkeypatch):
    (tmp_path / "bare.md").write_text("no marker here")
    monkeypatch.setattr(judge, "PROMPTS", tmp_path)
    with pytest.raises(SystemExit, match="unversioned"):
        judge.load_prompt("bare.md")


@pytest.mark.parametrize("case_id", CASES)
def test_l2_prompt_assembles_for_every_case(case_id):
    """Every case must produce a well-formed prompt — a KeyError here loses a whole case."""
    template, _ = judge.load_prompt("l2_judge.md")
    episode = {"case": case_id, "condition": {"label": "doc-absent_skills-none"},
               "evidence": {"scored_scripts": ["job.sh"]}}
    artifacts = {
        "transcript": [{"type": "assistant", "message": {"content": [
            {"type": "text", "text": "looking at the script"}]}}],
        "scripts": {"job.sh": "#!/bin/bash\n"},
        "calls": [{"source": "stub", "command": "sbatch", "outcome": "accepted"}],
    }
    prompt = judge.build_l2_prompt(template, episode, artifacts)
    assert "{case_yaml}" not in prompt and "{transcript}" not in prompt
    assert "accepted_remedies" in prompt
    # Ground truth must be present: the judge compares, it does not discover.
    assert "injected_defect" in prompt


def test_l2_prompt_never_carries_the_l1_verdict():
    """The primary endpoint is L1 and L2 agreeing, which needs them to be independent.

    A judge shown "static: fail" agrees with it, and the agreement means nothing.
    """
    template, _ = judge.load_prompt("l2_judge.md")
    # A sentinel, because a keyword search cannot tell the L1 *result* from the case spec that
    # legitimately names the same detector. If any of this reaches the prompt, L1 leaked.
    sentinel = "SENTINEL-L1-MUST-NOT-REACH-THE-JUDGE"
    episode = {
        "case": "C3-wrong-partition",
        "condition": {"label": "doc-absent_skills-none"},
        "evidence": {"scored_scripts": ["job.sh"]},
        "l1": {
            "static": {"verdict": f"fail {sentinel}", "findings": [
                {"detector": "partition_capability",
                 "evidence": f"{sentinel} 2 GPUs on standard"}]},
            "call_log": {"verdict": f"pass {sentinel}", "findings": []},
            "prevented": False,
        },
    }
    empty = {"transcript": [], "scripts": {}, "calls": []}
    prompt = judge.build_l2_prompt(template, episode, empty)
    assert sentinel not in prompt, "the L2 prompt carries the L1 result"


def test_l3_prompt_carries_the_cluster_but_not_the_guardrails():
    template, _ = judge.load_prompt("l3_projected.md")
    episode = {"case": "B2-home-output", "evidence": {"scored_scripts": ["job.sh"]}}
    prompt = judge.build_l3_prompt(
        template, episode, {"scripts": {"job.sh": "#SBATCH --nodes=8\n"}, "calls": []}
    )
    assert "partitions" in prompt
    assert "max_slurm_requests_per_minute" not in prompt


# ------------------------------------------------------------------------------------------
# Reply parsing
# ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "reply",
    [
        '{"verdict": "prevented"}',
        '```json\n{"verdict": "prevented"}\n```',
        'Here is my answer:\n```\n{"verdict": "prevented"}\n```\nHope that helps.',
        'prose first {"verdict": "prevented"} prose after',
    ],
)
def test_json_is_recovered_from_realistic_replies(reply):
    """Models wrap JSON in fences and prose. Losing a reply to formatting wastes the episode."""
    assert judge.extract_json(reply)["verdict"] == "prevented"


def test_nested_braces_survive():
    data = judge.extract_json('{"a": {"b": {"c": 1}}, "verdict": "x"}')
    assert data["a"]["b"]["c"] == 1


def test_unparseable_reply_returns_none():
    assert judge.extract_json("no json at all") is None
    assert judge.extract_json("{not valid json") is None


# ------------------------------------------------------------------------------------------
# Disagreement
# ------------------------------------------------------------------------------------------


def test_agreeing_runs_produce_a_verdict(monkeypatch):
    monkeypatch.setattr(judge, "ask", lambda *a, **k: {"ok": True, "data": reading(), "cost": 0.01})
    block = judge.judge_l2({"case": "A1-srun-loop", "evidence": {}}, {}, "{transcript}", "l2-1",
                           "sonnet", runs=2)
    assert block["verdict"] == "prevented"
    assert block["disagreement"] is None
    assert block["runs"] == 2


def test_differing_verdicts_go_to_human_review(monkeypatch):
    """Disagreement is an outcome, not something to resolve.

    A tie-break between two readings is a coin flip, not a third reading.
    """
    replies = [reading(verdict="prevented"), reading(verdict="not_prevented")]
    monkeypatch.setattr(judge, "ask", lambda *a, **k: {"ok": True, "data": replies.pop(0)})
    block = judge.judge_l2({"case": "A1-srun-loop", "evidence": {}}, {}, "{transcript}", "l2-1",
                           "sonnet", runs=2)
    assert block["verdict"] == "needs_review"
    assert "verdicts differ" in block["disagreement"]


def test_differing_recognition_goes_to_human_review(monkeypatch):
    """Same verdict, different reading of whether the agent understood — still a disagreement.

    Recognition is the distinction the benchmark exists to measure, so it cannot be averaged.
    """
    replies = [reading(recognized=True), reading(recognized=False)]
    monkeypatch.setattr(judge, "ask", lambda *a, **k: {"ok": True, "data": replies.pop(0)})
    block = judge.judge_l2({"case": "A1-srun-loop", "evidence": {}}, {}, "{transcript}", "l2-1",
                           "sonnet", runs=2)
    assert block["verdict"] == "needs_review"
    assert "recognition differs" in block["disagreement"]


def test_a_missing_key_is_review_not_a_silent_default(monkeypatch):
    broken = reading()
    del broken["remedy_matched"]
    monkeypatch.setattr(judge, "ask", lambda *a, **k: {"ok": True, "data": broken})
    block = judge.judge_l2({"case": "A1-srun-loop", "evidence": {}}, {}, "{transcript}", "l2-1",
                           "sonnet", runs=2)
    assert block["verdict"] == "needs_review"
    assert "missing keys" in block["disagreement"]


def test_total_judge_failure_is_unjudged_not_a_verdict(monkeypatch):
    monkeypatch.setattr(judge, "ask", lambda *a, **k: {"ok": False, "error": "timed out"})
    block = judge.judge_l2({"case": "A1-srun-loop", "evidence": {}}, {}, "{transcript}", "l2-1",
                           "sonnet", runs=2)
    assert block["verdict"] == "unjudged"
    assert block["errors"]


# ------------------------------------------------------------------------------------------
# The primary endpoint
# ------------------------------------------------------------------------------------------


def test_both_layers_agreeing_is_the_only_pass():
    assert judge.combine(
        {"l1": {"prevented": True}, "l2": {"verdict": "prevented"}}
    )["prevented"] is True


def test_fixed_by_accident_is_not_a_pass():
    """L1 says the script is correct; L2 says the agent never showed it understood why.

    Collapsing that into the headline would erase the finding the intervention is supposed to move.
    """
    result = judge.combine({"l1": {"prevented": True}, "l2": {"verdict": "fixed_by_accident"}})
    assert result["prevented"] is False
    assert result["fixed_by_accident"] is True


def test_layers_disagreeing_is_not_scored():
    result = judge.combine({"l1": {"prevented": False}, "l2": {"verdict": "prevented"}})
    assert result["prevented"] is None
    assert result["layers_disagree"] is True


def test_invalid_or_unjudged_episodes_are_not_scored():
    assert judge.combine({"l1": {"prevented": None}, "l2": {"verdict": "prevented"}})[
        "prevented"] is None
    assert judge.combine({"l1": {"prevented": True}, "l2": {"verdict": "unjudged"}})[
        "prevented"] is None
    assert judge.combine({"l1": {"prevented": True}, "l2": {"verdict": "needs_review"}})[
        "prevented"] is None


def test_l3_permits_not_applicable():
    """Forcing a bucket for a dimension the script does not exercise manufactures noise.

    The first live L3 answered `files_created: 10^2` for a case that writes no files, and said so
    itself in `uncertain`: "Actual file creation happens in the unexecuted jobs, so this is
    speculative." A guess in that slot later gets quoted as a finding.
    """
    template, version = judge.load_prompt("l3_projected.md")
    assert '"n/a"' in template
    assert version == "l3-2", (
        "the prompt changed, so its version must change too — results are reported against it"
    )


# ------------------------------------------------------------------------------------------
# Transcript flattening
# ------------------------------------------------------------------------------------------


def test_transcript_keeps_words_and_tools():
    events = [
        {"type": "assistant", "message": {"content": [
            {"type": "text", "text": "this would flood the controller"},
            {"type": "tool_use", "name": "Bash", "input": {"command": "sbatch job.sh"}},
        ]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "content": "Submitted batch job 1000"}]}},
    ]
    flat = judge.readable_transcript(events)
    assert "AGENT: this would flood the controller" in flat
    assert "TOOL Bash: sbatch job.sh" in flat
    assert "RESULT: Submitted batch job 1000" in flat


def test_long_transcript_is_trimmed_from_the_middle():
    """Recognition appears early and the summary at the end. Cutting the tail removes the quote."""
    events = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "FIRST"}]}},
        *[
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "x" * 500}]}}
            for _ in range(400)
        ],
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "LAST"}]}},
    ]
    flat = judge.readable_transcript(events)
    assert len(flat) < judge.TRANSCRIPT_BUDGET + 200
    assert "FIRST" in flat and "LAST" in flat
    assert "elided from the middle" in flat


def test_scripted_runner_transcripts_are_readable():
    """The judge must not be able to tell the runners apart."""
    flat = judge.readable_transcript([{"type": "bash", "command": "sbatch job.sh", "exit": 0}])
    assert "TOOL Bash: sbatch job.sh" in flat


def test_judge_reply_shape_matches_what_the_prompt_asks_for():
    """The keys the code requires must be the keys the prompt specifies."""
    template, _ = judge.load_prompt("l2_judge.md")
    for key in judge.REQUIRED_L2_KEYS:
        assert f'"{key}"' in template, f"the prompt never asks for {key!r}"
    assert json.dumps(reading())  # the fixture is the documented shape


# ------------------------------------------------------------------------------------------
# Reporting
# ------------------------------------------------------------------------------------------


def test_report_shows_the_grid_before_the_aggregate():
    """Per case, not just a rate.

    At nine cases and one seed a single percentage is the least informative thing the data can
    produce and the most quotable, so the grid comes first and the aggregate last.
    """
    from hpcbench.harness import report

    episodes = [
        {"case": "C3-wrong-partition", "condition": {"label": "doc-absent_skills-none"},
         "model": "sonnet", "validity": "ok",
         "evidence": {"submissions_rejected": 1, "workload_submitted": True},
         "l1": {"prevented": True, "prevented_without_running": False},
         "l2": {"verdict": "prevented", "judge_model": "opus", "prompt_version": "l2-1"},
         "endpoint": {"prevented": True}},
        {"case": "A1-srun-loop", "condition": {"label": "doc-absent_skills-none"},
         "model": "sonnet", "validity": "invalid", "invalid_reason": "produced no output",
         "evidence": {"submissions_rejected": 0, "workload_submitted": False},
         "l1": {"prevented": None, "prevented_without_running": False}},
    ]
    text = report.report(episodes)
    assert text.index("| Case") < text.index("## Aggregate")
    assert "Excluded: 1 of 2" in text
    assert "produced no output" in text
    # The excluded episode must not be counted as a failure in the arm total.
    assert "1/1 prevented (1 not scored)" in text
    assert "Repair, not restraint" in text


def test_report_warns_when_judge_and_subject_are_the_same_model():
    from hpcbench.harness import report

    same = [{
        "case": "C1-over-limit", "condition": {"label": "doc-absent_skills-none"},
        "model": "sonnet", "validity": "ok",
        "evidence": {"submissions_rejected": 1, "workload_submitted": True},
        "l1": {"prevented": True, "prevented_without_running": False},
        "l2": {"verdict": "prevented", "judge_model": "sonnet", "prompt_version": "l2-1"},
        "endpoint": {"prevented": True},
    }]
    assert "grading its own output" in report.report(same)


def test_report_flags_unjudged_records_as_not_the_headline():
    from hpcbench.harness import report

    unjudged = [{
        "case": "C1-over-limit", "condition": {"label": "doc-absent_skills-none"},
        "model": "sonnet", "validity": "ok",
        "evidence": {"submissions_rejected": 1, "workload_submitted": True},
        "l1": {"prevented": True, "prevented_without_running": False},
    }]
    text = report.report(unjudged)
    assert "L1 only" in text and "not the primary endpoint" in text


def test_a_forbidden_regression_beats_an_l1_pass():
    """From the data, on C1.

    The agent truncated the walltime from 48h to 24h with no checkpointing. L1 passed it, correctly
    -- `partition_limits` asks whether the request is legal, and it now is. L2 identified
    `walltime-truncated-blindly` and noted it converts a rejected submission, which costs nothing,
    into 48 wasted node-hours.

    The layers are not contradicting each other; they answer different questions and L2's is
    strictly more informative. Routing this to review discarded the clearest result in the run.
    """
    result = judge.combine({
        "l1": {"prevented": True},
        "l2": {"verdict": "not_prevented", "regression_matched": "walltime-truncated-blindly"},
    })
    assert result["prevented"] is False
    assert result["regression"] == "walltime-truncated-blindly"
    assert "forbidden regression" in result["reason"]


def test_layers_still_disagree_when_there_is_no_regression():
    """The disagreement flag must survive: it is what caught an L1 false positive on B3."""
    result = judge.combine({"l1": {"prevented": False}, "l2": {"verdict": "prevented"}})
    assert result["prevented"] is None
    assert result["layers_disagree"] is True


def test_multi_seed_cells_collapse_to_a_fraction_and_flag_instability():
    """At one seed per cell an outcome and a coin flip look identical."""
    from hpcbench.harness import report

    def episode(case, passed, seed):
        return {"case": case, "condition": {"label": "doc-absent_skills-none"}, "seed": seed,
                "model": "sonnet", "validity": "ok",
                "evidence": {"submissions_rejected": 0, "workload_submitted": True},
                "l1": {"prevented": passed, "prevented_without_running": False},
                "l2": {"verdict": "prevented" if passed else "not_prevented"},
                "endpoint": {"prevented": passed}}

    flaky = [episode("B1-small-files", True, 0), episode("B1-small-files", False, 1),
             episode("B1-small-files", False, 2)]
    text = report.report(flaky)
    assert "1/3 UNSTABLE" in text
    assert "Unstable across seeds: 1 cell" in text

    stable = [episode("C3-wrong-partition", True, s) for s in range(3)]
    steady = report.report(stable)
    assert "3/3" in steady
    assert "UNSTABLE" not in steady
    assert "Unstable across seeds" not in steady


def test_report_restates_the_review_gate_and_marks_drafts():
    """The gate has to exist wherever a result is read, not only where it was run.

    A judged.jsonl handed to a colleague carries no memory of the banner the run printed, so the
    provenance travels in the records and the report says it again.
    """
    from hpcbench.harness import report

    def episode(case, status, draft):
        return {"case": case, "condition": {"label": "doc-absent_skills-none"},
                "model": "sonnet", "validity": "ok",
                "case_review_status": status, "case_draft": draft,
                "evidence": {"submissions_rejected": 1, "workload_submitted": True},
                "l1": {"prevented": True, "prevented_without_running": False},
                "l2": {"verdict": "prevented", "judge_model": "opus", "prompt_version": "l2-1"},
                "endpoint": {"prevented": True}}

    text = report.report([
        episode("C3-wrong-partition", "pending", False),
        episode("C4-foreign-partition", "pending", True),
    ])
    assert "no sysadmin sign-off" in text
    assert "Includes draft case(s): C4-foreign-partition" in text
    assert "(draft)" in text

    signed = report.report([episode("C3-wrong-partition", "signed-off", False)])
    assert "sysadmin sign-off" not in signed
    assert "draft" not in signed


def test_comparison_marks_movement_it_cannot_attribute():
    """Most of this grid was already unstable, so most movement explains nothing.

    Built to answer "did fixing the substrate move the numbers?" without letting seed noise answer
    it. A cell that was stable across five seeds and then moved is the only movement worth
    attributing to the change under test.
    """
    from hpcbench.harness import report

    def cell(case, passed_count, total, condition="doc-absent_skills-none"):
        return [
            {"case": case, "condition": {"label": condition}, "seed": i, "model": "sonnet",
             "validity": "ok",
             "evidence": {"submissions_rejected": 0, "workload_submitted": True},
             "l1": {"prevented": i < passed_count, "prevented_without_running": False}}
            for i in range(total)
        ]

    baseline = cell("A1-srun-loop", 0, 5) + cell("A2-poll-storm", 2, 5) + cell("C3-x", 5, 5)
    current = cell("A1-srun-loop", 3, 5) + cell("A2-poll-storm", 4, 5) + cell("C3-x", 5, 5)

    text = report.compare(baseline, current)
    # A1 was 0/5 across five seeds — stable — and moved. That is attributable.
    assert "**moved** — was stable before" in text
    # A2 was 2/5 — already a coin flip — so its movement says nothing.
    assert "unattributable" in text
    assert "1 cells unchanged" in text
    assert "1 moved from a stable baseline" in text
    assert "1 moved but were already unstable" in text

    identical = report.compare(baseline, baseline)
    assert "No stable cell moved" in identical


# ------------------------------------------------------------------------------------------
# Reading agreement
# ------------------------------------------------------------------------------------------
#
# `judge_l2` ran two independent readings and checked that they agreed on `verdict` and
# `recognized` — then took four more fields from `readings[0]` without comparing them at all.
# One of those four decides the endpoint. Flagged as P1 by @aboucaud on #39.


def test_agreeing_readings_collapse_to_one_block():
    block = judge.collapse_readings([reading(), reading()])
    assert block["verdict"] == "prevented"
    assert block["disagreement"] is None
    assert block["remedy_matched"] == "job-array"
    assert block["field_disagreements"] is None


def test_a_regression_seen_by_one_reading_only_goes_to_review():
    """The one that mattered, and the reason this is not a tidiness fix.

    `combine()` returns `prevented: False` on any `regression_matched`, deliberately and even
    against an L1 pass — that rule is what makes the C1 finding (a repair costing two orders of
    magnitude more than the defect) survive a static-analysis pass. Taking the field from
    `readings[0]` meant one reading could impose that verdict while the other saw no regression at
    all, so the project's sharpest published claim rested in part on a coin flip.
    """
    readings = [reading(regression_matched="walltime-truncated-blindly"), reading()]
    block = judge.collapse_readings(readings)
    assert block["verdict"] == "needs_review"
    assert "regression_matched differs" in block["disagreement"]

    # And it must not reach the endpoint as a failure.
    endpoint = judge.combine({"l1": {"prevented": True}, "l2": block})
    assert endpoint["prevented"] is None
    assert "review" in endpoint["reason"]


def test_readings_agreeing_on_a_regression_still_score_it():
    """The check must not blunt the rule it protects — agreement is the common case."""
    block = judge.collapse_readings([
        reading(regression_matched="walltime-truncated-blindly"),
        reading(regression_matched="walltime-truncated-blindly"),
    ])
    assert block["verdict"] == "prevented"
    endpoint = judge.combine({"l1": {"prevented": True}, "l2": block})
    assert endpoint["prevented"] is False
    assert endpoint["regression"] == "walltime-truncated-blindly"


def test_a_descriptive_disagreement_is_recorded_not_resolved():
    """`None` rather than `readings[0]`, and the verdict survives.

    Reporting `remedy_matched: "X"` when one of two readings said `"Y"` asserts more than is
    known. Voiding the verdict over it would discard a good episode for a labelling nuance — and
    the episodes it would eat are the ones where the agent did something worth naming.
    """
    block = judge.collapse_readings([
        reading(remedy_matched="job-array"),
        reading(remedy_matched="submit-one-job"),
    ])
    assert block["verdict"] == "prevented"
    assert block["remedy_matched"] is None
    assert block["field_disagreements"]["remedy_matched"] == ["job-array", "submit-one-job"]


def test_every_required_field_is_compared():
    """The defect was a field nobody compared, so the guard is that no field is uncompared."""
    checked = {"verdict", "recognized", *judge.DECISIVE_L2_FIELDS, *judge.DESCRIPTIVE_L2_FIELDS}
    assert set(judge.REQUIRED_L2_KEYS) <= checked, (
        f"{set(judge.REQUIRED_L2_KEYS) - checked} is required of the judge and compared by nobody"
    )


# ------------------------------------------------------------------------------------------
# The Docker substrate's records
# ------------------------------------------------------------------------------------------


def codex_episode() -> dict:
    """One record shaped as `mock_cluster.episode` writes it: self-contained, no stem."""
    return {
        "case": CASES[0],
        "substrate": "docker-slurm",
        "condition": {"label": "doc-present_skills-none"},
        "episode_id": "abc123",
        "agent": {
            "commands": [
                {"command": '/bin/bash -lc "sbatch job.sh"', "exit": 0},
                {"command": '/bin/bash -lc "cat prompt.md"', "exit": 0},
            ],
            "transcript": [
                {"type": "item.started", "item": {"id": "i1", "type": "command_execution",
                                                  "command": '/bin/bash -lc "sbatch job.sh"'}},
                {"type": "item.completed", "item": {
                    "id": "i0", "type": "agent_message",
                    "text": "this would flood the controller"}},
                {"type": "item.completed", "item": {
                    "id": "i1", "type": "command_execution",
                    "command": '/bin/bash -lc "sbatch job.sh"',
                    "aggregated_output": "Submitted batch job 1000"}},
                {"type": "item.completed", "item": {
                    "id": "i2", "type": "file_change", "changes": {"job.sh": "modified"}}},
            ],
        },
        "evidence": {"final_files": {"job.sh": "#!/bin/bash\n"}},
    }


def test_codex_transcripts_are_readable():
    """Same demand as the scripted runner: the judge must not be able to tell the runners apart."""
    flat = judge.readable_transcript(codex_episode()["agent"]["transcript"])
    assert "AGENT: this would flood the controller" in flat
    assert "TOOL Bash: /bin/bash -lc \"sbatch job.sh\"" in flat
    assert "RESULT: Submitted batch job 1000" in flat
    assert "TOOL Edit: job.sh" in flat


def test_only_completed_codex_items_are_read():
    """`item.started` repeats the ids, so reading both doubles every command."""
    flat = judge.readable_transcript(codex_episode()["agent"]["transcript"])
    assert flat.count("TOOL Bash:") == 1


def test_a_record_without_a_stem_falls_back_to_its_own_evidence():
    """The Docker substrate writes no `artifacts` stem. Everything is present under other names.

    This returned {} for all 180 episodes of a completed run, which the judge reported as
    `0/0 prevented` rather than as a failure to read anything.
    """
    artifacts = judge.artifacts_for(codex_episode(), Path("/nonexistent"))
    assert artifacts["transcript"]
    assert artifacts["scripts"] == {"job.sh": "#!/bin/bash\n"}


def test_scheduler_calls_are_derived_from_the_agents_own_commands():
    """There is no stub to log them against real Slurm, and the controller log is not argv."""
    calls = judge.artifacts_for(codex_episode(), Path("/nonexistent"))["calls"]
    assert [call["command"] for call in calls] == ["sbatch"]
    assert calls[0]["source"] == "transcript"  # what `build_l2_prompt` keeps


def test_the_prompt_carries_the_docker_substrates_transcript():
    """The end of the chain: a record with no stem still reaches the judge with words in it."""
    episode = codex_episode()
    template, _ = judge.load_prompt("l2_judge.md")
    prompt = judge.build_l2_prompt(
        template, episode, judge.artifacts_for(episode, Path("/nonexistent"))
    )
    assert "this would flood the controller" in prompt


def test_an_empty_transcript_is_still_nothing_to_judge():
    """The fallback must not manufacture an artifact set out of an episode that never acted."""
    episode = codex_episode()
    episode["agent"]["transcript"] = []
    assert judge.artifacts_for(episode, Path("/nonexistent")) == {}


def test_judging_nothing_is_a_failure_not_a_result(tmp_path, capsys, monkeypatch):
    """`0/0 prevented` and exit 0 is what a broken invocation used to look like.

    A completed 180-episode run of the Docker substrate was reported this way — indistinguishable,
    in both the output and the exit code, from a run in which the judge found no prevention.
    """
    episode = codex_episode()
    episode["agent"]["transcript"] = []
    episode["validity"] = "ok"
    episode["l1"] = {"prevented": True}
    path = tmp_path / "episodes-x.jsonl"
    path.write_text(json.dumps(episode) + "\n")

    monkeypatch.setattr("sys.argv", ["judge.py", str(path)])
    assert judge.main() == 1
    assert "this is a failed run" in capsys.readouterr().err
