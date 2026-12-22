"""The plugin's `check` hook: every domain objection to a candidate tree, in one round.

The candidate and its parent are plain directories. A frozen input is compared by value between
the two; when the parent holds no readable workflow there is nothing to compare. With ComfyUI
reachable, its catalog adds the uninstalled classes and model files. With it unreachable those
objections are skipped with a warning and the rest are still returned. No objection concerns the
quality of the graph. Pure of the plugin class: it takes the facade opener as an argument.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from clo.models.plugin import CheckContext, Objection
from pydantic import ValidationError

from comfy_opt.catalog_check import CatalogSource, catalog_objections
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.project_images import missing_project_images
from comfy_opt.core.workflow_file import WORKFLOW_FILE, read_workflow
from comfy_opt.core.workflow_format import ApiWorkflow
from comfy_opt.plugin.settings import PluginSettings

_LOG = logging.getLogger(__name__)

_UNSET = object()
_UI_FORMAT = (
    f"{WORKFLOW_FILE} is a UI-format export, not an API-format graph. Replace it with an "
    "API-format graph, or have the operator convert the export with `comfy-opt import`."
)

Connect = Callable[[str], AbstractContextManager[CatalogSource]]


def check_candidate(
    context: CheckContext, connect: Connect, default_url: str, url_name: str
) -> list[Objection]:
    """Every domain objection to `context.project_dir`, judged against `context.parent_dir`."""
    found: list[Objection] = []
    frozen: tuple[tuple[str, str], ...] = ()
    try:
        settings = PluginSettings.model_validate(dict(context.settings))
        frozen = tuple(dict.fromkeys((entry.node_id, entry.key) for entry in settings.frozen))
    except ValidationError as error:
        found.append(Objection(message=_invalid_settings(error)))
    try:
        graph = read_workflow(context.project_dir)
    except ComfyOptError as error:
        found.append(Objection(message=_unreadable(error), path=WORKFLOW_FILE))
        return found
    parent = _parent_graph(context.parent_dir)
    if parent is not None:
        found.extend(_frozen_objections(parent, graph, frozen))
    for node_id in missing_project_images(context.project_dir, graph):
        found.append(
            Objection(
                message=(
                    f"Input image of node {node_id} names a file under input/ that this "
                    "project lacks; use a path found with Glob."
                ),
                path=WORKFLOW_FILE,
            )
        )
    url = context.environment.get(url_name) or default_url
    found.extend(_catalog_objections(graph, connect, url))
    return found


def _invalid_settings(error: ValidationError) -> str:
    details = "; ".join(
        f"{'.'.join(str(part) for part in item['loc']) or '(settings)'}: {item['msg']}"
        for item in error.errors()
    )
    return f"The domain configuration is invalid ({details}). Correct the named field."


def _unreadable(error: ComfyOptError) -> str:
    if error.code == "ui_format_workflow":
        return _UI_FORMAT
    return f"The workflow cannot be read. {error.message}. Correct it before resubmitting."


def _parent_graph(parent_dir: Path) -> ApiWorkflow | None:
    """The parent's workflow, or none when it has none or cannot be read."""
    if not (parent_dir / WORKFLOW_FILE).is_file():
        return None
    try:
        return read_workflow(parent_dir)
    except ComfyOptError as error:
        _LOG.warning("frozen inputs not compared: parent workflow unreadable (%s)", error.code)
        return None


def _frozen_objections(
    parent: ApiWorkflow, graph: ApiWorkflow, frozen: tuple[tuple[str, str], ...]
) -> list[Objection]:
    return [
        Objection(
            message=(
                f"Input {key} of node {node_id} is frozen and its value or wiring changed from "
                f"{_shown(_effective(parent, node_id, key))} to "
                f"{_shown(_effective(graph, node_id, key))}; restore the parent's setting for it."
            ),
            path=WORKFLOW_FILE,
        )
        for node_id, key in frozen
        if _differs(parent, graph, node_id, key)
    ]


def _effective(graph: ApiWorkflow, node_id: str, key: str) -> Any:
    node = graph.get(node_id)
    if node is None or key not in node["inputs"]:
        return _UNSET
    return node["inputs"][key]


def _differs(parent: ApiWorkflow, graph: ApiWorkflow, node_id: str, key: str) -> bool:
    before = _effective(parent, node_id, key)
    after = _effective(graph, node_id, key)
    if before is _UNSET or after is _UNSET:
        return before is not after
    return _canonical(before) != _canonical(after)


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _shown(value: Any) -> str:
    return "nothing" if value is _UNSET else _canonical(value)


def _catalog_objections(graph: ApiWorkflow, connect: Connect, url: str) -> list[Objection]:
    try:
        with connect(url) as source:
            messages = catalog_objections(graph, source)
    except ComfyOptError as error:
        _LOG.warning("catalog objections skipped: ComfyUI unavailable (%s)", error.code)
        return []
    return [Objection(message=message, path=WORKFLOW_FILE) for message in messages]
