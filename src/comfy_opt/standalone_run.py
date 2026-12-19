"""What a standalone run shares with the adapter: where a run is claimed and which analyst scores
it. The caller passes the environment it holds: the adapter the recipient's declared values. This
module reads no ambient variable and imports no optimus code.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import httpx

from comfy_opt.core.platform_schemas import (
    ANALYST_KEY_ENV,
    AnalystEndpoint,
    PlatformConfig,
    PlatformPolicy,
)
from comfy_opt.core.run_files import RunDirectory, mint_run_id, validate_run_id
from comfy_opt.core.run_record import AnalystSkipped
from comfy_opt.evaluator import MediaCritic
from comfy_opt.vision_analyst import ChatVisionAnalyst

DEFAULT_OUTPUT_ROOT = "clo/output"


def output_root(plugin_dir: Path, platform: PlatformConfig) -> Path:
    """The directory holding the target's runs: `platform_config.output_root` against the target,
    `clo/output` by default, which a started project excludes from Git."""
    return plugin_dir / (platform.output_root or DEFAULT_OUTPUT_ROOT)


def claim_standalone_run(
    plugin_dir: Path, platform: PlatformConfig, run_id: str | None = None
) -> RunDirectory:
    """Claim a run for a standalone command: `run_id` when given, else a minted one. A malformed
    id raises `invalid_run_id` and a claimed one `run_id_reused`; nothing is overwritten."""
    return RunDirectory.create(
        output_root(plugin_dir, platform), validate_run_id(run_id or mint_run_id())
    )


def open_analyst_http(timeout_s: float) -> httpx.Client:
    """The HTTP client the visual analyst calls its endpoint with; each request waits at most
    `timeout_s` seconds."""
    return httpx.Client(timeout=timeout_s)


def analyst_skip(policy: PlatformPolicy, env: Mapping[str, str]) -> AnalystSkipped | None:
    """Why no analyst can run: none is configured (`analyst_not_configured`), or its key variable
    is unset or empty in `env` (`analyst_key_missing`, naming the variable). `None` when one can."""
    if policy.analyst is None:
        return AnalystSkipped(reason="analyst_not_configured")
    if not env.get(ANALYST_KEY_ENV):
        return AnalystSkipped(reason="analyst_key_missing", variable=ANALYST_KEY_ENV)
    return None


def select_analyst(
    platform: PlatformConfig, policy: PlatformPolicy, env: Mapping[str, str]
) -> tuple[MediaCritic | AnalystSkipped, httpx.Client | None]:
    """The analyst the policy and `env` select, with the HTTP client it owns, or the record of why
    none runs (`analyst_skip`). The caller closes the client."""
    skipped = analyst_skip(policy, env)
    if skipped is not None:
        return skipped, None
    endpoint: AnalystEndpoint = _configured(policy)
    client = open_analyst_http(float(platform.analyst_timeout_s))
    analyst = ChatVisionAnalyst(endpoint, env[ANALYST_KEY_ENV], client=client)
    return analyst, client


def _configured(policy: PlatformPolicy) -> AnalystEndpoint:
    assert policy.analyst is not None  # `analyst_skip` found one
    return policy.analyst
