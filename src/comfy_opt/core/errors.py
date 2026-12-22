from __future__ import annotations

from typing import Any

ERROR_CODES = frozenset(
    {
        "analyst_not_configured",
        "api_format_rejected",
        "catalog_unrecognized",
        "catalog_unresolved",
        "comfy_action_withheld",
        "comfy_rejected",
        "comfy_response_unrecognized",
        "comfy_unreachable",
        "endpoint_key_missing",
        "evidence_dir_reused",
        "git_failed",
        "internal_error",
        "invalid_goal",
        "invalid_policy",
        "invalid_run_id",
        "invalid_workflow",
        "run_id_reused",
        "run_timeout",
        "source_not_found",
        "target_exists",
        "ui_format_workflow",
        "unknown_node_type",
        "unresolvable_bypass",
        "unsupported_construct",
        "widget_mismatch",
    }
)
"""Every code a command can emit. Adding a code is additive; renaming or removing one is not."""


class ComfyOptError(Exception):
    """A failure with a machine-readable code, as the CLI contract reports it."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details: dict[str, Any] = details or {}

    def to_wire(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}
