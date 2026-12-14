from __future__ import annotations

import json
import sys
from collections.abc import Callable, Collection
from contextlib import AbstractContextManager, ExitStack
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Annotated

import typer

import comfy_opt
from comfy_opt.comfy_client import ComfyClient
from comfy_opt.core.catalog import CatalogSource, NodeCatalog
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.importer import import_workflow

app = typer.Typer(name="comfy-opt", no_args_is_help=True)


@dataclass(frozen=True)
class CliDeps:
    """Seams a test replaces. `connect(url)` yields a catalog source for the duration of a command.

    The default connects through `ComfyClient`. Tests pass a `CliDeps` as the Typer `obj`.
    """

    connect: Callable[[str], AbstractContextManager[CatalogSource]]


def _connect_comfy(url: str) -> AbstractContextManager[CatalogSource]:
    return ComfyClient.connect(url)


class _LazySource:
    """A catalog source that connects on first use, so local failures never contact ComfyUI."""

    def __init__(self, connect: Callable[[str], AbstractContextManager[CatalogSource]], url: str):
        self._connect = connect
        self._url = url
        self._stack = ExitStack()
        self._source: CatalogSource | None = None

    def node_catalog(self, class_types: Collection[str]) -> NodeCatalog:
        if self._source is None:
            self._source = self._stack.enter_context(self._connect(self._url))
        return self._source.node_catalog(class_types)

    def __enter__(self) -> _LazySource:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._stack.close()


def _version(show: bool) -> None:
    if show:
        typer.echo(comfy_opt.__version__)
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_version, is_eager=True, help="Show the version and exit."
        ),
    ] = False,
) -> None:
    """Workflow-shape CLI for ComfyUI workflows."""


@app.command("import")
def import_command(
    ctx: typer.Context,
    workflow: Annotated[Path, typer.Argument(help="UI-format workflow JSON to import.")],
    target: Annotated[Path, typer.Argument(help="New directory to create as a git repository.")],
    comfyui_url: Annotated[
        str,
        typer.Option(envvar="COMFYUI_URL", help="Address of the ComfyUI server."),
    ] = "http://localhost:8188",
) -> None:
    """Import a UI-format workflow into a new git repository holding its API-format template."""
    deps: CliDeps = ctx.obj if isinstance(ctx.obj, CliDeps) else CliDeps(connect=_connect_comfy)
    try:
        with _LazySource(deps.connect, comfyui_url) as catalog_source:
            result = import_workflow(workflow, target, catalog_source)
    except ComfyOptError as error:
        typer.echo(_to_json(error), file=sys.stderr)
        raise typer.Exit(1) from error
    typer.echo(result.model_dump_json())


def _to_json(error: ComfyOptError) -> str:
    return json.dumps(error.to_wire())
