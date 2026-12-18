"""Targets and edits for the directed-workflow checks, built on the recorded catalog."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.importer import import_workflow
from tests.support.catalogs import node_spec, widget
from tests.support.checks import (
    add_image_loader,
    declare_slots,
    edit_surface,
    place_image,
    write_bindings,
)
from tests.support.fakes import FakeCatalogSource
from tests.support.proposals import commit_parent, edit_template, set_surface
from tests.support.recorded import recorded_catalog, recorded_source
from tests.support.ui import FIXTURES

TILED_DEFAULTS = {"tile_size": 512, "overlap": 64, "temporal_size": 64, "temporal_overlap": 8}


def recorded_target(tmp_path: Path) -> Path:
    """The text-to-image fixture imported against the recorded catalog and committed as the
    base. Its checkpoint is not among the recorded choices."""
    source = tmp_path / "workflow.json"
    source.write_bytes((FIXTURES / "t2i_ui.json").read_bytes())
    target = tmp_path / "experiment"
    import_workflow(source, target, recorded_source())
    commit_parent(target)
    return target


def use_available_checkpoint(target: Path) -> None:
    set_surface(target, "model.yaml", "4", ckpt_name="Illustrious-XL-v2.0.safetensors")
    commit_parent(target)


def replace_decoder_with_tiled(target: Path) -> None:
    """Decoder 8 becomes `VAEDecodeTiled` with the four recorded defaults; no edge changes."""

    def mutate(template: dict[str, Any]) -> None:
        template["8"]["class_type"] = "VAEDecodeTiled"
        template["8"]["inputs"].update(TILED_DEFAULTS)

    edit_template(target, mutate)
    edit_surface(target, "misc.yaml", lambda document: document.update({"8": TILED_DEFAULTS}))


def two_image_slots_one_bound(target: Path) -> None:
    """A draft with a bound reference and a declared slot that has no binding yet."""
    add_image_loader(target, "10")
    add_image_loader(target, "11")
    declare_slots(target, ("subject", "10"), ("texture", "11"))
    place_image(target)
    write_bindings(target, ("subject", "input/ref.png", "the subject to match"))
    commit_parent(target)


def source_with_image_loader() -> FakeCatalogSource:
    """The recorded catalog plus a hand-written `LoadImage`, which the recording lacks."""
    nodes = {**recorded_catalog().nodes, "LoadImage": node_spec("LoadImage", widget("image"))}
    return FakeCatalogSource(NodeCatalog(nodes=nodes))
