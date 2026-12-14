"""R5 and R6: import writes the setup brief and the scaffold for reference bindings."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from comfy_opt.core.bindings import Bindings, load_bindings
from comfy_opt.core.checks import check_target
from comfy_opt.core.goal_files import load_goal
from comfy_opt.setup_brief import write_input_scaffold, write_setup_brief
from tests.support.targets import git, import_t2i

pytestmark = pytest.mark.usefixtures("isolated_git")

SETUP_STEPS = {
    "inspect the template": "template.json",
    "inspect the surfaces": "surfaces/",
    "author the goal": "goal.yaml",
    "set freezes": "clo/policy.yaml",
    "author the trusted sidecar": "goal.trusted.yaml",
    "write the bindings file": "bindings.yaml",
    "place reference images": "input/",
}

MODEL_FAMILIES = (
    "flux",
    "sdxl",
    "sd1.5",
    "sd 1.5",
    "sd3",
    "stable diffusion",
    "wan",
    "qwen",
    "hunyuan",
)


def test_import_commits_the_setup_brief_at_the_target_root(tmp_path: Path) -> None:
    target, _ = import_t2i(tmp_path)

    assert (target / "AGENTS.md").is_file()
    assert "AGENTS.md" in git(target, "ls-tree", "-r", "--name-only", "HEAD").split()
    assert git(target, "status", "--porcelain") == ""


@pytest.mark.parametrize(("step", "pointer"), SETUP_STEPS.items(), ids=SETUP_STEPS)
def test_the_brief_points_to_the_file_for_each_setup_step(
    tmp_path: Path, step: str, pointer: str
) -> None:
    target, _ = import_t2i(tmp_path)

    assert pointer in (target / "AGENTS.md").read_text(encoding="utf-8"), step


def test_the_brief_names_no_model_family(tmp_path: Path) -> None:
    target, _ = import_t2i(tmp_path)
    words = re.sub(r"[^a-z0-9. ]+", " ", (target / "AGENTS.md").read_text().lower())

    named = [f for f in MODEL_FAMILIES if re.search(rf"\b{re.escape(f)}\b", words)]
    assert named == []


def test_import_creates_the_input_directory_and_keeps_it_in_the_baseline(tmp_path: Path) -> None:
    target, _ = import_t2i(tmp_path)

    assert (target / "input").is_dir()
    assert "input/.gitkeep" in git(target, "ls-tree", "-r", "--name-only", "HEAD").split()


def test_the_scaffolded_bindings_file_loads_as_no_bindings_and_shows_the_entry_shape(
    tmp_path: Path,
) -> None:
    target, _ = import_t2i(tmp_path)
    text = (target / "bindings.yaml").read_text(encoding="utf-8")

    assert load_bindings(target) == Bindings()
    assert "bindings.yaml" in git(target, "ls-tree", "-r", "--name-only", "HEAD").split()
    assert {"slot", "image", "purpose"} <= set(re.findall(r"[a-z]+", text))


def test_the_scaffolded_goal_shows_how_to_declare_slots_and_still_declares_none(
    tmp_path: Path,
) -> None:
    target, _ = import_t2i(tmp_path)

    assert "input_slots" in (target / "goal.yaml").read_text(encoding="utf-8")
    assert load_goal(target).goal.input_slots == ()


def test_a_freshly_imported_target_reports_no_findings(tmp_path: Path) -> None:
    target, result = import_t2i(tmp_path)

    assert result.findings == ()
    assert check_target(target) == ()


def test_writing_the_brief_returns_its_path(tmp_path: Path) -> None:
    assert write_setup_brief(tmp_path) == ["AGENTS.md"]
    assert (tmp_path / "AGENTS.md").is_file()


def test_writing_the_input_scaffold_returns_the_paths_it_wrote(tmp_path: Path) -> None:
    written = write_input_scaffold(tmp_path)

    assert sorted(written) == ["bindings.yaml", "input/.gitkeep"]
    assert all((tmp_path / path).is_file() for path in written)
