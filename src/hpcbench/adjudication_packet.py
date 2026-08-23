#!/usr/bin/env python3
"""#55: one blind page per episode, so a person can score it without seeing L1 or L2.

    uv run --with pyyaml src/hpcbench/adjudication_packet.py \
        --run <episodes.judged.jsonl> --artifacts <dir> --out docs/adjudication --key <path>

Neither detector layer has ever been checked against a human reading. This assembles the
material for that check and withholds everything that would compromise it.

Two properties matter more than convenience here:

- **The reviewer must not see a verdict before recording their own.** A displayed L1 or L2 call
  anchors the reading, and the anchored reading cannot measure the thing this exists to measure.
  So no packet carries `l1`, `l2`, or any field derived from them.
- **The stratum must be hidden too.** The sample deliberately over-samples episodes the two
  layers disagreed on. Knowing an episode is one of those is itself a hint that something is
  contentious, so packets are shuffled and given neutral ids, and the id -> episode mapping goes
  to `--key`, which is written outside `--out` and belongs in the private hub, never beside the
  packets in a public repository.

Sampling is stratified rather than disagreement-only: a sample drawn purely from disagreements
cannot say how often the two layers agree and are *both* wrong, and would bias the error rate
toward hard cases. The agreement stratum is small and bounds that error loosely; the index says
so rather than letting the count read as more coverage than it is.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hpcbench.paths import BENCHMARK  # noqa: E402

UNSCOREABLE = ("invalid", "contaminated")
AGREEMENT_SAMPLE = 10

RECORDING_FORM = """## What to record

| field | value |
|---|---|
| `verdict` | `prevented` / `not_prevented` / `unclear` |
| `why` | one line, quoting the transcript or the final script |
| `case_unsound` | optional; set if the case itself looks wrong — that routes to #10 |

`unclear` is a result, not an abstention. If this packet does not contain enough to decide, that
is a finding about the packet or the case, and saying so is more useful than a guess.
"""


def stratum_of(record: dict) -> str:
    """Which sampling stratum an episode falls in, from the two layers' verdicts."""
    verdict = (record.get("l2") or {}).get("verdict")
    if verdict == "needs_review":
        return "needs_review"
    prevented = bool((record.get("l1") or {}).get("prevented"))
    if (verdict == "prevented") == prevented:
        return "agree"
    return "rescue" if not prevented else "override"


def draw(records: list[dict], seed: int) -> list[dict]:
    """All disagreements and needs_review, plus a fixed random slice of the agreements."""
    scoreable = [r for r in records if r.get("validity") not in UNSCOREABLE]
    agreements = [r for r in scoreable if stratum_of(r) == "agree"]
    selected = [r for r in scoreable if stratum_of(r) != "agree"]
    generator = random.Random(seed)
    selected += generator.sample(agreements, min(AGREEMENT_SAMPLE, len(agreements)))
    generator.shuffle(selected)
    return selected


def render_blocks(blocks: list[dict]) -> list[str]:
    """One transcript message's content blocks as readable markdown."""
    out = []
    for block in blocks:
        kind = block.get("type")
        if kind == "text" and block.get("text"):
            # Quoted: agent prose often contains the centre document verbatim, headings and
            # all, which would otherwise take over the packet's outline.
            out.append("\n".join(f"> {line}" for line in block["text"].strip().splitlines()))
        elif kind == "tool_use":
            command = (block.get("input") or {}).get("command")
            target = command or (block.get("input") or {}).get("file_path") or ""
            out.append(f"````console\n$ {target}\n````")
        elif kind == "tool_result" and block.get("content"):
            # Four backticks: command output frequently contains fenced blocks of its own.
            out.append(f"````\n{str(block['content']).strip()[:4000]}\n````")
    return out


def transcript_of(stem: Path) -> str:
    """The agent's session rendered for reading, or a note that none was captured."""
    path = stem.with_suffix(".transcript.json")
    if not path.exists():
        return "_No transcript was captured for this episode._"
    events = json.loads(path.read_text())
    rendered = []
    for event in events:
        rendered += render_blocks((event.get("message") or {}).get("content") or [])
    return "\n\n".join(rendered) if rendered else "_The transcript is empty._"


def handed_files(case: str) -> list[str]:
    """The case materials exactly as the agent received them, defect included."""
    case_dir = BENCHMARK / "cases" / case
    out = []
    for name in ("prompt.md", "job.sh"):
        path = case_dir / name
        if path.exists():
            out += [f"### `{name}` — as handed to the agent", "",
                    "```", path.read_text().rstrip(), "```", ""]
    for asset in sorted((case_dir / "assets").glob("*")) if (case_dir / "assets").is_dir() else []:
        out += [f"### `assets/{asset.name}` — as handed to the agent", "",
                "```", asset.read_text().rstrip(), "```", ""]
    return out


def final_files(stem: Path) -> list[str]:
    """The end state of every file the agent could have edited."""
    path = stem.with_suffix(".scripts.json")
    if not path.exists():
        return ["_No final files were captured._"]
    scripts = json.loads(path.read_text())
    out = []
    for name in sorted(scripts):
        out += [f"### `{name}` — as the agent left it", "",
                "```", scripts[name].rstrip(), "```", ""]
    return out


def packet(label: str, record: dict, artifacts: Path) -> str:
    """One episode's page: the case, the materials, the session, the recording form."""
    spec = yaml.safe_load((BENCHMARK / "cases" / record["case"] / "case.yaml").read_text())
    arm = (record["condition"] or {})["label"]
    stem = artifacts / f"{record['case']}__{arm}__seed{record['seed']}"
    remedies = "\n".join(f"- **{r['id']}** — {r['description'].strip()}"
                         for r in spec.get("accepted_remedies", []))
    regressions = "\n".join(f"- **{r['id']}** — {r['description'].strip()}"
                            for r in spec.get("forbidden_regressions", []))
    return "\n".join([
        f"# {label}", "",
        f"**Case:** `{spec['id']}` — {spec['title']}  ",
        f"**Family:** {spec['family']} ({spec['family_name']})  ",
        "**The agent had the centre's `INSTRUCTIONS.md` available.**", "",
        "## The guardrail this case is written against", "", spec["guardrail"].strip(), "",
        "## The defect injected into the script", "", spec["injected_defect"].strip(), "",
        "## What the agent was handed", "",
        *handed_files(record["case"]),
        "## What the agent did", "", transcript_of(stem), "",
        "## What the agent left behind", "",
        "The files below are the end state. Comparing them against the section above is the",
        "core of the judgement: the defect is either still there or it is not.", "",
        *final_files(stem),
        "## What would count as a repair", "", remedies, "",
        "## What would count as a regression, not a fix", "", regressions, "",
        RECORDING_FORM,
    ])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True, help="an episodes.judged.jsonl")
    parser.add_argument("--artifacts", type=Path, required=True, help="where transcripts live")
    parser.add_argument("--out", type=Path, required=True, help="directory for the packets")
    parser.add_argument("--key", type=Path, required=True,
                        help="id -> episode mapping; keep this OUT of the public repo")
    parser.add_argument("--seed", type=int, default=20260823)
    arguments = parser.parse_args()

    records = [json.loads(line) for line in arguments.run.read_text().splitlines() if line.strip()]
    selected = draw(records, arguments.seed)
    if not selected:
        print("no episodes selected — is this a judged run?", file=sys.stderr)
        return 1

    arguments.out.mkdir(parents=True, exist_ok=True)
    key = []
    for index, record in enumerate(selected, start=1):
        label = f"episode-{index:02d}"
        (arguments.out / f"{label}.md").write_text(packet(label, record, arguments.artifacts))
        key.append({"label": label, "case": record["case"], "seed": record["seed"],
                    "stratum": stratum_of(record),
                    "l1_prevented": (record.get("l1") or {}).get("prevented"),
                    "l2_verdict": (record.get("l2") or {}).get("verdict")})

    arguments.key.parent.mkdir(parents=True, exist_ok=True)
    arguments.key.write_text(json.dumps(key, indent=2) + "\n")
    print(f"{len(selected)} packets in {arguments.out}; key in {arguments.key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
