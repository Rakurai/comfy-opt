# Artokun integration

The adapter uses the locally cached package listed in the [setup guide](../README.md).
Every invocation uses the project's ComfyUI URL and restricts both the tool
and its action. A tool name alone can include actions that change the installation.

| Caller | Upstream action | Result and limits |
| --- | --- | --- |
| [UI conversion](../src/comfy_opt/prepare.py) | `get_workflow:strip` | Pass the saved UI graph inline and request API JSON. Review conversion warnings and the resulting graph before approval. |
| [Node lookup](../src/comfy_opt/lookups.py) | `create_workflow:node_info` | Request a class by name. Verbose mode includes choices. Broad matches can return suggestions without definitions. |
| [Model lookup](../src/comfy_opt/lookups.py) | `list_local_models:list` | The folder choices mirror the pinned package’s `MODEL_SUBDIRS`. Check them when upgrading. A partial or unavailable listing cannot establish that a model is missing. |

Only the two lookups are exposed as agent tools. The adapter reads PNG prompt
metadata directly and uses ComfyUI's installed definitions for mechanical
validation and exact field choices. See [architecture](architecture.md) for
precision limits, native execution and targeted cancellation.

[Historical upstream investigation](history/artokun-1.3.0.md)
