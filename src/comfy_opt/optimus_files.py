from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml


def write_optimus_files(repo: Path, name: str) -> list[str]:
    """Write `clo/manifest.json` and `clo/policy.yaml` under `repo`; return their paths."""
    clo = repo / "clo"
    clo.mkdir(exist_ok=True)
    (clo / "manifest.json").write_text(json.dumps(manifest_document(name), indent=2) + "\n")
    (clo / "policy.yaml").write_text(yaml.safe_dump(_policy(), sort_keys=False))
    return ["clo/manifest.json", "clo/policy.yaml"]


def manifest_document(name: str) -> dict[str, Any]:
    """The Optimus manifest document for a project called `name`, as the importer writes it."""
    return {
        "id": name,
        "name": name,
        "platform": "comfy-opt",
        "secrets": {
            "optional": ["COMFYUI_URL"],
            "scaffold": ["COMFYUI_URL"],
            "standalone_run_id": "COMFY_OPT_RUN_ID",
        },
        "surface": [
            {
                "id": "surfaces",
                "kind": "surfaces",
                "path": "surfaces/",
                "directory": True,
                "description": "Declared tunable surfaces of the workflow",
            },
            {
                "id": "template",
                "kind": "template",
                "path": "template.json",
                "directory": False,
                "description": "API-format workflow template",
            },
        ],
    }


def _policy() -> dict[str, Any]:
    return {
        "objective": {"primary_metric": "weighted_blend", "direction": "maximize"},
        "platform_policy": {"tuning": {"frozen": []}},
    }
