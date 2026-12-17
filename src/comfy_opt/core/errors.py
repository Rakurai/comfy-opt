from __future__ import annotations

from typing import Any

ERROR_CODES = frozenset(
    {
        "api_format_rejected",
        "catalog_unrecognized",
        "catalog_unresolved",
        "comfy_action_withheld",
        "comfy_rejected",
        "comfy_response_unrecognized",
        "comfy_unreachable",
        "git_failed",
        "goal_not_found",
        "internal_error",
        "invalid_bindings",
        "invalid_goal",
        "invalid_policy",
        "invalid_run_id",
        "invalid_sidecar",
        "invalid_template",
        "invalid_workflow",
        "endpoint_key_missing",
        "not_an_experiment_target",
        "output_not_ignored",
        "role_endpoints_missing",
        "run_id_reused",
        "run_timeout",
        "source_not_found",
        "source_run_no_outputs",
        "source_run_unreadable",
        "source_run_untrusted",
        "target_exists",
        "target_not_clean",
        "unknown_node_type",
        "unresolved_reference",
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
