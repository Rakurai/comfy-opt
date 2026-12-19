"""Helpers for tests that edit a project's files and run the file checks."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import yaml

from comfy_opt.core.checks import Finding, FindingTarget
from tests.support.targets import load_yaml, t2i_project

LONG_TEXT = "A sentence that keeps going and going so it reads as prose. " * 8


def fresh_target(tmp_path: Path) -> Path:
    """A project holding the text-to-image fixture: node 3 is the sampler."""
    return t2i_project(tmp_path)


def write_yaml(path: Path, document: Mapping[str, Any]) -> None:
    path.write_text(yaml.safe_dump(dict(document), sort_keys=False))


def write_goal(target: Path, **changes: Any) -> None:
    """Replace `goal.yaml` with a valid one whose top-level keys `changes` add or replace."""
    document: dict[str, Any] = {
        "task_type": "text_to_image",
        "axes": [{"name": "placeholder_axis", "description": "What good looks like", "weight": 1}],
    }
    document.update(changes)
    write_yaml(target / "goal.yaml", document)


def set_policy(
    target: Path, *, primary_metric: str | None = None, frozen: list[Any] | None = None
) -> None:
    path = target / "clo" / "policy.yaml"
    document = load_yaml(path)
    if primary_metric is not None:
        document["objective"]["primary_metric"] = primary_metric
    if frozen is not None:
        document["platform_policy"]["tuning"]["frozen"] = frozen
    write_yaml(path, document)


def set_platform_policy(target: Path, **settings: Any) -> None:
    """Set keys of the policy's `platform_policy` block, as an operator would."""
    path = target / "clo" / "policy.yaml"
    document = load_yaml(path)
    document["platform_policy"].update(settings)
    write_yaml(path, document)


def edit_workflow(target: Path, mutate: Callable[[dict[str, Any]], None]) -> None:
    path = target / "workflow.json"
    workflow = json.loads(path.read_text())
    mutate(workflow)
    path.write_text(json.dumps(workflow, indent=2) + "\n")


def set_input(target: Path, node_id: str, **values: Any) -> None:
    """Set inputs of a node in the project's workflow."""
    edit_workflow(target, lambda workflow: workflow[node_id]["inputs"].update(values))


def drop_input(target: Path, node_id: str, key: str) -> None:
    edit_workflow(target, lambda workflow: workflow[node_id]["inputs"].pop(key))


def add_node(target: Path, node_id: str, class_type: str, inputs: Mapping[str, Any]) -> None:
    """Add a node to the project's workflow."""
    node = {"class_type": class_type, "inputs": dict(inputs)}
    edit_workflow(target, lambda workflow: workflow.update({node_id: node}))


def add_image_loader(
    target: Path, node_id: str = "10", image: str = "example.png", class_type: str = "LoadImage"
) -> None:
    add_node(target, node_id, class_type, {"image": image})


def place_image(target: Path, relative: str = "input/ref.png") -> None:
    path = target / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG not a real image")


def rules(findings: Iterable[Finding]) -> list[str]:
    return sorted(f.rule for f in findings)


def sole(findings: Iterable[Finding]) -> Finding:
    found = list(findings)
    assert len(found) == 1, [f.model_dump() for f in found]
    return found[0]


def target_of(
    file: str | None = None, node_id: str | None = None, key: str | None = None
) -> FindingTarget:
    return FindingTarget(file=file, node_id=node_id, key=key)
