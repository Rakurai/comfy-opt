"""Installable ComfyUI capabilities for Loam."""

import sys
from pathlib import Path

from loam.adapter import Object

from comfy_opt import __version__
from comfy_opt.observe import MEASUREMENTS, observe
from comfy_opt.prepare import editable_copy, prepare
from comfy_opt.render import execute
from comfy_opt.validate import apply_edits, check_request, validate

_PLUGIN = Path(__file__).with_name("comfy-opt-plugin")
_BUILDER = Path(__file__).with_name("builder.md").read_text().strip()


class ComfyOpt:
    prepare = staticmethod(prepare)
    editable_copy = staticmethod(editable_copy)
    execute = staticmethod(execute)
    observe = staticmethod(observe)
    apply_edits = staticmethod(apply_edits)
    validate = staticmethod(validate)
    check_request = staticmethod(check_request)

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
            policies=["fixed", "increment", "random"],
            measurements=MEASUREMENTS,
            inputs="Bind LoadImage nodes by node ID to supplied image names.",
            constraints="One prompt per draw. Shared or frozen inputs cannot vary independently.",
            limits={},
        )

    def equipment(self, settings: Object) -> list[Object]:
        new = _PLUGIN / "skills" / "new-workflow"
        return [
            dict(
                name="workflow", purpose="Edit ComfyUI API graphs", effect="edit", guidance=_BUILDER
            ),
            dict(
                name="comfy-opt",
                purpose="Workflow editing skills",
                effect="edit",
                skill=str(_PLUGIN),
            ),
            dict(
                name="templates",
                purpose="Starting workflows",
                effect="edit",
                templates={
                    file.stem: str(file) for file in sorted((new / "templates").glob("*.json"))
                },
                new_workflow=(new / "SKILL.md").read_text().partition("\n---\n")[2].strip(),
            ),
            dict(
                name="comfyui",
                purpose="Look up installed nodes and models",
                effect="read",
                server=dict(
                    command=sys.executable,
                    args=["-m", "comfy_opt.lookups"],
                    env={"COMFYUI_URL": settings.get("comfyui_url", "http://127.0.0.1:8188")},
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
