"""What the SDK editor is told about a selected node of the recorded decoder workflow.

The expected values are read off `fixtures/t2i_api_expected.json` and the recorded `VAEDecode`
answer in `fixtures/node_info_pinned.json`: decoder 8 reads LATENT from node 3 and VAE from output
2 of node 4, and feeds IMAGE to node 9. The answer that defines `VAEDecode` lists eleven more
types, and only some can take decoder 8's place. Every answer is replayed through the real
transport parser; a query the recording lacks fails, so no test can reach a live server.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

from comfy_opt.change import prepare_change
from comfy_opt.comfy_client import ComfyClient
from tests.support.adapter import make_adapter
from tests.support.checks import edit_surface
from tests.support.directed import (
    TILED_DEFAULTS,
    recorded_target,
    two_image_slots_one_bound,
    use_available_checkpoint,
)
from tests.support.editor_facts import Facts, InstalledType, discover
from tests.support.fakes import Connector, FakeCatalogSource
from tests.support.mcp_fakes import ScriptedSession, client_over, node_info_replying, reply
from tests.support.proposals import (
    check_context,
    diff_from_parent,
    edit_template,
    mentions,
)
from tests.support.recorded import (
    CHECKPOINT_CHOICES,
    recorded_catalog,
    recorded_listing,
    recorded_session,
    recorded_source,
)
from tests.support.targets import git

pytestmark = pytest.mark.usefixtures("isolated_git")

GRAPH_TYPES = {
    "CheckpointLoaderSimple",
    "CLIPTextEncode",
    "EmptyLatentImage",
    "KSampler",
    "VAEDecode",
    "SaveImage",
}
NOT_IMAGE_DECODERS = {
    "VAEDecodeAudio",
    "VAEDecodeAudioTiled",
    "LTXVAudioVAEDecode",
    "VAEDecodeHunyuan3D",
    "VaeDecodeTextureTrellis",
    "VaeDecodeShapeTrellis",
    "VaeDecodeStructureTrellis2",
    "VAEDecodeTripoSplat",
}


@pytest.fixture
def target(tmp_path: Path) -> Path:
    return recorded_target(tmp_path)


@contextmanager
def editor_client(session: ScriptedSession | None = None) -> Iterator[ComfyClient]:
    with client_over(session or recorded_session()) as client:
        yield client


def installed(facts: Facts) -> dict[str, InstalledType]:
    return {alternative.class_type: alternative for alternative in facts.alternatives}


# The current node and what it could be replaced by


def test_the_current_decoder_is_identified_with_its_dependencies_and_changeable_controls(
    target: Path,
) -> None:
    with editor_client() as client:
        subject = discover(target, client, "8").subject

    assert (subject.node_id, subject.class_type) == ("8", "VAEDecode")
    assert subject.description == "Decodes latent images back into pixel space images."
    assert {(e.input, e.source_node, e.source_slot, e.type) for e in subject.inbound} == {
        ("samples", "3", 0, "LATENT"),
        ("vae", "4", 2, "VAE"),
    }
    assert {(o.consumer_node, o.input, o.type) for o in subject.outbound} == {
        ("9", "images", "IMAGE")
    }
    assert subject.controls == ()  # the decoder has no value of its own to change


def test_the_tiled_decoder_is_offered_with_its_ports_defaults_bounds_and_descriptions(
    target: Path,
) -> None:
    with editor_client() as client:
        facts = discover(target, client, "8")

    tiled = installed(facts)["VAEDecodeTiled"]
    assert facts.outcome == "found"
    assert "VAEDecode" not in installed(facts)  # the current type is not an alternative
    assert tiled.description is None  # the recording gives it an empty description
    assert tiled.outputs == ("IMAGE",)
    assert {(p.name, p.type, p.required) for p in tiled.ports} == {
        ("samples", "LATENT", True),
        ("vae", "VAE", True),
    }
    assert {c.name: (c.default, c.minimum, c.maximum) for c in tiled.controls} == {
        "tile_size": (512, 64, 4096),
        "overlap": (64, 0, 4096),
        "temporal_size": (64, 8, 4096),
        "temporal_overlap": (8, 4, 4096),
    }
    described = {c.name: c.description for c in tiled.controls}
    assert described["temporal_size"] == (
        "Only used for video VAEs: Amount of frames to decode at a time."
    )
    assert described["tile_size"] is None


def test_only_alternatives_that_fit_the_existing_connections_are_offered(target: Path) -> None:
    with editor_client() as client:
        facts = discover(target, client, "8")

    offered = installed(facts)
    assert not NOT_IMAGE_DECODERS & offered.keys()
    assert offered  # an image decoder remains
    for alternative in offered.values():
        assert alternative.outputs[:1] == ("IMAGE",)
        assert {("samples", "LATENT"), ("vae", "VAE")} <= {
            (p.name, p.type) for p in alternative.ports
        }


def test_discovery_stays_within_the_graph_and_asks_no_general_question(target: Path) -> None:
    session = recorded_session()
    with editor_client(session) as client:
        discover(target, client, "8")

    asked = {arguments["node_type"] for _, arguments in session.calls}
    assert asked and asked <= GRAPH_TYPES


def test_a_missing_model_stays_visible_with_the_recorded_choices_and_is_not_replaced(
    target: Path,
) -> None:
    before = git(target, "rev-parse", "HEAD")
    with editor_client() as client:
        facts = discover(target, client, "4")

    (missing,) = facts.missing_resources
    assert (missing.node_id, missing.key, missing.alternatives) == (
        "4", "ckpt_name", CHECKPOINT_CHOICES,
    )
    assert dict(facts.subject.controls)["ckpt_name"] == "v1-5-pruned-emaonly.safetensors"
    assert git(target, "status", "--porcelain") == "" and git(target, "rev-parse", "HEAD") == before


# Three answers that are not the same


def test_a_type_with_no_installed_neighbour_is_none_known_not_unavailable(target: Path) -> None:
    with editor_client() as client:
        facts = discover(target, client, "4")

    assert facts.outcome == "none_known"
    assert facts.alternatives == ()


def test_an_answer_that_lists_names_without_definitions_is_incomplete_not_empty(
    target: Path,
) -> None:
    session = recorded_session(VAEDecode=reply(recorded_listing()))
    with editor_client(session) as client:
        facts = discover(target, client, "8")

    assert facts.outcome == "incomplete"
    assert facts.alternatives == ()


def test_an_unreachable_catalog_is_unavailable_and_the_draft_stays_inspectable(
    target: Path,
) -> None:
    session = ScriptedSession(node_info_replying("connect ECONNREFUSED", is_error=True))
    with editor_client(session) as client:
        facts = discover(target, client, "8")

    assert facts.outcome == "unavailable"
    assert facts.alternatives == ()
    assert (facts.subject.node_id, facts.subject.class_type) == ("8", "VAEDecode")
    assert {(e.input, e.source_node, e.source_slot) for e in facts.subject.inbound} == {
        ("samples", "3", 0),
        ("vae", "4", 2),
    }


# Data the editor must not receive


def test_no_credential_environment_value_path_or_image_byte_reaches_the_editor(
    target: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COMFYUI_API_KEY", "sk-test-credential-value")
    monkeypatch.setenv("COMFY_OPT_UNRELATED", "unrelated-environment-value")
    use_available_checkpoint(target)
    two_image_slots_one_bound(target)
    image = (target / "input" / "ref.png").read_bytes()

    with editor_client() as client:
        facts = discover(target, client, "8")

    text = f"{facts!r} {facts.original!r}"
    for private in (
        "sk-test-credential-value",
        "unrelated-environment-value",
        str(tmp_path),
        str(Path.home()),
        "input/ref.png",
        repr(image),
    ):
        assert private not in text


# One set of facts, a real edit, two drivers


def propose_tiles(target: Path, facts: Facts) -> None:
    """A scripted editor asked to decode in tiles. It reads only the facts: the alternative whose
    ports take every current connection, whose output feeds the current consumers and which
    declares a tile control. It keeps every connection and starts each new control at its
    default."""
    kept = {(e.input, e.type) for e in facts.subject.inbound}
    wanted = {o.type for o in facts.subject.outbound}
    (chosen,) = [
        alternative
        for alternative in facts.alternatives
        if kept <= {(p.name, p.type) for p in alternative.ports}
        and wanted <= set(alternative.outputs)
        and any("tile" in control.name for control in alternative.controls)
    ]
    defaults = {control.name: control.default for control in chosen.controls}

    def retype(graph: dict[str, Any]) -> None:
        graph["8"]["class_type"] = chosen.class_type
        graph["8"]["inputs"].update(defaults)

    edit_template(target, retype)
    edit_surface(target, "misc.yaml", lambda document: document.update({"8": defaults}))


def test_a_tiling_request_becomes_the_recorded_structural_edit_for_either_driver(
    target: Path,
) -> None:
    use_available_checkpoint(target)
    with editor_client() as client:
        propose_tiles(target, discover(target, client, "8"))

    directed = prepare_change(target, recorded_source(), scope=["8"])
    searched = make_adapter(Connector(recorded_source())).check(
        diff_from_parent(target), check_context(target)
    )

    difference = directed.difference
    assert [(c.node_id, c.before, c.after) for c in difference.nodes] == [
        ("8", "VAEDecode", "VAEDecodeTiled")
    ]
    assert {(c.node_id, c.key, c.kind, c.after) for c in difference.controls} == {
        ("8", key, "added", value) for key, value in TILED_DEFAULTS.items()
    }
    assert difference.links == () and len(difference.preserved_links) == 9
    assert directed.objections == () and searched == []
    assert directed.ready is True


def test_the_facts_driven_edit_on_a_protected_node_is_still_refused(target: Path) -> None:
    use_available_checkpoint(target)
    with editor_client() as client:
        propose_tiles(target, discover(target, client, "8"))

    found = prepare_change(target, recorded_source(), scope=["9"]).objections

    assert mentions(found, "8", "scope")


def test_an_alternative_that_was_not_offered_is_refused_for_its_port_type(target: Path) -> None:
    audio = recorded_catalog((*GRAPH_TYPES, "VAEDecodeAudio"))
    use_available_checkpoint(target)
    edit_template(target, lambda graph: graph["8"].update(class_type="VAEDecodeAudio"))

    found = prepare_change(target, FakeCatalogSource(audio), scope=["8"]).objections

    assert mentions(found, "9", "images", "IMAGE", "AUDIO")


# The exact lookup that import and checks depend on


@pytest.mark.parametrize("class_type", ["VAEDecode", "VAEDecodeTiled"])
def test_an_exact_catalog_read_returns_only_the_type_asked_for(class_type: str) -> None:
    with editor_client() as client:
        catalog = client.node_catalog((class_type,))

    assert set(catalog.nodes) == {class_type}
