from __future__ import annotations

from typing import Any


class ComfyOptError(Exception):
    """A failure with a machine-readable code, as the CLI contract reports it."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details: dict[str, Any] = details or {}

    def to_wire(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}
