"""Merge surfaces into the template and substitute trusted references: the graph ComfyUI gets.

The only point where trusted values enter the data flow toward ComfyUI (ADR-0013). The result
is never written anywhere; a run keeps only `graph_sha256` of what it submitted.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from comfy_opt.core.workflow_format import ApiWorkflow

IMAGE_OUTPUT_CLASSES = frozenset({"SaveImage"})
"""Class types whose nodes are the expected outputs of an image run."""

SEED_KEYS = frozenset({"seed", "noise_seed", "rand_seed"})


def assemble_target(target: Path) -> ApiWorkflow:
    """The API graph for `target`'s current files.

    Merges every `surfaces/*.yaml` value into `template.json` by node ID, then applies each goal
    pin (the sidecar's value when it holds one), then replaces each `{{name}}` in a string input
    with the sidecar's trusted variable. Output is a pure function of the files, so unchanged
    files give a byte-identical graph. A surface entry naming a missing node or a connection
    input raises `invalid_template`; a reference with no trusted variable raises
    `unresolved_reference`, naming the reference and its node and input, never a value.
    """
    raise NotImplementedError


def graph_sha256(graph: Mapping[str, object]) -> str:
    """Hex digest of the graph's canonical JSON (sorted keys, no whitespace)."""
    raise NotImplementedError


def seed_inputs(graph: ApiWorkflow) -> dict[str, int]:
    """Each seed input of `graph` as `"<node_id>.<key>": value`.

    A seed input is an integer (not a boolean, not a connection) under a key in `SEED_KEYS`,
    compared case-insensitively. Values are reported as the graph holds them.
    """
    raise NotImplementedError


def expected_outputs(graph: ApiWorkflow) -> tuple[str, ...]:
    """Node IDs of the graph's `IMAGE_OUTPUT_CLASSES` nodes, in the graph's own order."""
    raise NotImplementedError


def wire_references(graph: ApiWorkflow, uploaded: Mapping[str, str]) -> ApiWorkflow:
    """A copy of `graph` with each node in `uploaded` (node ID to stored file name) reading that
    file as its `image` input."""
    raise NotImplementedError
