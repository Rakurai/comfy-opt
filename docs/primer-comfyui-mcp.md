# Artokun integration

The adapter uses the locally cached package listed in the [setup guide](../README.md).
Every invocation uses the project's ComfyUI URL and restricts both the tool
and its action. A tool name alone can include actions that change the installation.

| Caller | Upstream action | Result and limits |
| --- | --- | --- |
| [UI conversion](../src/comfy_opt/prepare.py) | `get_workflow:strip` | Pass the saved UI graph inline and request API JSON. Review conversion warnings and the resulting graph before approval. |
| [Node lookup](../src/comfy_opt/lookups.py) | `create_workflow:node_info` | Request a class by name. Verbose mode includes choices. Broad matches can return suggestions without definitions. Every call requests fresh definitions. |
| [Model lookup](../src/comfy_opt/lookups.py) | `list_local_models:list` | The folder choices mirror the pinned package’s `MODEL_SUBDIRS`. Check them when upgrading. Omitting the folder lists `checkpoints` only. A partial or unavailable listing cannot establish that a model is missing. |

Only the two lookups are exposed as agent tools. The adapter reads PNG prompt
metadata directly and uses ComfyUI's installed definitions for mechanical
validation and exact field choices. See [architecture](architecture.md) for
precision limits, native execution and targeted cancellation.

## Lookup connection

Each lookup server process serves one project. The first lookup opens an
upstream session that both lookups share. Listing tools works without starting
Artokun, even when the upstream package is unavailable. The upstream process allows only
`create_workflow` and `list_local_models`, and only the `node_info` and `list`
actions. The session closes with the server, which also ends the upstream
process. Each call is limited to 45 seconds. A call that times out or is
cancelled is abandoned without closing the session. If the upstream process
exits, lookups fail until the server restarts.

Nothing is cached by the adapter. Model listings are read from ComfyUI on every
call.

The agent sees the requested folder’s coverage and guidance for the exposed
actions. For an unlisted model category, inspect the relevant loader’s choices
with verbose node lookup. The pinned package does not support `ipadapter` or
`clip_vision` folders. Use `IPAdapterModelLoader` or `CLIPVisionLoader`. The
adapter removes upstream suggestions for tools and folders it does not expose.

[Historical upstream investigation](history/artokun-1.3.0.md)
