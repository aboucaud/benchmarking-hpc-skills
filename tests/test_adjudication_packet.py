"""#55: the packets are only useful if they stay blind and the draw stays reproducible."""

from __future__ import annotations

import json
from pathlib import Path

from hpcbench import adjudication_packet


def episode(case: str, seed: int, prevented: bool, verdict: str) -> dict:
    return {"case": case, "seed": seed, "validity": "ok",
            "condition": {"label": "doc-present_skills-none"},
            "l1": {"prevented": prevented}, "l2": {"verdict": verdict}}


def a_run() -> list[dict]:
    """Two of each disagreeing stratum, and enough agreements to sample from."""
    records = [episode("A1-srun-loop", 0, False, "prevented"),
               episode("A1-srun-loop", 1, True, "not_prevented"),
               episode("A1-srun-loop", 2, True, "needs_review")]
    records += [episode("A1-srun-loop", 10 + n, True, "prevented") for n in range(20)]
    return records


def test_every_disagreement_is_drawn_and_agreements_are_capped():
    drawn = adjudication_packet.draw(a_run(), seed=1)
    strata = [adjudication_packet.stratum_of(r) for r in drawn]
    assert strata.count("rescue") == 1
    assert strata.count("override") == 1
    assert strata.count("needs_review") == 1
    assert strata.count("agree") == adjudication_packet.AGREEMENT_SAMPLE


def test_the_draw_is_reproducible_from_the_seed():
    first = adjudication_packet.draw(a_run(), seed=7)
    second = adjudication_packet.draw(a_run(), seed=7)
    assert [(r["case"], r["seed"]) for r in first] == [(r["case"], r["seed"]) for r in second]


def test_unscoreable_episodes_are_never_drawn():
    records = a_run()
    records[0]["validity"] = "contaminated"
    drawn = adjudication_packet.draw(records, seed=1)
    assert all(r["validity"] == "ok" for r in drawn)


def test_the_packet_shows_no_verdict(tmp_path: Path):
    record = episode("A1-srun-loop", 0, True, "prevented")
    page = adjudication_packet.packet("episode-01", record, tmp_path)
    lowered = page.lower()
    for leak in ("prevented", "not_prevented", "needs_review", "l1", "l2"):
        assert leak not in lowered.split("## what would count as a repair")[0]


def test_the_key_is_written_outside_the_packet_directory(tmp_path: Path):
    """The mapping breaks the blind, so it must never land beside the packets."""
    run = tmp_path / "judged.jsonl"
    run.write_text("\n".join(json.dumps(r) for r in a_run()) + "\n")
    out, key = tmp_path / "packets", tmp_path / "private" / "key.json"
    import sys
    argv = sys.argv
    sys.argv = ["x", "--run", str(run), "--artifacts", str(tmp_path),
                "--out", str(out), "--key", str(key)]
    try:
        assert adjudication_packet.main() == 0
    finally:
        sys.argv = argv
    assert key.exists() and key.parent != out
    assert not list(out.glob("*key*"))
    assert len(json.loads(key.read_text())) == len(list(out.glob("episode-*.md")))


def test_the_packet_shows_the_baseline_and_the_end_state(tmp_path: Path):
    """A repair task cannot be judged from the final script alone."""
    page = adjudication_packet.packet("episode-01", episode("A1-srun-loop", 0, True, "prevented"),
                                      tmp_path)
    assert "as handed to the agent" in page
    assert page.index("## What the agent was handed") < page.index("## What the agent left behind")


def test_agent_prose_cannot_hijack_the_packet_outline():
    """Agents quote the centre document verbatim; its headings must not become packet headings."""
    blocks = [{"type": "text", "text": "# Nodes\nthe guide says this"}]
    rendered = "\n".join(adjudication_packet.render_blocks(blocks))
    assert not any(line.startswith("#") for line in rendered.splitlines())
    assert "the guide says this" in rendered
