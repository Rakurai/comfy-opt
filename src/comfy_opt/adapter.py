"""Installable ComfyUI capabilities for Loam."""

from loam.adapter import Object

from comfy_opt import __version__
from comfy_opt.observe import MEASUREMENTS, observe
from comfy_opt.prepare import editable_copy, prepare
from comfy_opt.render import execute
from comfy_opt.validate import apply_edits, check_request, validate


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
        actions = [
            "create_workflow:node_info",
            "create_workflow:validate",
            "list_local_models:list",
            "list_packs:skill_list",
            "list_packs:skill_read",
        ]
        return [
            dict(
                name="comfyui",
                purpose="Discover resources and validate API graphs",
                effect="read",
                server=dict(
                    command="npx",
                    args=["-y", "comfyui-mcp@1.3.0"],
                    env={
                        "COMFYUI_URL": settings.get("comfyui_url", "http://127.0.0.1:8188"),
                        "COMFYUI_MCP_PANEL_AUTOINSTALL": "0",
                        "COMFYUI_MCP_AUTOUPDATE": "0",
                        "COMFYUI_MCP_TOOL_ALLOW": ",".join(
                            sorted({a.split(":")[0] for a in actions})
                        ),
                        "COMFYUI_MCP_TOOL_ACTION_ALLOW": ",".join(actions),
                    },
                ),
            ),
            dict(
                name="workflow",
                purpose="ComfyUI authoring and interpretation",
                effect="read",
                guidance="Edit workflow.json as API JSON with SaveImage. Inspect node_info and "
                "list_local_models before choosing unfamiliar nodes or checkpoints. Keep controls "
                "randomness as {path: pointer, start: integer, policy: fixed|random|increment} "
                "entries, frozen pointers unchanged, images keyed by loader node ID. Compare "
                "several seeds before attributing a visual change to one intervention. "
                "A model switch may require a matching encoder, VAE or sampler.",
            ),
        ]
