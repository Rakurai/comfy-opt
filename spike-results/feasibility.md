# Feasibility spike findings

Evidence for roadmap feature 1. Status: partial. Question 2 (tool inventory) is answered without a running ComfyUI; questions 1, 3, 4, 5 and 6 are waiting for ComfyUI to be started. Dated 2026-12-08, environment as recorded in the roadmap.

## Question 2: MCP server tools (answered statically)

Probed by launching `npx comfyui-mcp@0.8.0` over stdio from an empty scratch directory with `COMFYUI_URL` set, sending the standard initialize and tool-listing requests. ComfyUI was not running; the server started and listed tools regardless. The server's own `serverInfo` reports version `0.1.0`, so the package version is the pin, not the reported version.

The server exposes 79 tools. Tools the architecture depends on, confirmed present: submit (`enqueue_workflow`), graph-shape check (`validate_workflow`), node catalog (`get_node_info`), model listing (`list_local_models`), job status, history, queue, cancel and clear-queue, and `get_logs`.

Differences from the design's assumptions:

- **No node-listing tool.** The per-role read allowlist assumed a `list_nodes` tool. It does not exist. `get_node_info` takes an optional node-type filter and summarizes when more than 20 types match. The allowlist drops `list_nodes` and relies on `get_node_info`.
- **`analyze_workflow` reads a saved workflow by filename.** It does not accept a graph, so it cannot inspect `template.json` or an assembled workflow. The design treated it as live structural analysis of the graph. It likely leaves the allowlist; the native workflow inspector covers the need.
- **`list_local_models` is a filesystem scan.** It requires `COMFYUI_PATH` (local installs only) and does not contact ComfyUI. Against an attached remote ComfyUI it would not work.
- **`enqueue_workflow` has a `disable_random_seed` option.** The server may randomize seeds on submission unless told not to. Seed discipline depends on controlling this; verify the default and behavior live before the runner is designed.
- **`get_logs` exists.** It returns ComfyUI runtime logs, filterable by keyword and line count. The attach-mode log-capture open item may be answerable through it; verify live that it covers a user-launched ComfyUI.
- **Dangerous tools are present.** The server can start, stop and restart ComfyUI, install and remove custom nodes and models, and download models. The per-role allowlist design is necessary, not optional, and the facade must never expose these.

## Still to answer

Questions 1 (proxy and local URL forms), 3 (graph-shape check agreement against real submissions), 4 (run artifacts and status path), 5 (vision analyst fitness) and 6 (local models as roles) need ComfyUI running and, for 5 and 6, the LiteLLM aliases. See the spike brief for each question's method and the decision it affects.
