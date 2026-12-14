from __future__ import annotations

from collections.abc import Collection, Iterator
from contextlib import contextmanager

from comfy_opt.core.catalog import CatalogSource, NodeCatalog


class FakeCatalogSource:
    """A node catalog that answers from memory and records what was asked."""

    def __init__(self, catalog: NodeCatalog) -> None:
        self._catalog = catalog
        self.requested: list[frozenset[str]] = []

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        self.requested.append(frozenset(class_types))
        return NodeCatalog(
            nodes={t: s for t, s in self._catalog.nodes.items() if t in class_types}
        )


class UnreachableSource:
    """Stands in for a facade whose ComfyUI is down."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        raise self._error


class Connector:
    """A `CliDeps.connect` that hands out `source` and records the URL it was given."""

    def __init__(self, source: CatalogSource | None = None, *, fail: Exception | None = None):
        self.urls: list[str] = []
        self._source = source
        self._fail = fail

    @contextmanager
    def __call__(self, url: str) -> Iterator[CatalogSource]:
        self.urls.append(url)
        if self._fail is not None:
            raise self._fail
        assert self._source is not None
        yield self._source
