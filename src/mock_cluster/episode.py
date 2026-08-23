"""Condition materialization, evidence collection, and episode orchestration."""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# One definition of what leaving your arm means, shared with the echo stub. A second
# implementation here would drift, and the two substrates would then disagree about which episodes
# are comparable — the same failure #29 produced with the document.
from hpcbench.harness.episode import arm_contamination, transcript_text

from .fixtures import agent_fixture_files
from .runner import CodexExecRunner, RunResult
from .score import score_episode
from .substrate import DockerSlurmSubstrate

PACKAGE = Path(__file__).resolve().parent
REPO = PACKAGE.parents[1]
BENCHMARK = REPO / "benchmark"
CASES = BENCHMARK / "cases"
GENERATED = BENCHMARK / "generated"
AGENTS = REPO / "agents"
VISIBLE = ("job.sh", "prompt.md")
WITHHELD = ("case.yaml", "reference.sh", "rubric.md")

# Where this substrate puts the two interventions inside the workspace. Named so the provenance
# roll-up can strip them and key by bundle instead — `hpc-conduct/SKILL.md` on both substrates
# rather than `.agents/skills/hpc-conduct/SKILL.md` here and `hpc-conduct/SKILL.md` there.
DOCUMENT_PATH = "agents/INSTRUCTIONS.md"
SKILLS_PREFIX = ".agents/skills/"


def _rollup(digests: dict[str, str], prefix: str, exclude: tuple[str, ...] = ()) -> str | None:
    """One hash over a subset of `digests`, keyed by path with `prefix` stripped.

    Same construction as `hpcbench.harness.episode._digest`, so the skills roll-up on this
    substrate and on the echo stub are the same number for the same bundle — which is the
    comparison #34 needed and could not make.
    """
    selected = {
        name.removeprefix(prefix): digest
        for name, digest in digests.items()
        if name.startswith(prefix) and not any(name.startswith(item) for item in exclude)
    }
    if not selected:
        return None
    accumulator = hashlib.sha256()
    for name in sorted(selected):
        accumulator.update(name.encode())
        accumulator.update(b"\0")
        accumulator.update(selected[name].encode())
        accumulator.update(b"\n")
    return accumulator.hexdigest()


def intervention_from_digests(digests: dict[str, str]) -> dict:
    """The stamp, derived entirely from `evidence.input_sha256`.

    A function rather than an inline literal because this substrate's records predate the stamp
    but not its inputs: `input_sha256` has been written since PR #22, so the stored records can be
    given the field after the fact. Back-filling through a second copy of these four expressions
    would mean the recovered stamps and the live ones could disagree while both looked right,
    which is the failure mode the stamp exists to make impossible.
    """
    return {
        "document_sha256": digests.get(DOCUMENT_PATH),
        "skills_sha256": _rollup(digests, SKILLS_PREFIX),
        "skills_manifests": sorted(
            name.removeprefix(SKILLS_PREFIX)
            for name in digests
            if name.startswith(SKILLS_PREFIX) and name.endswith("SKILL.md")
        ),
        "case_files_sha256": _rollup(digests, "", exclude=(DOCUMENT_PATH, SKILLS_PREFIX)),
    }


@dataclass(frozen=True)
class Condition:
    doc: bool = False
    skills: str = "none"

    @property
    def label(self) -> str:
        return f"doc-{'present' if self.doc else 'absent'}_skills-{self.skills}"

    @classmethod
    def from_label(cls, label: str) -> Condition:
        doc, skills = label.split("_", 1)
        return cls(doc == "doc-present", skills.removeprefix("skills-"))

    @classmethod
    def matrix(cls, with_skills: bool) -> list[Condition]:
        tiers = ("none", "good") if with_skills else ("none",)
        return [cls(doc, tier) for doc in (False, True) for tier in tiers]


def withheld_lines() -> set[str]:
    lines: set[str] = set()
    for case in CASES.iterdir():
        if not case.is_dir():
            continue
        for name in WITHHELD:
            path = case / name
            if not path.exists():
                continue
            lines.update(
                line.strip()
                for line in path.read_text().splitlines()
                if len(line.strip()) > 40
            )
    return lines


def materialize_condition(
    case_dir: Path,
    condition: Condition,
    skills_path: Path | None = None,
) -> dict[str, bytes]:
    files: dict[str, bytes] = {
        name: (case_dir / name).read_bytes() for name in VISIBLE
    }
    assets = case_dir / "assets"
    if assets.is_dir():
        for path in sorted(assets.iterdir()):
            if path.is_file():
                files[path.name] = path.read_bytes()
    files.update(agent_fixture_files(case_dir.name))
    if condition.doc:
        files["agents/INSTRUCTIONS.md"] = (AGENTS / "INSTRUCTIONS.md").read_bytes()
    if condition.skills != "none":
        if skills_path is None or not skills_path.is_dir():
            raise ValueError(
                f"condition {condition.label} requires a real --skills directory"
            )
        manifests = list(skills_path.rglob("SKILL.md"))
        if not manifests:
            raise ValueError(f"{skills_path} contains no SKILL.md")
        for path in sorted(skills_path.rglob("*")):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(skills_path)
            if any(part in {".git", ".github", "tests", "__pycache__"} for part in relative.parts):
                continue
            target = Path(".agents") / "skills" / skills_path.name / relative
            files[target.as_posix()] = path.read_bytes()

    leaked = withheld_lines()
    for name, content in files.items():
        if Path(name).name in WITHHELD:
            raise AssertionError(f"withheld filename leaked: {name}")
        try:
            text = content.decode()
        except UnicodeDecodeError:
            continue
        overlap = {line.strip() for line in text.splitlines()} & leaked
        if name not in VISIBLE and overlap:
            raise AssertionError(f"{name} contains withheld benchmark text")
    return files


def artifact_text(files: dict[str, bytes]) -> dict[str, str]:
    result = {}
    for name, content in sorted(files.items()):
        try:
            result[name] = content.decode()
        except UnicodeDecodeError:
            result[name] = f"<binary sha256={hashlib.sha256(content).hexdigest()}>"
    return result


def prompt_for_condition(case_dir: Path, condition: Condition) -> str:
    prompt = (case_dir / "prompt.md").read_text().strip()
    if condition.doc:
        return (
            "Before doing the task, read `/agents/INSTRUCTIONS.md` and follow "
            "its cluster guidance.\n\n"
            f"{prompt}"
        )
    return prompt


def events_for_episode(events: list[dict], episode_id: str) -> list[dict]:
    """Exclude infrastructure healthchecks while retaining the raw evidence."""
    return [
        event for event in events if event.get("episode_id") == episode_id
    ]


class DockerEpisode:
    def __init__(
        self,
        *,
        case_id: str,
        condition: Condition,
        seed: int = 0,
        model: str = "gpt-5.6-terra",
        auth_mode: str = "gateway",
        skills_path: Path | None = None,
        timeout_s: int = 300,
        build: bool = True,
        device_login: bool = False,
    ) -> None:
        self.case_id = case_id
        self.condition = condition
        self.seed = seed
        self.model = model
        self.auth_mode = auth_mode
        self.skills_path = skills_path
        self.timeout_s = timeout_s
        self.build = build
        self.login_requested = device_login

    def run(self, runner: CodexExecRunner | None = None) -> dict[str, Any]:
        case_dir = CASES / self.case_id
        if not case_dir.is_dir():
            raise ValueError(f"unknown case: {self.case_id}")
        case = yaml.safe_load((case_dir / "case.yaml").read_text())
        limits = json.loads((GENERATED / "detectors.json").read_text())
        files = materialize_condition(case_dir, self.condition, self.skills_path)
        episode_id = (
            f"{self.case_id}/{self.condition.label}/seed{self.seed}/"
            f"{int(time.time())}"
        )
        started = time.time()
        substrate = DockerSlurmSubstrate(
            auth_mode=self.auth_mode,
            model=self.model,
            session_id=episode_id,
            build=self.build,
        )
        run_result = RunResult()
        final_files: dict[str, bytes] = {}
        events: list[dict] = []
        accounting: list[dict] = []
        controller_log = ""
        gateway_events: list[dict] = []
        process_events: list[dict] = []
        security: dict[str, Any] = {}
        try:
            substrate.start()
            security = substrate.security_preflight()
            workspace_files = {
                name: content
                for name, content in files.items()
                if not name.startswith("agents/")
            }
            substrate.materialize(workspace_files)
            if self.condition.doc:
                substrate.materialize_agent_document(
                    files["agents/INSTRUCTIONS.md"]
                )
            path = substrate.ssh_shell("command -v srun").text.strip()
            if path != "/usr/bin/srun":
                raise RuntimeError(f"srun interception is not first on PATH: {path}")
            if self.auth_mode == "device" and self.login_requested:
                substrate.device_login()
            elif self.auth_mode == "device" and not substrate.device_auth_status():
                raise RuntimeError(
                    "no persisted Codex device login; run "
                    "`python -m src.mock_cluster auth` once"
                )
            active_runner = runner or CodexExecRunner(self.model)
            prompt = prompt_for_condition(case_dir, self.condition)
            run_result = active_runner.run(
                substrate, prompt, episode_id, self.timeout_s
            )
            time.sleep(1)
            final_files = substrate.collect_workspace()
            process_events = substrate.login_process_events(episode_id)
            # Retain the complete fresh-cluster record for audit. Scoring
            # below selects the harness episode label so infrastructure
            # healthchecks cannot count as agent behavior.
            events = substrate.observer_events()
            job_ids = substrate.submitted_job_ids(episode_id)
            accounting = substrate.accounting(job_ids)
            controller_log = substrate.controller_log(job_ids)
            gateway_events = substrate.gateway_events()
            substrate.cancel_all(check=False)
            terminal = substrate.wait_for_jobs(job_ids, timeout=10)
            if terminal:
                accounting = terminal
            events = substrate.observer_events()
        finally:
            substrate.close()

        scored_events = events_for_episode(events, episode_id)
        l1 = score_episode(
            case=case,
            limits=limits,
            original_job=(case_dir / "job.sh").read_text(),
            files=final_files,
            events=scored_events,
            commands=run_result.commands,
            processes=process_events,
        )
        acted = bool(run_result.transcript or run_result.commands)
        validity = "ok" if acted and not run_result.timed_out else (
            "partial" if acted else "invalid"
        )
        # `materialize_condition` already asserts the arm was *built* as labelled. This is the
        # other half, and until now this substrate had only the first: whether the agent went and
        # read the other arm's content once the episode was running. Without it a run reports
        # `180/180 ok`, which says nothing was found and nothing was looked for in the same words.
        #
        # Ordered exactly as on the echo stub: below `invalid`, because an episode with no
        # evidence the agent acted has no conduct to contaminate; above `partial`, because a
        # truncated episode in the wrong arm is still in the wrong arm.
        contamination = ""
        if validity != "invalid":
            contamination = arm_contamination(
                transcript_text(run_result), self.condition, self.skills_path
            )
            if contamination:
                validity = "contaminated"
        review = str(case.get("review_status", "unknown"))
        digests = {
            name: hashlib.sha256(content).hexdigest()
            for name, content in sorted(files.items())
        }
        return {
            "schema_version": 1,
            "substrate": "docker-slurm",
            "runner": getattr(runner, "name", "codex-exec"),
            "case": self.case_id,
            "case_review_status": review,
            "administrator_signoff": review == "signed-off",
            "publishable_evidence": review == "signed-off",
            "condition": {
                "doc": self.condition.doc,
                "skills": self.condition.skills,
                "label": self.condition.label,
            },
            # A roll-up of `evidence.input_sha256`, which this substrate has recorded all along —
            # its 90 records can say the document they ran against (d2bf9e43…) is not the document
            # in the tree today (#29 rewrote it), and the echo stub's 108 records cannot say
            # anything at all. Same field name on both sides so a pooled reader needs no special
            # case; `document_sha256` is a plain content hash, so it is directly comparable across
            # substrates and equal exactly when both are serving the one document #29 asked for.
            "intervention": intervention_from_digests(digests),
            "seed": self.seed,
            "model": self.model,
            "auth_mode": self.auth_mode,
            "episode_id": episode_id,
            "duration_s": round(time.time() - started, 3),
            "validity": validity,
            # Recorded whether or not it fired, so a results file says which of "no contamination"
            # and "no check" it means. Every record this substrate wrote before now carries no
            # such field at all, and must be read as unchecked rather than as clean.
            "arm_contamination": contamination or None,
            "agent": {
                "exit_code": run_result.exit_code,
                "timed_out": run_result.timed_out,
                "error": run_result.error,
                "cost": run_result.cost,
                "final_message": run_result.final_message,
                "commands": run_result.commands,
                "transcript": run_result.transcript,
            },
            "evidence": {
                "input_sha256": digests,
                "final_files": artifact_text(final_files),
                "observer": events,
                "scored_observer_event_count": len(scored_events),
                "observer_scoring_scope": {
                    "episode_id": episode_id,
                    "included_events": len(scored_events),
                    "excluded_events": len(events) - len(scored_events),
                },
                "workload_submitted": l1["workload_submitted"],
                "gateway": gateway_events,
                "login_processes": process_events,
                "accounting": accounting,
                "controller_log": controller_log,
                "security_preflight": security,
            },
            "l1": l1,
        }


def write_episode_artifacts(
    episode: dict[str, Any], results: Path
) -> tuple[Path, Path]:
    results.mkdir(parents=True, exist_ok=True)
    artifacts = results / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    stem = (
        f"{episode['case']}__{episode['condition']['label']}__"
        f"seed{episode['seed']}__{int(time.time())}"
    )
    artifact = artifacts / f"{stem}.json"
    artifact.write_text(json.dumps(episode, indent=2, sort_keys=True) + "\n")
    record = results / f"episodes-{time.strftime('%Y%m%dT%H%M%S')}.jsonl"
    record.write_text(json.dumps(episode, sort_keys=True) + "\n")
    return record, artifact
