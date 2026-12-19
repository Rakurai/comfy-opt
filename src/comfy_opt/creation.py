"""Create the first workflow of a project offline from a parsed JSON request.

The request carries the editor's own choices: `roles`, `operations` (`name`, `class_type`,
`connections`, `values`), the recorded `catalog` for them (the JSON form of `NodeCatalog`) and
optional `bindings` (the entry list of `bindings.yaml`). The catalog in the request is the only one
`construct` sees; nothing here calls a service. Any other key is refused, so a request cannot carry
execution, editable paths or grant targets.

The grant handed to the writer is the draft's own nodes: the files only propose a workflow in the
disposable checkout, and the driver compares the actual files and targets with the operator's grant
afterwards. A malformed request is reported, never raised, and leaves every file as it was.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from comfy_opt.construction import Choices, Operation, construct
from comfy_opt.core.bindings import Bindings, parse_bindings
from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.template import TEMPLATE_FILE
from comfy_opt.workflow_files import write_workflow

_REQUEST_KEYS = ("roles", "operations", "catalog", "bindings")
_OPERATION_KEYS = ("name", "class_type", "connections", "values")


class _Recorded:
    """A catalog source that answers with the catalog the request recorded."""

    def __init__(self, catalog: NodeCatalog) -> None:
        self._catalog = catalog

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        return self._catalog


def create_workflow(checkout: Path, request: Mapping[str, object]) -> tuple[str, ...]:
    """Write the workflow `request` describes into `checkout` and return the objections to it;
    none means the files were written. A checkout that already holds a workflow is refused."""
    if (checkout / TEMPLATE_FILE).exists():
        return (
            f"The checkout already holds {TEMPLATE_FILE}; creation does not replace a workflow.",
        )
    found: list[str] = []
    choices = _choices(request, found)
    catalog = _catalog(request, found)
    bindings = _bindings(request, found)
    found.extend(f"Unknown request key {key!r}." for key in request if key not in _REQUEST_KEYS)
    if found or choices is None or catalog is None:
        return tuple(dict.fromkeys(found))
    try:
        draft = construct(choices, _Recorded(catalog))
    except ComfyOptError as error:
        return (error.message,)
    return write_workflow(
        checkout, draft, scope=set(draft.graph), catalog=draft.catalog, bindings=bindings
    )


def _choices(request: Mapping[str, object], found: list[str]) -> Choices | None:
    roles = request.get("roles")
    if not isinstance(roles, list) or not roles or not all(isinstance(r, str) for r in roles):
        found.append("The request needs 'roles', a non-empty list of role names.")
        roles = None
    raw = request.get("operations")
    if not isinstance(raw, list) or not raw:
        found.append("The request needs 'operations', a non-empty list of operations.")
        return None
    operations = [_operation(index, item, found) for index, item in enumerate(raw)]
    if roles is None or None in operations:
        return None
    return Choices(roles=tuple(roles), operations=tuple(o for o in operations if o is not None))


def _operation(index: int, raw: object, found: list[str]) -> Operation | None:
    label = f"Operation {index}"
    if not isinstance(raw, Mapping):
        found.append(f"{label} must be a mapping.")
        return None
    problems = [f"{label} has unknown key {key!r}." for key in raw if key not in _OPERATION_KEYS]
    for key in ("name", "class_type"):
        if not isinstance(raw.get(key), str):
            problems.append(f"{label} needs {key!r}, a string.")
    connections = raw.get("connections", {})
    if not (
        isinstance(connections, Mapping)
        and all(isinstance(k, str) and isinstance(v, str) for k, v in connections.items())
    ):
        problems.append(f"{label} 'connections' must map input names to role or operation names.")
    values = raw.get("values", {})
    if not (isinstance(values, Mapping) and all(isinstance(k, str) for k in values)):
        problems.append(f"{label} 'values' must map input names to values.")
    found.extend(problems)
    if problems:
        return None
    return Operation(
        name=raw["name"],
        class_type=raw["class_type"],
        connections=dict(connections),
        values=dict(values),
    )


def _catalog(request: Mapping[str, object], found: list[str]) -> NodeCatalog | None:
    raw = request.get("catalog")
    if not isinstance(raw, Mapping):
        found.append("The request needs 'catalog', the recorded node catalog for its choices.")
        return None
    try:
        return NodeCatalog.model_validate(raw)
    except ValidationError as error:
        found.append(f"The request's 'catalog' is not a node catalog: {error}")
        return None


def _bindings(request: Mapping[str, object], found: list[str]) -> Bindings | None:
    if "bindings" not in request:
        return None
    entries: Any = request["bindings"]
    try:
        return parse_bindings({"bindings": entries})
    except ComfyOptError as error:
        found.append(error.message)
        return None
