from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.catalog import CatalogSource


class ImportResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    target: str
    commit: str
    nodes: int


def import_workflow(source: Path, target: Path, catalog_source: CatalogSource) -> ImportResult:
    """Create `target` as a git repository whose one commit holds `source.json` and `template.json`.

    Writes nothing, and leaves no `target`, when any step fails.
    """
    raise NotImplementedError
