from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

import typer

from comfy_opt.core.catalog import CatalogSource

app = typer.Typer(name="comfy-opt", no_args_is_help=True)


@dataclass(frozen=True)
class CliDeps:
    """Seams a test replaces. `connect(url)` yields a catalog source for the duration of a command.

    The default connects through `ComfyClient`. Tests pass a `CliDeps` as the Typer `obj`.
    """

    connect: Callable[[str], AbstractContextManager[CatalogSource]]
