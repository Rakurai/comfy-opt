from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from comfy_opt.core.decomposition import decompose

GENERATED_FILES = ("prompts.yaml", "sampler.yaml", "model.yaml", "misc.yaml")


def write_surfaces(target_dir: Path, template: Mapping[str, Any]) -> list[str]:
    """Render `decompose(template)` under `target_dir/surfaces/`; return the written paths.

    Generated files that no longer have entries are removed. Paths are relative to
    `target_dir`, in a stable order.
    """
    surfaces = decompose(template)
    directory = target_dir / "surfaces"
    directory.mkdir(exist_ok=True)
    written: list[str] = []
    for name in GENERATED_FILES:
        path = directory / name
        entries = surfaces.get(name)
        if entries:
            path.write_text(yaml.safe_dump(entries, sort_keys=False, allow_unicode=True))
            written.append(f"surfaces/{name}")
        else:
            path.unlink(missing_ok=True)
    return written
