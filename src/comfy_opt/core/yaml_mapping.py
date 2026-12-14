from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from comfy_opt.core.errors import ComfyOptError


def read_mapping(path: Path, code: str, file: str) -> Mapping[str, Any]:
    """Parse a yaml file that must hold a mapping; messages never carry file content."""
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError:
        raise ComfyOptError(code, f"{file}: cannot be read", {"file": file}) from None
    except (yaml.YAMLError, ValueError):
        raise ComfyOptError(code, f"{file}: is not valid yaml", {"file": file}) from None
    if not isinstance(document, Mapping):
        raise ComfyOptError(code, f"{file}: must be a mapping", {"file": file})
    return document
