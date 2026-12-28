"""The shape of the API-format workflow the plugin reads."""

from __future__ import annotations

from typing import Any

type ApiWorkflow = dict[str, dict[str, Any]]
