# Primer: artokun `comfyui-mcp` server and the `comfy` Claude Code plugin

This is a reference for working with the upstream project comfy-opt depends on, scoped to what comfy-opt uses or must avoid. It records upstream facts, not comfy-opt decisions; the architecture, ADRs and code own those. Verified 2026-12-14 against upstream release 0.52.208 (a local clone of the repository) and a live server driven through the installed plugin against ComfyUI 0.47.0. Anything marked **unverified** was read from tool descriptions or the changelog and has not been exercised against a live run.

## The pin

The server version used to verify this reference was `comfyui-mcp@0.52.208`. Earlier releases had a different tool surface. The surface changed incompatibly:

- 0.49.0 made a compact three-meta-tool surface (`list_tools`, `describe_tool`, `call_tool`) the default and began folding tools into action-parameterized ones.
- 0.50.0 finished the consolidation (roughly 143 tools into about 37) and restored the full surface as the default, with `--compact` as the opt-in.
- Every retired name is kept in a ledger. Calling one returns an error naming its replacement action instead of failing as an unknown tool, so a stale facade fails loudly, not silently.

Moving a facade across such a change is a facade change, not a constant change; verify each operation against the release in use.

The plugin does not honor any pin. Its launcher runs a global `comfyui-mcp` install if present and otherwise `npx -y comfyui-mcp` with no version, so a plugin session inspects latest, not whatever comfy-opt pins.

## Tool mapping for the facade

The server supports more actions than the facade permits. The facade's operation registry determines its restricted tool and action lists. In particular, upstream graph validation, queue listing, cancellation and clearing do not imply access through the adapter. Historical tool names in older examples may now name actions under a different tool.

This table records the upstream surface independently of the adapter registry. The compatibility tests read the heading and three columns to distinguish retired names from current tools and actions.

| Need | Retired name | Current |
| --- | --- | --- |
| Submit an API workflow | `enqueue_workflow` | `enqueue_workflow` with `action:"enqueue"` |
| ComfyUI graph-shape check | `validate_workflow` | `create_workflow` with `action:"validate"` |
| Node catalog entry | `get_node_info` | `create_workflow` with `action:"node_info"` |
| One job's state | `get_job_status` | `queue` with `action:"status"` |
| Queue contents | `get_queue` | `queue` with `action:"list"` |
| Interrupt the running job | `cancel_job` | `queue` with `action:"cancel"` |
| Clear pending jobs | `clear_queue` | `queue` with `action:"clear"` |
| Run history and outputs | `get_history` | `get_history` with `action:"list"`; `action:"diagnose"` explains a failed run |
| Runtime logs | `get_logs` | `get_system_stats` with `action:"logs"` |
| Connectivity and health | `get_system_stats` | `get_system_stats` with `action:"stats"` or `"health"` |
| Installed models | `list_local_models` | `list_local_models` with `action:"list"` |
| Upload a reference image | `upload_image` | `upload_image` with `action:"image"` |
| Fetch an output file | `get_image` | `get_image` with `action:"get"` and a `save_dir` |
| Saved workflow, API form | `get_workflow` (`format=api`) | `get_workflow` with `action:"get"` or `"strip"` |

`list_nodes` never existed. `analyze_workflow` became `get_workflow` with `action:"analyze"` and still reads a saved library file; `get_workflow` with `action:"query"` and `graph` takes an inline graph.

## Behavior that matters to comfy-opt

**Seeds.** Earlier releases rewrote seeds unless `disable_random_seed` was set (verified in the feasibility spike). In the current tool, `action:"enqueue"` uses seeds exactly as supplied and `disable_random_seed` is a documented no-op for it; the flag applies only to `rerun` and `run_template`. Confirmed live on 2026-12-15: a fixed-seed submission of 42 ran with 42 in ComfyUI's own history record. Keep the facade's seed-recording independent of either behavior. The history read cannot settle it: `get_history` `action:"list"` returns a markdown summary (status, timing, cached nodes, output files) that carries no submitted inputs, so the check reads ComfyUI's own `/history/<prompt_id>` record, whose `prompt` entry holds the graph as ComfyUI ran it.

**ComfyUI graph-shape check.** The output is markdown, not JSON: an error section, a warning section and a graph-health section. Verified live: it reports unknown node types, dangling references and enum values not in the list (`value_not_in_list`, which earlier releases missed), and warns on a missing output node. It still reports no error for `steps` below the minimum or `cfg` far above the maximum, so numeric ranges and value types remain ComfyUI's own submission check. `health:false` drops the graph-health section. It accepts a string or object, in API or UI format. The facade must parse prose, so treat the format as unstable.

**Node catalog.** `node_type` is a case-insensitive substring filter, not an exact match. The default response is a structural summary with a different shape from raw `/object_info` (enums collapsed to a count, names under `input_required`). `verbose:true` returns raw entries keyed by node name with `input`, `input_order` and tooltips, which is the shape the current parser reads. More than 20 matches returns a name list only, even when verbose; a filter such as `VAEDecode` matched 11 nodes and `KSampler` 15, so short class names that substring-match many custom nodes can fall over the cap. `refresh:true` discards the server's memoized snapshot, needed after ComfyUI is restarted outside the server or models are added out of band. Recorded live on 2026-12-15 (the re-recorded fixture holds an over-cap listing and the no-match prose): a filter with no match returns the prose `No nodes found matching "<filter>"`, not JSON; a verbose answer is one JSON object keyed by node name, and a filter returns every substring match, so `KSampler` also returns `KSamplerAdvanced` and `KSamplerSelect`; over the cap the answer is a JSON object `{count, nodes:[{name, display_name, category, description}], hint}` with no input definitions. An exact class type that substring-matches more than 20 nodes therefore cannot be resolved by this call, because the filter is the name itself. Unverified: whether every class type in a real template resolves under the cap; the smoke import resolved the imported t2i template's types.

**Submission and job state.** Fixed-seed submission and completion have been exercised live. The full response shapes below come from the pinned source, including the unverified partial-rejection case. `enqueue_workflow` `action:"enqueue"` takes the API graph as `workflow` and returns JSON `{status:"enqueued", prompt_id, queue_remaining}`, plus `rejected_outputs` when ComfyUI accepted the request but rejected some outputs. `queue` `action:"status"` takes `prompt_id` and returns JSON with `running`, `pending` and `done` booleans and, once done, `status_str`.

**Job state.** `queue` `action:"status"` returns `done:false` with `found:false` when ComfyUI has no record, for example after a restart; that is not a completion. It also returns `text_outputs` for text-preview nodes. Outputs of image jobs come from `get_history` `action:"list"`. Video nodes such as VideoHelperSuite may not register in history, and `get_image` `action:"list_outputs"` is only authoritative on a local ComfyUI.

**Rejected graph.** Confirmed live on 2026-12-15 (a missing checkpoint file answered `ComfyUI rejected the workflow (400): Prompt outputs failed validation` with a `- CheckpointLoaderSimple (node 4): Value not in list (...)` line); the rest read from the pinned release's source. When ComfyUI answers the submission with an HTTP error, `enqueue_workflow` `action:"enqueue"` returns a tool error (`isError`) whose text is a JSON envelope `{"error", "message", "details"}`. A graph ComfyUI rejects carries `error:"WORKFLOW_EXECUTION_ERROR"`, a message of the form `ComfyUI rejected the workflow (<status>)` followed by one `- <class> (node <id>): <message>` line per node error, and `details` with the status and ComfyUI's `node_errors`. An empty or unreadable error body, and a connection failure, carry `error:"CONNECTION_ERROR"`; a 200 whose body cannot be read carries `ENQUEUE_UNVERIFIED` and means the graph may already be queued. The two cases must be told apart by the envelope's `error`, not by the tool-error flag.

**Run history.** Parsed live on 2026-12-15: a completed run's markdown read back one output file per `SaveImage`; the failure and cached-node sections remain read from the pinned release's source. `get_history` `action:"list"` with `prompt_id` answers markdown: `## Execution: <id>`, a `**Status**: <status_str> | Completed: <bool>` line, optional duration, cached-node and error sections, and `### Outputs (<n> nodes)`. Each output node is `- Node <id>: <key> → **<file> (type=<type>), …**` on one line when it has one key, or `- Node <id>:` with an indented `  - <key> → **…**` line per key (other keys render as `  - <key>: <value>`). Media keys are `images`, `videos`, `video` and `gifs`; a file under a subfolder is written `<subfolder>/<filename>`; a node with nothing renders `- Node <id>: (empty output object)`. A run the history does not hold answers `No history found for prompt <id>.`. A failed run's `queue` `action:"status"` also carries an `error` object (`node_id`, `node_type`, `exception_message`, `exception_type`, `traceback`, `is_oom`, and `current_inputs`, which can echo input values and must not be recorded).

**Output retrieval.** Confirmed live on 2026-12-15: `get_image` saved the output into the requested directory and the retained file decoded as a 512x512 PNG; the rest read from the pinned release's source. `get_image` `action:"get"` takes `filename`, `subfolder`, `type` and an absolute `save_dir`, saves the file there under its base name, and answers a text block `Saved to: <path>` followed by an inline preview for images (`max_preview_dimension` and `max_preview_bytes` bound the preview, never the saved file). A save that fails answers `NOT SAVED…` in the same block and is not a tool error, so the file's presence is the only proof. The server process writes the file, so `save_dir` is a path on the machine running the server.

**Reference upload.** Read from the pinned release's source, not yet exercised live. `upload_image` `action:"image"` takes the absolute `source_path` of a local file and an optional `filename` override, and answers prose containing a line `Filename: <reference>`; that reference, which may carry a subfolder, is what a loader node must be given. What ComfyUI does with a second upload of the same name is unverified.

**Logs.** `get_system_stats` `action:"logs"` returns at most 2000 trailing lines with optional keyword filter. Read from the pinned release's source and ComfyUI's logger, not yet exercised live: the server reads `/internal/logs`, which writes each entry as `<naive local ISO timestamp> - <message>` on the ComfyUI host, splits the text on newlines, strips ANSI codes and redacts secrets. A message with several lines leaves unprefixed continuation lines. An answer with no lines is the prose `No log lines found.`, and a failed read is a tool error whose text begins `Failed to fetch ComfyUI logs`. The timestamps carry no zone, so a window by clock needs the host's clock and zone; the facade's consumer windows by content instead.

**Model listing.** `list_local_models` `action:"list"` now asks ComfyUI's own models endpoint first, so it works against a remote ComfyUI and respects extra-path configuration. It falls back to a filesystem scan only for a local install, and for a remote one reports the listing as undetermined. This corrects the spike's finding that it was a filesystem-only scan. Confirmed live on 2026-12-15 by the scaffold check's smoke test: the answer is markdown text, not JSON. Each model type is a `## <type> (<count>)` heading followed by `- <file>` lines, where a filesystem-scan entry carries ` (<size> MB) — modified <time>` and any sidecar detail sits on indented lines below it. A verified empty install answers `No local models found.` Every other answer without headings is prose that says the listing could not be determined, and a listing that read only some categories ends with a `Partial listing` warning; neither means the models are absent, so the facade raises instead of returning an empty or short list. Model files carry any subfolder in their name, as ComfyUI's loaders list them.

**UI-to-API conversion.** `get_workflow` `action:"get"` with `format:"api"` converts a saved library workflow but keeps muted and bypassed nodes (flagged as muted, with no distinction between the two) and leaves Reroute and Primitive consumers pointing at absent nodes; the spike found this on an earlier release, and it needs the workflow saved into ComfyUI first. `action:"strip"` resolves Get/Set buses, Reroutes, subgraph definitions and bypassed or muted nodes into real connections, and accepts a file `path` or an inline `graph`, so no library write is needed. Verified live on 2026-12-14 with the spike's 13-node fixture (muted, bypassed, Reroute, PrimitiveNode and a custom node): the output matched the frontend's own API export node for node, including the Primitive's literal value and the bypass rewiring. Re-checked live on 2026-12-15 through the facade with an inline graph: the server's output again matched the frontend's export exactly, and comfy-opt's own conversion matched both except that it omits `_meta` (node titles). Read from source: `strip` with `graph` and `format:"api"` returns two text blocks, a summary with conversion notes and then the API graph as JSON. Unverified: subgraphs, group nodes, node types missing from the catalog, an unreachable ComfyUI, and whether it needs the live server when given an inline graph.

**Reachability.** `get_system_stats` `action:"stats"` returns JSON from ComfyUI's own system-stats endpoint and answers a tool error when ComfyUI cannot be reached, which makes it the facade's reachability probe. Confirmed live on 2026-12-15 (an unreachable address answered a tool error beginning `get_system_stats reported an error: fetch failed`), because the listing alone reports an unreachable ComfyUI as undetermined prose.

**Side effects.** The server hashes model files on first use and keeps a generation-tracking database, and `enqueue_workflow` logs settings to it. Its location depends on the install: inside the ComfyUI directory for a local install, otherwise under `~/.comfyui-mcp`. Spike output images accumulate in ComfyUI's own output directory; the runner must copy them and use a unique prefix per replica.

## Connecting and restricting

The server speaks stdio by default; `--http` serves streamable HTTP. `COMFYUI_URL` targets a specific instance. A non-loopback host selects remote mode, which skips local path auto-detection and disables local filesystem and process tools; `--force-remote` forces it for port-forwarded installs. `COMFYUI_PATH` is needed for anything that reads ComfyUI's disk. Real environment variables take precedence over stored keys. `COMFYUI_API_KEY` switches to Comfy Cloud, which comfy-opt does not target.

The consolidated tools mix read and write actions under one name, so a client-side allowlist by tool name no longer isolates writes. `list_local_models` includes `remove`, which deletes model files, and `queue` includes `clear` and `edit`. The server has its own restriction environment:

- `COMFYUI_MCP_TOOL_PRESET`: `readonly` withholds anything that queues, writes or spends; `safe` withholds installs, deletes and restarts but still renders.
- `COMFYUI_MCP_TOOL_ALLOW` and `COMFYUI_MCP_TOOL_DENY`: exact tool names; a withheld tool is never registered or reachable through `call_tool`.
- `COMFYUI_MCP_TOOL_ACTION_ALLOW`: exact `tool:action` pairs, for example `queue:list,queue:status`. When set, an action-bearing tool not listed cannot dispatch any action. No wildcards, by design.

These are process environment, so a different action set per agent role means a separate server process per role, or filtering at comfy-opt's MCP client.

Read from the pinned release's source (`src/tools/tool-surface-filter.ts`), not yet exercised live. The two lists act on different calls. `COMFYUI_MCP_TOOL_ACTION_ALLOW` is checked only for a call whose arguments carry an `action`; once it is set, such a call to any tool must match a listed pair exactly, and a refusal is a tool error whose text is `Action "<tool>:<action>" is withheld by COMFYUI_MCP_TOOL_ACTION_ALLOW.`. A call with no `action` is governed by the tool-level variables alone, so `restart_comfyui`, `install_custom_node` and the other action-free tools stay reachable unless `COMFYUI_MCP_TOOL_ALLOW` bounds the surface; when it is set, a tool not named is never registered, `panel_*` included. A variable that is set but empty, a malformed pair or an unknown preset makes the server refuse to start. The presets cannot serve a facade that submits: `safe` withholds `queue`, `list_local_models`, `upload_image` and `create_workflow` wholesale, and `readonly` also withholds `enqueue_workflow` and `get_image`, because the filter acts per tool. The facade therefore sets both lists and no preset. Compact mode's `call_tool` is a second path to every tool and should never be given to an agent. Tools that change the machine or leave it, never to be exposed to agents: `restart_comfyui`, `install_custom_node`, `install_comfyui`, `node_pack`, `download_model`, `workspace`, `runpod`, `train_*`, `apply_manifest`, `comfy_cli`, `upload_image` with `action:"output"` (sends bytes off the machine), and `list_local_models` with `action:"remove"`.

## The plugin

The plugin is a Claude Code convenience layer for a person or Claude session driving ComfyUI. comfy-opt's optimus roles do not run inside Claude Code and never load it. The plugin matters for three reasons: its skills are candidates for future domain guidance, its server launch differs from the facade's, and its hooks and agents affect any Claude Code session that has it installed, including smoke-test sessions.

**Layout.** The plugin directory holds a manifest (name `comfy`, version 0.1.0, independent of the server version), an MCP config, `commands/`, `skills/`, `agents/`, `hooks/` and `scripts/`. In Claude Code the server appears as `plugin:comfy:comfyui` with tools named `mcp__plugin_comfy_comfyui__<tool>`. The plugin launches the server with `--full`. A separate `plugin:comfy:civitai` server (Civitai's official MCP) is a different project with account-affecting tools, such as posting and messaging; ignore it for comfy-opt.

**Skills.** Each skill is a directory with a `SKILL.md` whose frontmatter has `name`, `description` and sometimes `globs`, plus optional `references/`. They are written for Claude Code driving ComfyUI interactively, so they name MCP tools (some by retired names), assume the Agent Panel and live canvas in places, and say little about closed-loop optimization. They are not drop-in prompts for comfy-opt's roles. Relevant groups:

- Core and cross-cutting: `comfyui-core` (workflow format, tool usage; about 280 lines), `troubleshooting` (error catalog; about 500), `model-compatibility` (per-family samplers, CFG, resolutions, loaders; about 440), `prompt-engineering`, `debug-render` (localizing a wrong render by running to a node), `color-correction` (measure-then-fix with `get_image` `action:"analyze_color"`).
- Model families: Flux, WAN (text-to-video, first-last-frame, extension), LTX-2, Qwen image and edit, Z-Image, ERNIE, Ideogram, ANIMA, Krea 2. Each carries sampler, CFG, resolution and model-file guidance that maps to surface keys.
- Setup and registry content such as `model-registry`, `installer-packs` and training skills concern installing and training, outside comfy-opt's loop.

The repository's single `LICENSE` is MIT and there is no nested license file. Some skills carry inline provenance comments crediting community forks (for example an HTML comment citing another fork's commit), so attribution on vendoring needs a per-file check, not only the root license.

**Agents.** Four read-and-advise agents (`comfy-explorer`, `comfy-debugger`, `comfy-optimizer`, `comfy-researcher`) with tools `Read, Glob, Grep, Bash, WebFetch, WebSearch`. `comfy-optimizer` analyzes a workflow for performance (redundant nodes, VRAM waste, wrong CFG or steps for the family), not for goal-score improvement; it is not an optimus role and the name invites confusion with comfy-opt.

**Hooks.** A pre-hook on `enqueue_workflow` checks ComfyUI reachability and warns under 1 GB free VRAM; the server auto-detects the port, probing 8188 then 8000. A pre-hook on `restart_comfyui` warns about unsaved work. A post-hook on every comfy tool injects completed-job summaries into the conversation. These affect only Claude Code sessions with the plugin installed.

**Slash commands.** `/comfy:gen`, `viz`, `debug`, `batch`, `convert`, `compare`, `recipe`, `install`, `gallery`, `node-skill` and `director` are session conveniences with no role in comfy-opt. `/comfy:convert` and `/comfy:compare` wrap the same tools the facade would call.

## Open items to verify against a live run

- Every class type in the shipped templates resolves through `node_info` with `verbose:true` under the 20-match cap, or the facade needs a fallback.
- `get_workflow` with `action:"strip"` on subgraphs, group nodes, a missing node type, and with ComfyUI unreachable.
- Determine whether graph-check markdown is stable enough for parsing.
- Verify that the restricted server withholds an excluded action. The live standalone run exercised allowed operations. It cannot establish denial of excluded operations.
- Verify the stored name on upload and repeat upload, the log window and prefix, and log behavior without `/internal/logs`. Confirm the treatment of unreadable successful enqueue responses without risking duplicate work.
