# Project resource lookups

The adapter uses the locally cached package listed in the [setup guide](../README.md).
Every invocation uses the project's ComfyUI URL and restricts both the tool
and its action. A tool name alone can include actions that change the installation.

| Caller | Upstream action | Result and limits |
| --- | --- | --- |
| [UI conversion](../src/comfy_opt/prepare.py) | `get_workflow:strip` | Pass the saved UI graph inline and request API JSON. Review conversion warnings and the resulting graph before approval. |
| [Node lookup](../src/comfy_opt/lookups.py) | `create_workflow:node_info` | Request a class by name. Verbose mode includes choices. Broad matches can return suggestions without definitions. Use refresh after changes. Verbose always refreshes. |
| [Model lookup](../src/comfy_opt/lookups.py) | `list_local_models:list` | The folder choices mirror the pinned package’s `MODEL_SUBDIRS`. Check them when upgrading. Omitting the folder lists `checkpoints` only. A partial or unavailable listing cannot establish that a model is missing. |
| Guide directory and excerpts | `list_packs` with `skill_list`, `skill_read`, `list` or `read_manifest` | `read_guide` matches words in names and descriptions. Only listed technique guides and pack manifests are readable. Examples can mention unavailable tools. |

## Official Comfy MCP

Set `COMFY_OPT_COMFY_MCP` to the absolute path of comfy-mcp 0.14.0 next to comfy-cli 1.33.0 for loopback projects. For dynamic classes, `node_info` uses the provider’s `nodes` get action to expand active keys and slot bounds. SaveVideo defaults to the managed branch. An unresolved branch needs a selection or fresh evidence. Compact lookups reuse the installed output flag for the session. A managed output warning applies even if the class feeds another saver. For truncated choices, request verbose detail. If the providers disagree on a capped list, the result remains marked incomplete. The adapter still validates the complete candidate.

Set `COMFY_OPT_TEMPLATES` to the installed directory containing index.json and the named graphs to enable `search_templates` and `inspect_template`. The adapter seeds a private CLI cache from the installed snapshot before each gallery operation. Missing files stop the read. Search runs upstream. Inspection checks one example's metadata, declared weights and notes. A weight match alone establishes neither compatibility nor readiness. Gallery entries cannot be passed to start_from.

## Lookup connection

The equipment server advertises available reads in `COMFY_OPT_RESOURCE_TOOLS`. Each project session starts providers lazily in separate processes with the same target. Agent calls cannot select a host, filesystem path or upstream operation. Each upstream call has a 45 second timeout. Closing the session discards the directory and schema caches. Restart the session on project changes or a provider restart. Use refresh on contradictory schema evidence. Model listings read live inventory.

The agent sees the requested folder’s coverage and guidance for the exposed
actions. For an unlisted model category, inspect the relevant loader’s choices
with verbose node lookup. The pinned package does not support `ipadapter` or
`clip_vision` folders. Use `IPAdapterModelLoader` or `CLIPVisionLoader`. The
adapter removes upstream suggestions for tools and folders it does not expose.

[Historical upstream investigation](history/artokun-1.3.0.md)
