from __future__ import annotations

from pathlib import Path

from comfy_opt.core.goal import GOAL_FILE, SIDECAR_FILE

GITIGNORE_FILE = ".gitignore"
OUTPUT_DIRECTORY = "output"

_GOAL_TEMPLATE = """\
# Starting goal for this target. Replace the placeholder axis below with the
# qualities you want the optimizer to improve, and add them one per axis.
# Weights are relative ratios; they are normalized to sum to one on load.
# Keep confidential values (prompts, descriptions, notes) in goal.trusted.yaml.
task_type: text_to_image
axes:
  - name: placeholder_axis
    description: Replace with what a good image looks like on this axis.
    weight: 1
# Input slots name the image loader nodes that take reference images. Declare
# one per node, then bind each to an image in bindings.yaml.
# input_slots:
#   - name: reference_image
#     node_id: "12"
"""

_GITIGNORE = f"{SIDECAR_FILE}\n{OUTPUT_DIRECTORY}/\n"


def write_goal_scaffold(target_dir: Path) -> list[str]:
    """Write a starting `goal.yaml` and a `.gitignore` under `target_dir`; return their paths.

    The `.gitignore` lists the trusted sidecar and the output directory. No sidecar is written.
    """
    (target_dir / GOAL_FILE).write_text(_GOAL_TEMPLATE, encoding="utf-8")
    (target_dir / GITIGNORE_FILE).write_text(_GITIGNORE, encoding="utf-8")
    return [GOAL_FILE, GITIGNORE_FILE]
