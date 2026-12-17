# MCP server: the `comfyui-mcp` server, with skills vendored

comfy-opt's adapter and LLM agent roles reach **Live ComfyUI** through artokun's `comfyui-mcp` server (npm, MIT), launched on demand by the MCP client with `npx`. We do not fork it and do not bundle it. The user's install story stays single-source on the Python side.

**Pin.** The server is pinned to an exact version, `comfyui-mcp@0.52.208`, in one constant owned by the facade. Upstream's tool surface has changed incompatibly between releases (tools were folded into action-parameterized ones, and retired names return an error naming their replacement), so an unpinned or loosely pinned server is a hidden dependency. A bump is a facade change: re-verify each tool and action the facade names against `docs/primer-comfyui-mcp.md`, update the primer, then move the constant. The `comfy` Claude Code plugin ignores any pin and runs the latest server, so what a plugin session shows is not evidence of what the pin does.

Domain knowledge that upstream also distributes in its repository (core ComfyUI, troubleshooting, model compatibility, model-family skills such as the WAN, Flux and Qwen families) is to be **vendored** (not yet done; only the analyst's system prompt ships under `comfy_opt/skills/`) into `comfy_opt/skills/domain/` with attribution under the upstream license, and re-curated against comfy-opt's agent roles. We do not depend on the upstream repository at runtime. The server and the skills are decoupled by design.

## Role access

*Delivery status.* No agent receives any capability yet: the registry of agent skills is empty, and the table below is the contract for when read skills are added.

LLM agents see only **read capabilities** of the server, never anything that queues, writes, installs or deletes. By capability:

| Role | Capabilities |
|---|---|
| `patch_proposer` | node catalog lookup, installed-model listing, graph inspection |
| `proposer_critic` | proposer's set plus the server's graph-shape check |
| `experiment_planner` | proposer's set |
| `success_evaluator` / `failure_evaluator` | none |

The adapter itself (runner code, not an LLM agent) connects as an MCP client and calls execution capabilities directly: submit, job state, history, output retrieval, logs, the graph-shape check. Workflow-mutating capabilities that upstream ships (running a saved workflow with parameter overrides, saving or locking workflows, asset publishing) are **not** exposed to agents and **not** used by the adapter. The proposer edits files in the worktree and the runner submits the assembled API-format graph.

**Restriction by tool and action.** Upstream's consolidated tools mix read and write actions under one name: the queue tool both lists and clears, and the model-listing tool can delete model files. A name-level allowlist therefore cannot isolate writes. Isolation has two layers. The server applies a process-wide tool allowlist covering even action-free tools and an exact `tool:action` allowlist for action-bearing tools, so comfy-opt runs one server process with the allowlist set to the union of what the adapter itself uses. That makes an accidental install, restart or model deletion from a defect in comfy-opt's own code unreachable. Per-role sets are structural: optimus has no tool hook, so agents never speak to the MCP server, and read capabilities reach them only as comfy-opt-defined skills that call the facade. An action no skill wraps cannot be reached by an agent. The test enumerates the skills against the facade's operations. Decided 2026-12-14. Upstream's compact mode and its generic `call_tool` second path to every tool are never given to an agent, and tools that change the machine or leave it (installs, restarts, downloads, workspace changes, training, remote GPU, uploads that send bytes off the machine) are never reachable.

## Known gaps we own

1. **Attach-mode log window.** Upstream returns the trailing lines of an engineer-launched ComfyUI's log with timestamps, up to a cap. The runner bounds them to an iteration's window and decides what absence means when the capability is unavailable. When comfy-opt launches ComfyUI itself, capture is direct.
2. **The graph-shape check is a prose report with limited reach.** It is markdown, not structured data, so the facade treats its format as unstable. It catches unknown node types, dangling links, missing output nodes and enum values not in the list; it does not catch numeric ranges or wrong value types. ComfyUI's own submission validation catches those cheaply before queueing and is the backstop.

## Why

- **Activity matters under churn.** The MCP spec and ComfyUI's HTTP surface both move; a server with recent releases and a maintainer is materially less risky than a frozen one. The alternative we audited (`IO-AtelierTech/comfyui-mcp`) had its last commit about five months out and 11 stars.
- **We don't want to own a server.** Forking either candidate, or writing our own, makes us the maintainer. Upstream's surface covers the adapter-side needs; breadth we don't expose costs nothing once access is restricted.
- **Restriction at the server beats politeness in a prompt.** With raw HTTP the discipline is "the agent's prompt politely declines to call certain endpoints." With MCP plus the server's restriction environment, a withheld action is never reachable by the model.
- **Vendoring skills decouples domain knowledge from server lifecycle.** Upstream's skills are written for a Claude Code session driving ComfyUI interactively; comfy-opt's roles are agents in a closed-loop optimizer, so the markdown is re-curated per role anyway. Vendoring with attribution beats two-source installs and upstream cadence.
- **Workflow-mutating capabilities don't fit our model.** Our model is "files in the worktree are the truth; the runner assembles and submits." Saved-workflow-plus-overrides bypasses the worktree-as-truth invariant and the diff-reading proposer check.

## Consequences

- The install story is a comfy-opt source checkout installed with uv, which resolves optimus from its GitHub pin in `pyproject.toml`, plus Node available to run `npx`. The server needs no clone and no submodule. An earlier version of this record said `pip install comfy-opt`; that does not resolve the optimus dependency.
- Per-role capability sets are part of comfy-opt's MCP configuration. The table above is the contract; expanding a role's set requires re-evaluating the no-patch and files-as-truth invariants.
- The facade is the only code that names tools and actions, so a version bump or a switch of server lands in one module, and a stale facade fails loudly because retired names return an error naming their replacement.
- The skills tree is tracked manually for re-curation. There is no automatic sync, and license compliance, checked per file at vendor time, governs each lift. Some skills carry inline attribution to community forks.
- If upstream goes dormant or breaks compatibility in a way a pin cannot absorb, the migration path is fork-then-pin or a minimal in-house server covering only the capabilities the facade uses.
