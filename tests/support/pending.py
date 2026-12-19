"""Marks for behavior the installed Optimus cannot carry yet, each tied to its restoring task."""

from __future__ import annotations

import pytest

SETTLED_PARTIAL = pytest.mark.xfail(
    strict=True,
    reason="#193: the installed engine scores only a succeeded execution, so a batch with a "
    "failed replica ends failed and unscored until the settled-partial revision of Optimus "
    "is adopted",
)
"""A batch that decodes some replicas and explicitly fails another is assessed as before."""
