"""Randomness is a capability of a particular input, never of integers in general."""

from jsonpointer import JsonPointer
from loam.adapter import Object

_SEEDS = {
    "KSampler": "seed",
    "KSamplerAdvanced": "noise_seed",
    "RandomNoise": "noise_seed",
    "SamplerCustom": "noise_seed",
    "ImageAddNoise": "seed",
}
_CONSTANTS = {"PrimitiveInt", "PrimitiveNode", "INTConstant"}


def eligible_sources(graph: Object, blockers: list[str] | None = None) -> dict[str, int]:
    """Return literal sources, resolving a shared constant only if all uses are seeds."""
    sources: dict[str, int] = {}
    unsafe = {
        str(value[0])
        for node in graph.values()
        for name, value in node["inputs"].items()
        if isinstance(value, list) and len(value) == 2 and name != _SEEDS.get(node["class_type"])
    }
    for node_id, node in graph.items():
        key = _SEEDS.get(node["class_type"])
        if not key or key not in node["inputs"]:
            continue
        target = JsonPointer.from_parts([node_id, "inputs", key]).path
        path = target
        value = node["inputs"][key]
        if isinstance(value, list) and len(value) == 2:
            source = str(value[0])
            linked = graph.get(source, {})
            if linked.get("class_type") in _CONSTANTS and value[1] == 0 and source not in unsafe:
                path = JsonPointer.from_parts([source, "inputs", "value"]).path
                value = linked["inputs"].get("value")
        if type(value) is int:
            sources[path] = value
        elif blockers is not None:
            blockers.append(f"{target} needs a literal seed or an independent integer source")
    return sources
