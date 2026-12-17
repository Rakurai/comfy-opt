from __future__ import annotations

import json
import sys
from collections.abc import Callable, Collection, Iterator
from contextlib import AbstractContextManager, ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Annotated, NoReturn

import typer

import comfy_opt
from comfy_opt.comfy_client import ComfyClient
from comfy_opt.core.catalog import CatalogSource, NodeCatalog
from comfy_opt.core.errors import ComfyOptError
from comfy_opt.decomposer import decompose_target
from comfy_opt.importer import import_workflow
from comfy_opt.rescore import rescore_run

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
    with structured_errors(), _LazySource(deps.connect, comfyui_url) as catalog_source:
        result = import_workflow(workflow, target, catalog_source)
    typer.echo(result.model_dump_json())


@app.command("decompose")
def decompose_command(
    target: Annotated[Path, typer.Argument(help="Experiment target to regenerate surfaces for.")],
) -> None:
    """Regenerate the surface files from the target's current template.json."""
    with structured_errors():
        result = decompose_target(target)
    typer.echo(result.model_dump_json())


@app.command("rescore")
def rescore_command(
    target: Annotated[Path, typer.Argument(help="Experiment target whose current goal scores.")],
    source_run: Annotated[Path, typer.Argument(help="Completed run directory to score again.")],
) -> None:
    """Score a run's retained images under the current goal, without rendering again."""
    with structured_errors():
        result = rescore_run(target, source_run)
    typer.echo(result.model_dump_json())


@contextmanager
def structured_errors() -> Iterator[None]:
    """The error path every command shares: a failure is `{code, message, details}` on stderr.

    `typer.Exit` passes through. A `ComfyOptError` keeps its code; any other exception becomes
    `internal_error` carrying the exception type. Either way the exit is non-zero
    and no traceback prints.
    """
    try:
        yield
    except typer.Exit:
        raise
    except ComfyOptError as error:
        _fail(error)
    except Exception as error:  # noqa: BLE001 - the boundary reports every failure structurally
        _fail(
            ComfyOptError(
                "internal_error",
                f"Unexpected {type(error).__name__}: {error}",
                {"exception_type": type(error).__name__},
            )
        )


def _fail(error: ComfyOptError) -> NoReturn:
    typer.echo(json.dumps(error.to_wire()), file=sys.stderr)
    raise typer.Exit(1) from error
