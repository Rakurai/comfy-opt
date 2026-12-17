"""What the standalone commands share: where a run is claimed and which analyst scores it.

`clo evaluate` (through the adapter) and `comfy-opt rescore` each claim a run under the target's
output root and score it with the configured visual analyst. This module owns the output root, the
run id and its claim, and the analyst selection, so the two callers cannot drift. It imports no
optimus code.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import httpx

from comfy_opt.core.errors import ComfyOptError
from comfy_opt.core.platform_schemas import PlatformConfig, RoleEndpoint
from comfy_opt.core.run_files import RunDirectory, mint_run_id, validate_run_id
from comfy_opt.core.run_record import AnalystSkipped
from comfy_opt.evaluator import MediaCritic
from comfy_opt.vision_analyst import ChatVisionAnalyst

DEFAULT_OUTPUT_ROOT = "output"
RUN_ID_ENV = "COMFY_OPT_RUN_ID"
ANALYST_TIER = "local"


def output_root(plugin_dir: Path, platform: PlatformConfig) -> Path:
    """The directory holding the target's runs: `platform_config.output_root` against the target,
    `output` by default."""
    return plugin_dir / (platform.output_root or DEFAULT_OUTPUT_ROOT)


def claim_standalone_run(plugin_dir: Path, platform: PlatformConfig) -> RunDirectory:
    """Claim a run for a standalone command: the id in `COMFY_OPT_RUN_ID` when set, else a minted
    one. A malformed id raises `invalid_run_id` and a claimed one `run_id_reused`; nothing is
    overwritten."""
    run_id = validate_run_id(os.environ.get(RUN_ID_ENV) or mint_run_id())
    return RunDirectory.create(output_root(plugin_dir, platform), run_id)


def open_analyst_http(timeout_s: float) -> httpx.Client:
    """The HTTP client the visual analyst calls its endpoint with; each request waits at most
    `timeout_s` seconds."""
    return httpx.Client(timeout=timeout_s)


def analyst_skip(platform: PlatformConfig) -> AnalystSkipped | None:
    """Why no analyst can run: no `role_endpoints` (`analyst_not_configured`), or an unset or
    empty key variable on the analyst's tier (`analyst_key_missing`, naming the variable). `None`
    when one can."""
    if platform.role_endpoints is None:
        return AnalystSkipped(reason="analyst_not_configured")
    endpoint: RoleEndpoint = getattr(platform.role_endpoints, ANALYST_TIER)
    if not os.environ.get(endpoint.api_key_env):
        return AnalystSkipped(reason="analyst_key_missing", variable=endpoint.api_key_env)
    return None


def read_target_platform(target: Path) -> PlatformConfig:
    """The `platform_config` in `target`'s `clo/manifest.json`. A directory that is not an
    experiment target, or whose manifest or `platform_config` cannot be read, raises
    `not_an_experiment_target`."""
    manifest_file = target / "clo" / "manifest.json"
    if not (target.is_dir() and (target / "template.json").is_file() and manifest_file.is_file()):
        raise ComfyOptError(
            "not_an_experiment_target",
            f"{target} is not an experiment target",
            {"target": str(target)},
        )
    try:
        document = json.loads(manifest_file.read_bytes())
        return PlatformConfig.model_validate(document.get("platform_config") or {})
    except (OSError, ValueError, AttributeError) as error:
        message = f"{manifest_file} is not a readable manifest with a valid platform_config"
        raise ComfyOptError(
            "not_an_experiment_target", message, {"target": str(target)}
        ) from error


def select_analyst(
    platform: PlatformConfig, run_dir: Path
) -> tuple[MediaCritic | AnalystSkipped, httpx.Client | None]:
    """The analyst the configuration selects, with the HTTP client it owns, or the record of why
    none runs (`analyst_skip`). The caller closes the client."""
    skipped = analyst_skip(platform)
    if skipped is not None:
        return skipped, None
    endpoint: RoleEndpoint = getattr(platform.role_endpoints, ANALYST_TIER)
    key = os.environ[endpoint.api_key_env]
    client = open_analyst_http(float(platform.analyst_timeout_s))
    analyst = ChatVisionAnalyst(endpoint, key, tier=ANALYST_TIER, client=client, audit_dir=run_dir)
    return analyst, client
