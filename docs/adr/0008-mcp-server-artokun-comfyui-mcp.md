# MCP server: the `comfyui-mcp` server, pinned and reached through one facade

Status: superseded for the target design by ADR 0019. The adapter still uses the restricted facade.

comfy-opt's adapter reaches **Live ComfyUI** through artokun's `comfyui-mcp` server (npm, MIT), launched on demand by the MCP client with `npx`. We do not fork it and do not bundle it. The user's install story stays single-source on the Python side.

**Pin.** The server is pinned to an exact version, `comfyui-mcp@0.52.208`, in one constant owned by the facade. Upstream's tool surface has changed incompatibly between releases (tools were folded into action-parameterized ones, and retired names return an error naming their replacement), so an unpinned or loosely pinned server is a hidden dependency. A bump is a facade change: re-verify each tool and action the facade names against `docs/primer-comfyui-mcp.md`, update the primer, then move the constant. The `comfy` Claude Code plugin ignores any pin and runs the latest server, so what a plugin session shows is not evidence of what the pin does.

comfy-opt does not depend on the upstream repository at runtime. Domain skills that upstream distributes would be vendored with attribution under the upstream license rather than referenced; none are vendored yet.

## Access

The adapter, not an LLM agent, connects as an MCP client and calls execution capabilities directly: submit, job state, history, output retrieval, logs, the graph-shape check, the node catalog and model listing. Workflow-mutating capabilities that upstream ships (running a saved workflow with parameter overrides, saving or locking workflows, asset publishing) are **not** used. The proposer edits files in the worktree and the runner submits the assembled API-format graph. Agents never speak to the MCP server.

**Enforcement is by action, not by tool name.** Upstream's consolidated tools mix read and write actions under one name: the queue tool both lists and clears, and the model-listing tool can delete model files. A name-level allowlist therefore cannot isolate writes. comfy-opt runs one server process with two restrictions derived from the facade's operation table: the exact `tool:action` pairs the facade calls, and the tool names it uses, because the action list governs only calls that carry an action. That makes an accidental install, restart or model deletion from a defect in comfy-opt's own code unreachable. Upstream's compact mode and its generic `call_tool` second path to every tool are never used, and tools that change the machine or leave it (installs, restarts, downloads, workspace changes, training, remote GPU, uploads that send bytes off the machine) are never reachable. Decided 2026-12-14.

## Known gaps we own

1. **Attach-mode log window.** Upstream returns the trailing lines of an engineer-launched ComfyUI's log with timestamps, up to a cap. The runner bounds them to an iteration's window and decides what absence means when the capability is unavailable. When comfy-opt launches ComfyUI itself, capture is direct.
2. **The graph-shape check is a prose report with limited reach.** It is markdown, not structured data, so the facade treats its format as unstable. It catches unknown node types, dangling links, missing output nodes and enum values not in the list; it does not catch numeric ranges or wrong value types. ComfyUI's own submission validation catches those cheaply before queueing and is the backstop.

## Why

- **Activity matters under churn.** The MCP spec and ComfyUI's HTTP surface both move; a server with recent releases and a maintainer is materially less risky than a frozen one. The alternative we audited (`IO-AtelierTech/comfyui-mcp`) had its last commit about five months out and 11 stars.
- **We don't want to own a server.** Forking either candidate, or writing our own, makes us the maintainer. Upstream's surface covers the adapter-side needs; breadth we don't expose costs nothing once access is restricted.
- **Restriction at the server beats politeness in code.** With raw HTTP the discipline is "the code declines to call certain endpoints." With MCP plus the server's restriction environment, a withheld action is never reachable.
- **Workflow-mutating capabilities don't fit our model.** Our model is "files in the worktree are the truth; the runner assembles and submits." Saved-workflow-plus-overrides bypasses the worktree-as-truth invariant.

## Consequences

- The user's install story is `pip install comfy-opt` plus Node available to run `npx`. No GitHub clone, no submodule.
- The facade is the only code that names tools and actions, so a version bump or a switch of server lands in one module, and a stale facade fails loudly because retired names return an error naming their replacement.
- If upstream goes dormant or breaks compatibility in a way a pin cannot absorb, the migration path is fork-then-pin or a minimal in-house server covering only the capabilities the facade uses.
