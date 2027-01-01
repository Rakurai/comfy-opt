"""A rejected media binding names whether the node is absent, the wrong class or has no widget."""

from pathlib import Path

from .test_controls import GRAPH, STEPS, apply, seed


def test_invalid_media_binding_names_the_actual_defect(tmp_path: Path) -> None:
    pose = tmp_path / "pose.png"
    pose.write_bytes(b"x")
    inputs = {"pose": pose}
    no_widget = GRAPH | {"7": {"class_type": "LoadImage", "inputs": {}}}
    cases = {
        "9": ("does not exist", GRAPH),
        "5": ("EmptyLatentImage, not a LoadImage", GRAPH),
        "7": ("lacks its image widget", no_widget),
    }
    for node, (expected, graph) in cases.items():
        controls, problems, written = apply(
            tmp_path, STEPS, seed(), {"images": {node: "pose"}}, graph=graph, inputs=inputs
        )
        assert len(problems) == 1 and expected in problems[0]
        assert controls == seed() and written == graph
    loader = {"class_type": "LoadImage", "inputs": {"image": "a.png"}}
    valid = GRAPH | {"7": loader}
    result, problems, _ = apply(
        tmp_path, STEPS, seed(), {"images": {"7": "pose"}}, graph=valid, inputs=inputs
    )
    assert problems == [] and result["images"] == {"7": "pose"}
