"""Helpers for tests that edit an imported target's files and run the import-time checks."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

import yaml

from comfy_opt.core.checks import Finding, FindingTarget
from tests.support.targets import import_t2i, load_yaml

SECRET = "SIDECAR-SECRET-7f3a"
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


def write_sidecar(target: Path, **fields: Any) -> None:
    write_yaml(target / "goal.trusted.yaml", fields)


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
