from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.catalog import CatalogSource
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.workflow_format import required_node_types, ui_to_api


class ImportResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    target: str
    nodes: int


def import_workflow(source: Path, output: Path, catalog_source: CatalogSource) -> ImportResult:
    """Convert the UI-format workflow `source` to API format and write it to `output`.

    Writes that one file and nothing else, and refuses an `output` that exists.
    """
    if output.exists():
        raise ComfyOptError(
            "target_exists", f"{output} already exists", {"target": str(output)}
        )
    ui = _parse(_read_source(source), source)
    catalog = catalog_source.node_catalog(required_node_types(ui))
    workflow = ui_to_api(ui, catalog)
    try:
        with output.open("x") as file:
            file.write(json.dumps(workflow, indent=2) + "\n")
    except FileExistsError as error:
        raise ComfyOptError(
            "target_exists", f"{output} already exists", {"target": str(output)}
        ) from error
    except OSError as error:
        raise ComfyOptError(
            "internal_error", f"Cannot write {output}: {error}", {"target": str(output)}
        ) from error
    return ImportResult(target=str(output.resolve()), nodes=len(workflow))


def _read_source(source: Path) -> bytes:
    try:
        return source.read_bytes()
    except OSError as error:
        raise ComfyOptError(
            "source_not_found", f"Cannot read {source}: {error}", {"source": str(source)}
        ) from error


def _parse(content: bytes, source: Path) -> dict[str, object]:
    try:
        document = json.loads(content)
    except ValueError as error:
        raise ComfyOptError(
            "invalid_workflow", f"{source} is not valid JSON: {error}", {"source": str(source)}
        ) from error
    if not isinstance(document, dict):
        raise ComfyOptError(
            "invalid_workflow", f"{source} is not a JSON object", {"source": str(source)}
        )
    return document
