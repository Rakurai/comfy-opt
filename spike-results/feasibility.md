# Feasibility spike findings

Evidence for roadmap feature 1. Status: all six questions answered. Dated 2026-12-08. Provenance, not a current reference: questions 2, 3, 4 and 7 were run against `comfyui-mcp@0.8.0`, whose tool surface has since changed incompatibly. Tool names and server behavior below describe that release; the current surface and the facts the facade relies on are in `docs/primer-comfyui-mcp.md`, which supersedes them where they differ. Environment: ComfyUI 0.47.0 launched by the engineer with `make run`, Apple M4 Max (MPS), `comfyui-mcp@0.8.0` driven through the real MCP Python client, checkpoint Illustrious-XL, 512x512 six-step generations.

## Question 1: local requests and the proxy

Both `httpx` and `requests`, with the shell's proxy environment unchanged, reached ComfyUI (8188), Ollama (11434) and LiteLLM (4001) through both `localhost` and `127.0.0.1`. Only `curl` failed on `127.0.0.1`, because it ignores the `127.0.0.*` wildcard in the no-proxy list. No special proxy handling is needed for the Python clients; shell-level checks with `curl` should use `localhost` or `--noproxy '*'`.

## Question 2: MCP server tools (static probe)

`npx comfyui-mcp@0.8.0` over stdio lists 79 tools. The package version is the pin; the server's own `serverInfo` reports `0.1.0`. Tools the architecture depends on exist: submit (`enqueue_workflow`), graph-shape check (`validate_workflow`), node catalog (`get_node_info`), model listing (`list_local_models`), job status, history, queue, cancel, clear-queue and `get_logs`.

Differences from the design's assumptions:

- No node-listing tool exists. The per-role read allowlist assumed `list_nodes`; `get_node_info` with an optional node-type filter covers it.
- `analyze_workflow` loads a saved workflow by filename and cannot inspect a graph passed to it. It likely leaves the allowlist; the native workflow inspector covers the need.
- `list_local_models` is a filesystem scan that needs `COMFYUI_PATH` and does not contact ComfyUI, so it does not work against a remote ComfyUI.
- The server includes tools that start, stop and restart ComfyUI and install or remove nodes and models. The per-role allowlists are necessary, not optional.

## Question 3: graph-shape check against real ComfyUI behavior

Each case was run through `validate_workflow` and submitted directly to ComfyUI's submission endpoint, which validates before queueing.

| Case | `validate_workflow` | ComfyUI submission |
| --- | --- | --- |
| Valid SDXL text-to-image graph | valid | accepted and ran |
| Missing checkpoint file | valid with one warning | rejected (value not in list) |
| Dangling link | error | rejected |
| Unknown node type | error | rejected |
| Output index out of range | error | rejected |
| `steps` below minimum | valid, no issues | rejected (smaller than min) |
| `cfg` above maximum | valid, no issues | rejected (bigger than max) |
| Wrong value type (`steps="abc"`) | valid, no issues | rejected (invalid input type) |
| Enum value not allowed (`sampler_name`) | valid, no issues | rejected (not in list) |

The check is structural: it catches unknown node types, dangling links and bad output indices, and reports a missing model only as a warning. It does not check value ranges, value types or enum membership. ComfyUI's own submission validation catches all of them, returns HTTP 400 with per-node structured errors (an error type such as value-not-in-list, smaller-than-min, bigger-than-max, invalid-input-type, or missing-node-type, plus the offending input and received value), and does so before anything is queued or executed.

Consequences: the check cannot be the sole legality probe for the proposer critic. The submit-phase failure signal is rich and cheap, so value-level illegality can be left to submission and the failure path. Alternatively a deterministic precheck can use the node catalog's declared ranges and enums to catch it earlier; that is a decision for the proposer-check feature.

## Question 4: run artifacts and status path

- **Seed randomization.** `enqueue_workflow` rewrote a submitted seed of 1234 to 2272855760 by default and preserved it only with `disable_random_seed` set. Every submission through the facade must set it, or seed control is lost.
- **Completion.** A finished job's history entry carries a status (`status_str`, `completed`, an ordered message list ending in an execution success or error message), the submitted prompt, and per-output-node results. Image outputs are listed by filename, subfolder and type (`output`) with image metadata.
- **Output files.** Files land in ComfyUI's own output directory with an auto-incrementing name from the requested prefix (`spike_00001_.png`); the runner must fetch or copy them and use a unique prefix per replica.
- **Status tools.** `get_job_status` reports running, pending, done, status string and execution timing; `get_history` returns the history entry; `get_queue` reports running and pending counts.
- **Timing.** The first run took about 12 seconds including model load; later runs of the same graph took about 2 seconds.
- **Attach-mode logs.** `get_logs` returned the recent runtime log lines of the engineer-launched ComfyUI, with timestamps. The attach-mode log-capture open item is answerable through it, within its 2000-line limit, by filtering to the iteration's time window.
- **Side effects.** The MCP server hashed the checkpoint (6.6 GB) on first use and keeps a generation-tracking database inside the ComfyUI directory (`comfyui-mcp/generations.db`). Spike runs left three small images in ComfyUI's output directory (`spike_*.png`).

## Question 5: vision analyst fitness

Ten images (four on-prompt apple renders from Illustrious-XL, three off-prompt subjects, three degraded copies of one good render) were scored for prompt adherence and image quality with structured output, one image per call.

| Endpoint | Valid outputs | Median latency | Good adherence | Off-prompt adherence | Degraded quality |
| --- | --- | --- | --- | --- | --- |
| LM Studio `qwen3.8-27b-uncensored` | 10/10 | 15 s | 0.74 | 0.10 | 0.32 (good: 0.82) |
| Ollama `llama3.2-vision` | 10/10 | 7.8 s | 0.55 | 0.37 | 0.53 (good: 0.73) |

The LM Studio model separates the groups cleanly: off-prompt images score far below on-prompt ones, blur and noise lower the quality axis, and its issue lists describe what is visible. `llama3.2-vision` separates them poorly (off-prompt adherence 0.37 against 0.55 for good images), and one response degenerated into repeated characters. Quality scores alone do not catch off-prompt subjects, so adherence needs a goal-aware axis. The default analyst endpoint is the LM Studio model; `llama3.2-vision` is not fit for the role.

## Question 6: local models filling the role schemas

Each of the four optimus role schemas (ExperimentPlan, ProposerResult, SuccessAnalysis, FailureAnalysis) was requested three times with strict JSON-schema structured output, using the optimus models verbatim.

| Endpoint | Valid / trials | Median latency per role |
| --- | --- | --- |
| LM Studio `qwen3.8-27b-uncensored` | 12/12 | 7.5 to 13 s |
| Gateway `sonnet` | 12/12 | 6 to 9 s |

Both tiers fill all four schemas reliably on this small sample; the sample says nothing about content quality. The gateway's `local-coder`, `gemma` and `nemotron` aliases were not retested and stay unusable. Optimus's own client path (the per-call `Endpoint`) was not exercised here; the probe used the OpenAI client directly.

## Question 7: UI-to-API conversion

Added 2026-12-14. A 13-node UI workflow was made from the real ComfyUI frontend (1.61.13) and exported to API format by the frontend's own `graphToPrompt`, which is the ground truth. It includes a Reroute (3), a PrimitiveNode driving the KSampler seed (13), a muted node (6, mode 2), a bypassed LoraLoader in the live path (2, mode 4), and a custom-node `INTConstant` linked into a latent width (8). The same UI JSON went through the MCP server's `save_workflow`, then `get_workflow` with `format=api`; the throwaway library file was deleted afterwards.

Run on the 0.8.0 release. The same fixture later went through the current release's `get_workflow` `action:"strip"` (path input, no library write) and matched the frontend's export exactly, including bypass rewiring, Reroute removal and the Primitive's literal value; that supersedes the resolution gaps below. Results on 0.8.0: the server converts. Widget names, order and values match the frontend's export exactly for every node, including the custom node, and titles carry through. It differs from the frontend on graph resolution:

| Construct | Frontend export | MCP `get_workflow` (api) |
| --- | --- | --- |
| Muted node (6) | dropped | kept, marked `_meta.mode: "muted"` |
| Bypassed node (2) | dropped, consumers rewired to its source | kept and marked `"muted"` (bypass is indistinguishable from mute); consumers still point at it |
| Reroute (3) | dropped, consumer wired to the source | consumer points at node 3, which is absent from the output (dangling) |
| PrimitiveNode (13) | dropped, literal value substituted | consumer points at node 13, absent from the output (dangling) |
| Groups, colours | dropped | dropped |

Consequences: the node catalog and widget mapping need not be written; a post-pass over the server's output must drop muted nodes, rewire through bypassed ones, and resolve Reroute and Primitive nodes. The Primitive's value and the original bypass distinction must come from the UI source, because the converted output loses both. The conversion needs the workflow saved into the connected ComfyUI's user library, so import has a small write side effect there. Not tested: subgraphs, group nodes, missing node types, and the failure shape when ComfyUI is unreachable.
