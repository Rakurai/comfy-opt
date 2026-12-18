"""Hand-written node facts for building an image workflow from an empty project, and helpers that
read an API graph without the construction module.

The definitions follow the shape ComfyUI's `object_info` reports for these installed image nodes
(link types, bounds, defaults, combo choices and which inputs are optional). The graph helpers
walk `[node_id, slot]` connections directly so a test never trusts the code it checks.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from comfy_opt.core.catalog import InputSpec, NodeCatalog, NodeSpec
from comfy_opt.core.workflow_format import ApiWorkflow
from tests.support.fakes import FakeCatalogSource


def _image(name: str) -> InputSpec:
    return InputSpec(name=name, kind="link", type="IMAGE")


def _float(
    name: str, default: float, minimum: float, maximum: float, *, required: bool = True
) -> InputSpec:
    return InputSpec(
        name=name,
        kind="widget",
        type="FLOAT",
        default=default,
        minimum=minimum,
        maximum=maximum,
        required=required,
    )


def _combo(name: str, choices: tuple[str, ...], default: str | None = None) -> InputSpec:
    return InputSpec(name=name, kind="widget", type="COMBO", choices=choices, default=default)


def _node(class_type: str, outputs: tuple[str, ...], *inputs: InputSpec) -> NodeSpec:
    return NodeSpec(class_type=class_type, inputs=inputs, outputs=outputs)


LOAD_IMAGE = _node("LoadImage", ("IMAGE", "MASK"), InputSpec(name="image", kind="widget"))
COLOR_MATCH = _node(
    "ColorMatch",
    ("IMAGE",),
    _image("image_ref"),
    _image("image_target"),
    _combo("method", ("mkl", "hm", "reinhard", "mvgd", "hm-mvgd-hm", "hm-mkl-hm"), "mkl"),
    _float("strength", 1, 0, 10, required=False),
)
IMAGE_BLEND = _node(
    "ImageBlend",
    ("IMAGE",),
    _image("image1"),
    _image("image2"),
    _float("blend_factor", 0.5, 0, 1),
    _combo("blend_mode", ("normal", "multiply", "screen", "overlay", "soft_light", "difference")),
)
ADD_GRAIN = _node(
    "LayerFilter: AddGrain",
    ("IMAGE",),
    _image("image"),
    _float("grain_power", 0.5, 0, 1),
    _float("grain_scale", 1, 0.1, 10),
    _float("grain_sat", 1, 0, 1),
)
COLOR_BALANCE = _node(
    "LayerColor: ColorBalance",
    ("IMAGE",),
    _image("image"),
    _float("cyan_red", 0, -1, 1),
    _float("magenta_green", 0, -1, 1),
    _float("yellow_blue", 0, -1, 1),
)
IMAGE_TO_MASK = _node(
    "ImageToMask", ("MASK",), _image("image"), _combo("channel", ("red", "green", "blue"))
)
SAVE_IMAGE = _node(
    "SaveImage",
    (),
    _image("images"),
    InputSpec(name="filename_prefix", kind="widget", type="STRING", default="ComfyUI"),
)


NODES = (LOAD_IMAGE, COLOR_MATCH, IMAGE_BLEND, ADD_GRAIN, COLOR_BALANCE, IMAGE_TO_MASK, SAVE_IMAGE)


def image_catalog(*, without: tuple[str, ...] = ()) -> FakeCatalogSource:
    return FakeCatalogSource(
        NodeCatalog(nodes={n.class_type: n for n in NODES if n.class_type not in without})
    )


def unfilled(graph: ApiWorkflow) -> list[tuple[str, str]]:
    """`(node id, input name)` of each input the catalog requires that the graph leaves absent."""
    specs = {n.class_type: n for n in NODES}
    return [
        (node_id, spec.name)
        for node_id, node in graph.items()
        for spec in specs[node["class_type"]].inputs
        if spec.required and spec.name not in node["inputs"]
    ]


def links(node: dict[str, Any]) -> Iterator[tuple[str, str, int]]:
    """`(input name, source node id, source slot)` for each connection into `node`."""
    for name, value in node["inputs"].items():
        if isinstance(value, list) and len(value) == 2 and isinstance(value[1], int):
            yield name, str(value[0]), value[1]


def linked(graph: ApiWorkflow, source: str, target: str) -> bool:
    return any(src == source for _, src, _ in links(graph[target]))


def upstream(graph: ApiWorkflow, node_id: str) -> set[str]:
    """Every node whose output reaches `node_id`, by following connections."""
    found: set[str] = set()
    pending = [node_id]
    while pending:
        for _, source, _ in links(graph[pending.pop()]):
            if source not in found:
                found.add(source)
                pending.append(source)
    return found


def loader_ids(graph: ApiWorkflow) -> set[str]:
    return {i for i, node in graph.items() if node["class_type"] == "LoadImage"}
