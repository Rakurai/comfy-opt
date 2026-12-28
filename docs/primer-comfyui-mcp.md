# Primer: the `comfyui-mcp` server

This is a reference for the upstream server the facade drives, covering the adapter's tools and capabilities relevant to direct agent use. It records upstream facts, not comfy-opt decisions. The facts hold for the release the facade pins. Anything marked **unverified** was read from the server's source and has not been exercised against a live run.

The server's tool surface changed incompatibly between releases: tools were folded into action-parameterized ones, and a retired name returns an error naming its replacement, so a stale facade fails loudly. A facade change, not a constant change, moves the facade across such a change. The `comfy` Claude Code plugin ignores any pin and runs the latest server, so a plugin session is not evidence of what the pinned release does.

## Tool mapping for the facade

The facade is the only code that names these. The middle column is the retired name; the right column is the pinned surface.

| Need | Retired name | Current |
| --- | --- | --- |
| Submit an API workflow | `enqueue_workflow` | `enqueue_workflow` with `action:"enqueue"` |
| Node catalog entry | `get_node_info` | `create_workflow` with `action:"node_info"` |
| One job's state | `get_job_status` | `queue` with `action:"status"` |
| Run history and outputs | `get_history` | `get_history` with `action:"list"` |
| Runtime logs | `get_logs` | `get_system_stats` with `action:"logs"` |
| Reachability | `get_system_stats` | `get_system_stats` with `action:"stats"` |
| Installed models | `list_local_models` | `list_local_models` with `action:"list"` |
| Upload a reference image | `upload_image` | `upload_image` with `action:"image"` |
| Fetch an output file | `get_image` | `get_image` with `action:"get"` and a `save_dir` |

## Capabilities outside the adapter allowlist

**UI conversion.** `get_workflow` with `action:"strip"`, an inline `graph` and `format:"api"` converts a UI export without a library write or render. For UI input the first text block summarizes the conversion and reports warnings. The second contains the API graph as JSON. A successful call can still report a lost connection or a substituted value. The same action accepts `graph`, `path` or `filename`. In the pinned source, `toolActionAllowed` matches only the tool name and action. The action allowlist cannot require inline data or restrict path prefixes. An inline example does not establish filesystem isolation.

Live checks on 14 and 15 December 2026 matched the frontend API export for a 13-node fixture with muted and bypassed nodes, a reroute, a primitive and a custom node. The second check used an inline graph. These checks did not establish fidelity for subgraphs, group nodes or missing node types, or behavior when ComfyUI is unavailable.

**PNG metadata.** Unverified live. `get_workflow` with `action:"from_image"` takes an absolute `image_path`. The handler returns the embedded API prompt and UI workflow in separate sections when present. The output depends on what the image contains and does not establish the job identity.

## Behavior that matters to comfy-opt

**Seeds.** `action:"enqueue"` uses seeds exactly as supplied; `disable_random_seed` is a no-op for it and applies only to `rerun` and `run_template`. The history read cannot confirm this: `get_history` `action:"list"` returns a markdown summary that carries no submitted inputs. ComfyUI's own `/history/<prompt_id>` record holds the graph as ComfyUI ran it in its `prompt` entry.

**Node catalog.** `node_type` is a case-insensitive substring filter, so `KSampler` also returns `KSamplerAdvanced` and `KSamplerSelect`. The default response is a structural summary with a different shape from raw `/object_info`; `verbose:true` returns one JSON object keyed by node name with `input`, `input_order` and tooltips, which is the shape the parser reads. More than 20 matches returns only `{count, nodes:[{name, display_name, category, description}], hint}` with no input definitions, even when verbose, so an exact class type that substring-matches more than 20 nodes cannot be resolved by this call. A filter with no match returns the prose `No nodes found matching "<filter>"`, not JSON. `refresh:true` discards the server's memoized snapshot, needed after ComfyUI is restarted outside the server or models are added out of band. Unverified: whether every class type in a real template resolves under the cap.

**Submission.** `enqueue_workflow` `action:"enqueue"` takes the API graph as `workflow` and returns JSON `{status:"enqueued", prompt_id, queue_remaining}`, plus `rejected_outputs` when ComfyUI accepted the request but rejected some outputs (unverified).

**Job state.** `queue` `action:"status"` takes `prompt_id` and returns JSON with `running`, `pending` and `done` booleans and, once done, `status_str`. It returns `done:false` with `found:false` when ComfyUI has no record, for example after a restart; that is not a completion. A failed run also carries an `error` object (`node_id`, `node_type`, `exception_message`, `exception_type`, `traceback`, `is_oom`, and `current_inputs`, which can echo input values and must not be recorded). Outputs of image jobs come from `get_history`. Video nodes such as VideoHelperSuite may not register in history.

**Stopping a job.** The `queue` tool's actions are `list`, `status`, `get_workflow`, `move`, `edit`, `cancel`, `cancel_queued` and `clear`. `cancel` sends ComfyUI an interrupt and then waits and verifies that the job stopped, so it blocks for up to about 40 seconds. With a `prompt_id` it interrupts only when that job is the running one; a job that is not running answers that there is nothing to interrupt, and a pending job is left queued. An interrupt ComfyUI does not honor escalates to freeing VRAM and models, and a job still running after that is reported as wedged and answered as a tool error. A queue it cannot read is also a tool error, which marks the outcome unsettled and does not claim the cancel failed. `clear_pending:true` also drops every pending job. `cancel_queued` removes one pending job and answers a tool error for a job that is running or absent. Neither action has run against a live ComfyUI here (read from the server source, 22 December 2026).

**Rejected graph.** When ComfyUI answers the submission with an HTTP error, `enqueue` returns a tool error (`isError`) whose text is a JSON envelope `{"error", "message", "details"}`. A graph ComfyUI rejects carries `error:"WORKFLOW_EXECUTION_ERROR"`, a message of the form `ComfyUI rejected the workflow (<status>)` followed by one `- <class> (node <id>): <message>` line per node error, and `details` with the status and ComfyUI's `node_errors`. An empty or unreadable error body and a connection failure carry `error:"CONNECTION_ERROR"`. A 200 whose body cannot be read carries `ENQUEUE_UNVERIFIED` and means the graph may already be queued. The cases are told apart by the envelope's `error`, not by the tool-error flag.

**Run history.** `get_history` `action:"list"` with `prompt_id` answers markdown: `## Execution: <id>`, a `**Status**: <status_str> | Completed: <bool>` line, optional duration, cached-node and error sections, and `### Outputs (<n> nodes)`. Each output node is `- Node <id>: <key> → **<file> (type=<type>), …**` on one line when it has one key, or `- Node <id>:` with an indented `  - <key> → **…**` line per key. Media keys are `images`, `videos`, `video` and `gifs`; a file under a subfolder is written `<subfolder>/<filename>`; a node with nothing renders `- Node <id>: (empty output object)`. A run the history does not hold answers `No history found for prompt <id>.`.

**Output retrieval.** `get_image` `action:"get"` takes `filename`, `subfolder`, `type` and an absolute `save_dir`, saves the file there under its base name, and answers a text block `Saved to: <path>` followed by an inline preview for images (`max_preview_dimension` and `max_preview_bytes` bound the preview, never the saved file). A save that fails answers `NOT SAVED…` in the same block and is not a tool error, so the file's presence is the only proof. The server process writes the file, so `save_dir` is a path on the machine running the server.

**Reference upload.** `upload_image` `action:"image"` takes the absolute `source_path` of a local file and an optional `filename` override, and answers prose containing a line `Filename: <reference>`; that reference, which may carry a subfolder, is what a loader node must be given. Unverified: what ComfyUI does with a second upload of the same name.

**Logs.** `get_system_stats` `action:"logs"` returns at most 2000 trailing lines with an optional keyword filter. The server reads `/internal/logs`, which writes each entry as `<naive local ISO timestamp> - <message>` on the ComfyUI host, splits the text on newlines, strips ANSI codes and redacts secrets. A message with several lines leaves unprefixed continuation lines. An answer with no lines is the prose `No log lines found.`, and a failed read is a tool error whose text begins `Failed to fetch ComfyUI logs`. The timestamps carry no zone, so a window by clock needs the host's clock and zone. Unverified: behavior without `/internal/logs`.

**Model listing.** `list_local_models` `action:"list"` asks ComfyUI's own models endpoint first, so it works against a remote ComfyUI and respects extra-path configuration. It falls back to a filesystem scan only for a local install, and for a remote one reports the listing as undetermined. The answer is markdown text, not JSON: each model type is a `## <type> (<count>)` heading followed by `- <file>` lines, where a filesystem-scan entry carries ` (<size> MB) — modified <time>` and any sidecar detail sits on indented lines below it. A verified empty install answers `No local models found.` Every other answer without headings is prose that says the listing could not be determined, and a listing that read only some categories ends with a `Partial listing` warning; neither means the models are absent. Model files carry any subfolder in their name, as ComfyUI's loaders list them.

**Reachability.** `get_system_stats` `action:"stats"` returns JSON from ComfyUI's own system-stats endpoint and answers a tool error beginning `get_system_stats reported an error: fetch failed` when ComfyUI cannot be reached. The model listing alone reports an unreachable ComfyUI as undetermined prose.

**Side effects.** The server hashes model files on first use and keeps a generation-tracking database, and `enqueue_workflow` logs settings to it. Its location is inside the ComfyUI directory for a local install and otherwise under `~/.comfyui-mcp`. Output images accumulate in ComfyUI's own output directory, so the runner copies them and uses a unique prefix per replica.

## Connecting and restricting

The server speaks stdio by default; `--http` serves streamable HTTP. `COMFYUI_URL` targets a specific instance. A non-loopback host selects remote mode, which skips local path auto-detection and disables local filesystem and process tools; `--force-remote` forces it for port-forwarded installs. `COMFYUI_PATH` is needed for anything that reads ComfyUI's disk. `COMFYUI_API_KEY` switches to Comfy Cloud, which comfy-opt does not target.

The consolidated tools mix read and write actions under one name, so a client-side allowlist by tool name does not isolate writes. `list_local_models` includes `remove`, which deletes model files, and `queue` includes `clear`, `edit`, `move` and `cancel`, which interrupts whatever is running when no `prompt_id` is given. The server has its own restriction environment, set per process:

- `COMFYUI_MCP_TOOL_PRESET`: `readonly` withholds anything that queues, writes or spends; `safe` withholds installs, deletes and restarts but still renders. The presets cannot serve a client that submits, because they act per tool: `safe` withholds `queue`, `list_local_models`, `upload_image` and `create_workflow` wholesale, and `readonly` also withholds `enqueue_workflow` and `get_image`.
- `COMFYUI_MCP_TOOL_ALLOW` and `COMFYUI_MCP_TOOL_DENY`: exact tool names; a withheld tool is never registered or reachable through `call_tool`.
- `COMFYUI_MCP_TOOL_ACTION_ALLOW`: exact `tool:action` pairs, for example `queue:list,queue:status`, with no wildcards.

The two allow lists act on different calls. `COMFYUI_MCP_TOOL_ACTION_ALLOW` is checked only for a call whose arguments carry an `action`; once it is set, such a call to any tool must match a listed pair exactly, and a refusal is a tool error whose text is `Action "<tool>:<action>" is withheld by COMFYUI_MCP_TOOL_ACTION_ALLOW.`. A call with no `action` is governed by the tool-level variables alone, so `restart_comfyui`, `install_custom_node` and the other action-free tools stay reachable unless `COMFYUI_MCP_TOOL_ALLOW` bounds the surface; when it is set, a tool not named is never registered. A variable that is set but empty, a malformed pair or an unknown preset makes the server refuse to start. Compact mode's `call_tool` is a second path to every tool. These tools change the machine or leave it and must never be exposed to agents: `restart_comfyui`, `install_custom_node`, `install_comfyui`, `node_pack`, `download_model`, `workspace`, `runpod`, `train_*`, `apply_manifest`, `comfy_cli`, `upload_image` with `action:"output"` (sends bytes off the machine), and `list_local_models` with `action:"remove"`.

Source check of release 1.3.0 (npm package, `dist/tools/tool-surface-filter.js` and each tool's `action` enumeration): `COMFYUI_MCP_TOOL_ALLOW` bounds the registered tools to the exact names given, and a call carrying an `action` must then match a `COMFYUI_MCP_TOOL_ACTION_ALLOW` pair, so a tool or action not listed is unreachable. The filter wraps the registrar the compact `call_tool` catalog is built from, so that path is bounded by the same policy. The action enumerations include destructive members (`queue` `clear`, `list_local_models` `remove`, `upload_image` `output`) that the pairs omit.

Unverified live: that a restricted server withholds an excluded action. The live runs exercised only allowed operations.
