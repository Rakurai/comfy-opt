from __future__ import annotations

from pathlib import Path

BRIEF_FILE = "AGENTS.md"
INPUT_DIRECTORY = "input"
KEEP_FILE = f"{INPUT_DIRECTORY}/.gitkeep"
BINDINGS_FILE = "bindings.yaml"

_BRIEF = """\
# Setting up this target

This target was imported from a ComfyUI workflow. comfy-opt detects no model
family and fills in no defaults, so every choice below is yours. Work through
the steps in order. The goal and bindings files show their field shapes in
comments; read them rather than relying on this page, and see `docs/model.md`
in comfy-opt for the shapes of the others.

1. Inspect the template. `template.json` is the workflow in API form, and
   `source.json` is the workflow as it was exported. Read `template.json` to
   learn what each node does and which inputs matter for your goal.

2. Inspect the surfaces. The files under `surfaces/` list the inputs of the
   template that an optimizer may change. Decide which of them you want
   changed and which you do not.

3. Author the goal. `goal.yaml` holds the task type, the axes you want
   improved and their weights, and the input slots, which name the image
   loader nodes that take reference images. Replace the placeholder axis with
   your own.

4. Set freezes. `clo/policy.yaml` lists the inputs the optimizer must leave
   alone. Freeze anything whose value you have already settled.

5. Author the trusted sidecar. `goal.trusted.yaml` holds the confidential
   parts of the goal, such as prompts and descriptions you do not want
   committed. It is kept out of git.

6. Write the bindings file. `bindings.yaml` pairs each input slot with a
   reference image and says in your own words what that image is for.

7. Place the reference images under `input/`. Each image named in
   `bindings.yaml` must exist there.

When the files are in place, the checks that import runs report anything that
does not agree, such as a slot with no binding or a binding whose image is
missing. Resolve what they name before you run the optimizer.
"""

_BINDINGS = """\
# Reference images for the input slots declared in goal.yaml.
# Each entry binds one slot to one image under input/ and says what the image
# is for. Uncomment and edit the entry below, and add more as needed.
#
# bindings:
#   - slot: reference_image
#     image: input/example.png
#     purpose: What this image is for, in your own words.
bindings: []
"""


def write_setup_brief(target_dir: Path) -> list[str]:
    """Write the setup brief under `target_dir`; return its path."""
    (target_dir / BRIEF_FILE).write_text(_BRIEF, encoding="utf-8")
    return [BRIEF_FILE]


def write_input_scaffold(target_dir: Path) -> list[str]:
    """Write the `input/` placeholder and an empty `bindings.yaml`; return their paths."""
    (target_dir / INPUT_DIRECTORY).mkdir(exist_ok=True)
    (target_dir / KEEP_FILE).write_text("", encoding="utf-8")
    (target_dir / BINDINGS_FILE).write_text(_BINDINGS, encoding="utf-8")
    return [KEEP_FILE, BINDINGS_FILE]
