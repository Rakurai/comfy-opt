"""Installed-model fakes for tests of the scaffold check.

Imports of the code under test are deferred into the helpers so a missing module fails the test
that needs it rather than every test in the suite at collection.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from comfy_opt.core.models import InstalledModels

SD15 = "v1-5-pruned-emaonly.safetensors"
"""The checkpoint `fixtures/t2i_ui.json` names on node 4."""


def installed(**by_type: tuple[str, ...]) -> InstalledModels:
    from comfy_opt.core.models import InstalledModels

    return InstalledModels(by_type=by_type)


def sd15_installed() -> InstalledModels:
    return installed(checkpoints=(SD15,))


class FakeModelSource:
    """A facade stand-in: reachable unless told otherwise, listing from memory, asks counted.

    `down` makes the reachability probe fail; `listing_error` makes the listing fail after a
    passing probe, as an undecidable server answer does.
    """

    def __init__(
        self,
        models: InstalledModels | None = None,
        *,
        down: Exception | None = None,
        listing_error: Exception | None = None,
    ) -> None:
        self._models = models
        self._down = down
        self._listing_error = listing_error
        self.probed = 0
        self.listed = 0

    def check_reachable(self) -> None:
        self.probed += 1
        if self._down is not None:
            raise self._down

    def installed_models(self) -> InstalledModels:
        self.listed += 1
        if self._listing_error is not None:
            raise self._listing_error
        assert self._models is not None
        return self._models


class ModelConnector:
    """A connect function for the adapter: hands out `source` and records the URL it was given."""

    def __init__(self, source: Any = None, *, fail: Exception | None = None) -> None:
        self.urls: list[str] = []
        self._source = source
        self._fail = fail

    @contextmanager
    def __call__(self, url: str) -> Iterator[Any]:
        self.urls.append(url)
        if self._fail is not None:
            raise self._fail
        yield self._source
