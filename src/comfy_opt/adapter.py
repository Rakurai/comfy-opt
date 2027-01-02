"""Installable ComfyUI capabilities for Loam."""

import json
import os
import sys
from pathlib import Path

from loam.adapter import Object

from comfy_opt import __version__
from comfy_opt.editor import inspect_workflow, lock_controls, scalar_fields
from comfy_opt.gallery import resource_env
from comfy_opt.movies import inspect_media, media_frame
from comfy_opt.observe import MEASUREMENTS, METHODS, observe
from comfy_opt.prepare import editable_copy, prepare
from comfy_opt.render import execute
from comfy_opt.sources import MAX_SEED
from comfy_opt.validate import POLICIES, apply_edits, check_request, must_keep, validate

_PLUGIN = Path(__file__).with_name("comfy-opt-plugin")
_BUILDER = Path(__file__).with_name("builder.md").read_text().strip()


def _changes_schema() -> Object:
    """Structured output for a delegated delta. No field implies replacement."""
    pointer = {"type": "string", "description": "Workflow JSON pointer, e.g. /5/inputs/seed"}
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "randomness": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["path"],
                    "properties": {
                        "path": pointer,
                        "policy": {"type": "string", "enum": list(POLICIES)},
                        "start": {"type": "integer", "minimum": 0, "maximum": MAX_SEED},
                    },
                },
            },
            "frozen": {"type": "array", "items": pointer},
            "images": {
                "type": "object",
                "description": "Map LoadImage or LoadVideo IDs to supplied media labels.",
                "additionalProperties": {"type": "string", "minLength": 1},
            },
        },
    }


class ComfyOpt:
    inspect_media = staticmethod(inspect_media)
    media_frame = staticmethod(media_frame)
    prepare = staticmethod(prepare)
    editable_copy = staticmethod(editable_copy)
    execute = staticmethod(execute)
    observe = staticmethod(observe)
    apply_edits = staticmethod(apply_edits)
    validate = staticmethod(validate)
    check_request = staticmethod(check_request)
    must_keep = staticmethod(must_keep)
    inspect_workflow = staticmethod(inspect_workflow)
    scalar_fields = staticmethod(scalar_fields)
    lock_controls = staticmethod(lock_controls)

    def describe(self) -> Object:
        return dict(
            name="comfy-opt",
            revision=__version__,
            artifact_name="workflow.json",
            operations=["change", "execute", "observe"],
            editable_copy=True,
            sources=["API JSON", "ComfyUI workflow JSON", "PNG with prompt metadata"],
            directory=["workflow.json"],
            edits="RFC 6902 JSON Patch",
            settings={
                "comfyui_url": "http://127.0.0.1:8188",
                "workflows_dir": "",
                "output_dir": "",
                "input_dir": "",
            },
            controls={"randomness": [], "frozen": [], "images": {}},
            policies=list(POLICIES),
            methods=METHODS,
            measurements=MEASUREMENTS,
            inputs="Bind LoadImage or LoadVideo nodes by ID to supplied media names.",
            constraints="One prompt per draw. Shared or frozen inputs cannot vary independently.",
            limits={},
        )

    def equipment(self, settings: Object) -> list[Object]:
        env = resource_env(settings.get("comfyui_url", "http://127.0.0.1:8188"))
        guidance = _BUILDER
        if "COMFY_OPT_TEMPLATES" in env:
            guidance += (
                "\nIf you lack a pattern, search_templates by operation and inspect_template "
                "on one relevant hit. Use it as evidence only. Only listed starters work with "
                "start_from."
            )
        new = _PLUGIN / "skills" / "new-workflow"
        start = (new / "SKILL.md").read_text().partition("\n---\n")[2].strip()
        if checkpoint := os.environ.get("COMFY_OPT_TXT2IMG_CHECKPOINT", "").strip():
            start += (
                f"\n\ntxt2img checkpoint: {json.dumps(checkpoint, ensure_ascii=False)}. "
                "Use it only for a compatible request with no specified model. "
                "Verify it in checkpoints first. Report a missing choice without substituting."
            )
        return [
            dict(
                name="workflow",
                purpose="Edit ComfyUI API graphs",
                effect="edit",
                guidance=guidance,
                controls_schema=_changes_schema(),
            ),
            dict(
                name="comfy-opt",
                purpose="Workflow editing skills",
                effect="edit",
                skill=str(_PLUGIN),
            ),
            dict(
                name="templates",
                purpose="Starter graphs with replaceable model, size and sampler defaults",
                effect="edit",
                templates={
                    file.stem: str(file) for file in sorted((new / "templates").glob("*.json"))
                },
                new_workflow=start,
            ),
            dict(
                name="comfyui",
                purpose="Check local resources and workflow references",
                effect="read",
                server=dict(
                    command=sys.executable,
                    args=["-m", "comfy_opt.lookups"],
                    env=env,
                ),
            ),
            dict(
                name="rubric",
                purpose="Choose measurements and summaries",
                effect="read",
                guidance=(
                    "Reuse an existing question when it measures the same thing. Preserve its "
                    "wording and references. Prefer direct measurements for observable facts. "
                    "For visual judgments choose a statement, closed choices, an anchored rating "
                    "or a short description. Name the subject, define what counts and identify "
                    "the reference. Include absence in the rating scale when absence is a bad "
                    "outcome. Leave an undefined measurement unavailable. Select only useful "
                    "outputs and summaries. A measurement describes evidence. A target belongs "
                    "to the caller. If no method answers the question, explain the limitation "
                    "and offer a clearly labeled approximation when useful."
                ),
            ),
            dict(
                name="comparisons",
                purpose="Interpret sample variation",
                effect="read",
                guidance="Fixed seeds can reuse a cached output. Increment advances across runs. "
                "Random seeds vary each draw. Compare several seeds before attributing a visual "
                "difference to one edit. Keep linked and frozen sources consistent.",
            ),
        ]
