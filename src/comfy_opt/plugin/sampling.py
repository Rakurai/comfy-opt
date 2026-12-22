"""Which samples a workflow can realize and the graph each one submits.

Pure: no ComfyUI transport. Sample 1 submits the workflow's stored values unchanged; sample `s`
above 1 changes only the seed inputs, each to `derive_seed(stored, s)`, so a seed is a function
of the stored value and the sample index alone. A workflow with no seed input has one
realization.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass

from comfy_opt.core.catalog import NodeCatalog
from comfy_opt.core.seeds import derive_seed, detect_seed_identities
from comfy_opt.core.workflow_format import ApiWorkflow

SeedInput = tuple[str, str]
"""A seed input as `(node id, input name)`."""


@dataclass(frozen=True)
class SamplePlan:
    """The graph one sample submits and the seeds it realizes, keyed `"<node id>.<input>"`."""

    index: int
    graph: ApiWorkflow
    realized_inputs: dict[str, int]


def seed_inputs(graph: ApiWorkflow, catalog: NodeCatalog | None) -> tuple[SeedInput, ...]:
    """The seed inputs of `graph` in graph order; names alone decide when `catalog` is None."""
    return detect_seed_identities(graph, catalog)[0]


def sample_indices(first: int, count: int, inputs: tuple[SeedInput, ...]) -> range:
    """The sample indices to render: those requested, or only `first` without a seed input."""
    return range(first, first + (count if inputs else 1))


def plan_sample(graph: ApiWorkflow, inputs: tuple[SeedInput, ...], index: int) -> SamplePlan:
    """The graph sample `index` submits: a copy of `graph` with each seed input realized."""
    planned = copy.deepcopy(graph)
    realized: dict[str, int] = {}
    for node_id, key in inputs:
        stored = graph[node_id]["inputs"][key]
        value = stored if index == 1 else derive_seed(stored, index)
        planned[node_id]["inputs"][key] = value
        realized[f"{node_id}.{key}"] = value
    return SamplePlan(index, planned, realized)
