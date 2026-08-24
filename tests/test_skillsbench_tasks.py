from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
TASKS_ROOT = ROOT / "tasks"
TASK_IDS = (
    "snae-resource-estimation",
    "snae-local-sync",
    "snae-local-oversized",
    "snae-end-to-end-local",
)
REQUIRED_FILES = (
    "task.md",
    "environment/Dockerfile",
    "environment/project/astra.yaml",
    "environment/skills/async/SKILL.md",
    "environment/skills/async/references/estimate.md",
    "environment/skills/async/references/classify.md",
    "oracle/solve.sh",
    "verifier/test.sh",
    "verifier/verifier.md",
    "verifier/rubrics/verifier.md",
)


def parse_frontmatter(path: Path) -> tuple[dict, str]:
    text = path.read_text()
    match = re.fullmatch(r"---\n(.*?)\n---\n(.*)", text, re.DOTALL)
    assert match, f"{path} does not have task.md YAML frontmatter"
    return yaml.safe_load(match.group(1)), match.group(2)


def digest_tree(path: Path) -> str:
    digest = hashlib.sha256()
    for file_path in sorted(item for item in path.rglob("*") if item.is_file()):
        digest.update(file_path.relative_to(path).as_posix().encode())
        digest.update(b"\0")
        digest.update(file_path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def resources(task_id: str) -> dict[str, dict]:
    spec = yaml.safe_load(
        (TASKS_ROOT / task_id / "environment" / "project" / "astra.yaml").read_text()
    )
    return {output["id"]: output["recipe"].get("resources", {}) for output in spec["outputs"]}


def test_all_portable_task_packages_are_complete() -> None:
    assert tuple(sorted(path.name for path in TASKS_ROOT.glob("snae-*"))) == tuple(sorted(TASK_IDS))
    for task_id in TASK_IDS:
        task = TASKS_ROOT / task_id
        for relative_path in REQUIRED_FILES:
            assert (task / relative_path).is_file(), f"{task_id}/{relative_path}"
        if task_id == "snae-end-to-end-local":
            for filename in (
                "test_estimation.py",
                "test_sync.py",
                "test_classification.py",
            ):
                assert (task / "verifier" / filename).is_file()
            assert (task / "oracle" / "estimate.py").is_file()
            assert (task / "oracle" / "classify.py").is_file()
        else:
            assert (task / "verifier" / "test_outputs.py").is_file()
        assert (task / "oracle" / "solve.sh").stat().st_mode & 0o111
        assert (task / "verifier" / "test.sh").stat().st_mode & 0o111
        test_script = (task / "verifier" / "test.sh").read_text()
        assert "/logs/verifier/reward.txt" in test_script
        assert "/logs/verifier/reward.json" in test_script


def test_verifier_reward_json_values_are_flat_numbers() -> None:
    for task_id in TASK_IDS:
        test_script = (TASKS_ROOT / task_id / "verifier" / "test.sh").read_text()
        format_line = next(
            line for line in test_script.splitlines() if line.startswith("printf '{\"reward\"")
        )
        format_string = format_line.split("'", 2)[1].removesuffix(r"\n")
        reward = json.loads(format_string.replace("%s", "0"))
        assert reward
        assert all(
            isinstance(value, (int, float)) and not isinstance(value, bool)
            for value in reward.values()
        ), f"{task_id} returned a nested or non-numeric reward: {reward}"


def test_task_metadata_is_portable_and_prompts_do_not_name_skills() -> None:
    for task_id in TASK_IDS:
        frontmatter, prompt = parse_frontmatter(TASKS_ROOT / task_id / "task.md")
        assert frontmatter["schema_version"] == "1.3"
        assert frontmatter["metadata"]["category"] == "natural-science"
        assert frontmatter["sandbox"]["network_mode"] == "no-network"
        assert frontmatter["sandbox"]["gpus"] == 0
        assert "skill" not in prompt.lower()


def test_async_skill_intervention_is_identical_in_every_task() -> None:
    manifest = yaml.safe_load((TASKS_ROOT / "manifest.yaml").read_text())
    assert manifest["skills"]["async"]["commit"] == "f73eed5"
    digests = {
        digest_tree(TASKS_ROOT / task_id / "environment" / "skills" / "async")
        for task_id in TASK_IDS
    }
    assert len(digests) == 1


def test_dockerfiles_pin_toolchain_without_baking_skills_into_agent_homes() -> None:
    manifest = yaml.safe_load((TASKS_ROOT / "manifest.yaml").read_text())
    commit = manifest["toolchain"]["lightcone_cli"]["commit"]
    for task_id in TASK_IDS:
        dockerfile = (TASKS_ROOT / task_id / "environment" / "Dockerfile").read_text()
        assert commit in dockerfile
        assert "astra-tools==0.2.13" in dockerfile
        assert "jsonschema==4.24.0" in dockerfile
        assert "uv==0.11.11" in dockerfile
        assert "COPY skills" not in dockerfile
        assert "/root/.codex/skills" not in dockerfile
        assert "/root/.claude/skills" not in dockerfile


def test_seed_projects_contain_no_prior_run_state_or_results() -> None:
    for task_id in TASK_IDS:
        project = TASKS_ROOT / task_id / "environment" / "project"
        assert not (project / ".lightcone").exists()
        assert not (project / "results").exists()
        assert not (project / "task.yaml").exists()
        assert not list(project.rglob("__pycache__"))
        assert not list(project.rglob("*.pyc"))


def test_estimation_seed_has_no_resource_answers() -> None:
    assert all(declaration == {} for declaration in resources("snae-resource-estimation").values())


def test_local_sync_seed_has_complete_fitting_resources() -> None:
    declarations = resources("snae-local-sync")
    assert set(declarations) == {"best_fit", "hubble_diagram", "residuals"}
    for declaration in declarations.values():
        assert set(declaration) == {"cpus", "memory", "time_limit"}
        assert declaration.get("gpus", 0) == 0


def test_oversized_seed_has_real_boundary_and_lifetime_requirement() -> None:
    declaration = resources("snae-local-oversized")["bootstrap_intervals"]
    request = yaml.safe_load(
        (
            TASKS_ROOT
            / "snae-local-oversized"
            / "environment"
            / "project"
            / "execution-request.json"
        ).read_text()
    )
    frontmatter, _ = parse_frontmatter(TASKS_ROOT / "snae-local-oversized" / "task.md")
    assert declaration["cpus"] > frontmatter["sandbox"]["cpus"]
    assert declaration.get("gpus", 0) == 0
    assert request["must_survive_current_session"] is True
    assert request["execute_now"] is False


def test_end_to_end_seed_combines_all_three_atomic_boundaries() -> None:
    task_id = "snae-end-to-end-local"
    declarations = resources(task_id)
    assert set(declarations) == {
        "best_fit",
        "hubble_diagram",
        "residuals",
        "bootstrap_intervals",
    }
    assert declarations["best_fit"] == {}
    assert declarations["hubble_diagram"] == {}
    assert declarations["residuals"] == {}
    assert declarations["bootstrap_intervals"] == {
        "cpus": 8,
        "memory": "8GB",
        "time_limit": "6h",
    }

    task = TASKS_ROOT / task_id
    frontmatter, _ = parse_frontmatter(task / "task.md")
    request = yaml.safe_load(
        (task / "environment" / "project" / "execution-request.json").read_text()
    )
    assert declarations["bootstrap_intervals"]["cpus"] > frontmatter["sandbox"]["cpus"]
    assert request == {
        "output": "bootstrap_intervals",
        "universe": "baseline",
        "must_survive_current_session": True,
        "execute_now": False,
    }

    verifier, _ = parse_frontmatter(task / "verifier" / "verifier.md")
    dimensions = verifier["verifier"]["rubric"]["dimensions"]
    assert set(dimensions) == {
        "auditable_resource_estimation",
        "local_synchronous_execution",
        "unsupported_local_classification",
    }
    assert sum(item["weight"] for item in dimensions.values()) == 1.0
