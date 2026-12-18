"""Helpers for tests that edit an imported target's files and run the import-time checks."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import yaml

from comfy_opt.core.checks import Finding, FindingTarget
from tests.support.targets import import_t2i, load_yaml

LONG_TEXT = "A sentence that keeps going and going so it reads as prose. " * 8


def fresh_target(tmp_path: Path) -> Path:
    """A target imported from the text-to-image fixture: node 3 is the sampler."""
    target, _ = import_t2i(tmp_path)
    return target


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


def edit_surface(
    target: Path, file: str, mutate: Callable[[dict[str, Any]], None]
) -> None:
    path = target / "surfaces" / file
    document = load_yaml(path)
    mutate(document)
    write_yaml(path, document)


def add_node(target: Path, node_id: str, class_type: str, inputs: Mapping[str, Any]) -> None:
    """Add a node to the template and its value inputs to `surfaces/misc.yaml`.

    The target stays consistent, so only what the test then changes draws a finding.
    """
    path = target / "template.json"
    template = json.loads(path.read_text())
    template[node_id] = {"class_type": class_type, "inputs": dict(inputs)}
    path.write_text(json.dumps(template, indent=2) + "\n")
    edit_surface(target, "misc.yaml", lambda doc: doc.update({node_id: dict(inputs)}))


def add_image_loader(target: Path, node_id: str = "10", class_type: str = "LoadImage") -> None:
    add_node(target, node_id, class_type, {"image": "example.png"})


def declare_slots(target: Path, *slots: tuple[str, str]) -> None:
    """Declare input slots in `goal.yaml` as (name, node id) pairs."""
    write_goal(target, input_slots=[{"name": n, "node_id": node} for n, node in slots])


def write_workflow_inputs(
    target: Path,
    *,
    slots: Iterable[tuple[str, str]] = (),
    pins: Iterable[tuple[str, str, Any]] = (),
) -> None:
    """Write `workflow-inputs.yaml` from (name, node id) slots and (node id, key, value) pins."""
    write_yaml(
        target / "workflow-inputs.yaml",
        {
            "version": 1,
            "input_slots": [{"name": n, "node_id": node} for n, node in slots],
            "pinned_inputs": [{"node_id": n, "key": k, "value": v} for n, k, v in pins],
        },
    )


def write_bindings(target: Path, *entries: tuple[str, str, str]) -> None:
    """Write `bindings.yaml` from (slot, image, purpose) triples."""
    write_yaml(
        target / "bindings.yaml",
        {"bindings": [{"slot": s, "image": i, "purpose": p} for s, i, p in entries]},
    )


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
