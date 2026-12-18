from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from comfy_opt.core.catalog import CatalogSource
from comfy_opt.core.checks import Finding, check_target
from comfy_opt.core.child_env import git_environment
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.seeds import detect_seed_identities
from comfy_opt.core.workflow_format import required_node_types, ui_to_api
from comfy_opt.goal_scaffold import write_goal_scaffold
from comfy_opt.optimus_files import write_optimus_files
from comfy_opt.setup_brief import write_input_scaffold, write_setup_brief
from comfy_opt.surfaces import write_surfaces

_GIT_IDENTITY = ("-c", "user.name=comfy-opt", "-c", "user.email=comfy-opt@localhost")


class SeedInput(BaseModel):
    """One editable seed input, by the exact node id and input key the template holds."""

    model_config = ConfigDict(frozen=True)

    node_id: str
    key: str


class ImportResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    target: str
    commit: str
    nodes: int
    findings: tuple[Finding, ...] = ()
    seed_inputs: tuple[SeedInput, ...] = ()


def import_workflow(source: Path, target: Path, catalog_source: CatalogSource) -> ImportResult:
    """Create `target` as a git repository whose one commit holds `source.json` and `template.json`.

    Writes nothing, and leaves no `target`, when any step fails.
    """
    if target.exists():
        raise ComfyOptError(
            "target_exists", f"{target} already exists", {"target": str(target)}
        )
    source_bytes = _read_source(source)
    ui = _parse(source_bytes, source)

    node_types = required_node_types(ui)
    catalog = catalog_source.node_catalog(node_types)
    template = ui_to_api(ui, catalog)

    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{target.name}.", dir=target.parent))
    try:
        (staging / "source.json").write_bytes(source_bytes)
        (staging / "template.json").write_text(json.dumps(template, indent=2) + "\n")
        extra = [
            *write_surfaces(staging, template),
            *write_optimus_files(staging, target.name),
            *write_goal_scaffold(staging),
            *write_setup_brief(staging),
            *write_input_scaffold(staging),
        ]
        commit = _commit_baseline(staging, extra)
        try:
            os.rename(staging, target)
        except OSError as error:
            raise ComfyOptError(
                "target_exists", f"Could not create {target}: {error}", {"target": str(target)}
            ) from error
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    findings = check_target(target)
    identities, _ = detect_seed_identities(template, catalog)
    return ImportResult(
        target=str(target.resolve()),
        commit=commit,
        nodes=len(template),
        findings=findings,
        seed_inputs=tuple(SeedInput(node_id=n, key=k) for n, k in identities),
    )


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


def _git(repo: Path, *args: str) -> str:
    try:
        done = subprocess.run(
            ["git", *_GIT_IDENTITY, "-c", "commit.gpgsign=false", "-C", str(repo), *args],
            capture_output=True,
            text=True,
            check=True,
            env=git_environment(),
        )
    except (OSError, subprocess.CalledProcessError) as error:
        detail = getattr(error, "stderr", None) or str(error)
        raise ComfyOptError(
            "git_failed", f"git {args[0]} failed: {detail.strip()}", {"command": args[0]}
        ) from error
    return done.stdout.strip()


def _commit_baseline(repo: Path, extra: list[str]) -> str:
    _git(repo, "init", "--quiet")
    _git(repo, "add", "source.json", "template.json", *extra)
    _git(repo, "commit", "--quiet", "--no-verify", "-m", "Import workflow")
    return _git(repo, "rev-parse", "HEAD")
