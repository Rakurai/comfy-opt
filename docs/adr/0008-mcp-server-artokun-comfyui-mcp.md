# MCP server: artokun `comfyui-mcp`, with skills vendored

comfy-opt's adapter and LLM agent roles reach **Live ComfyUI** through artokun's `comfyui-mcp@0.8.0` (npm, MIT). The npm package is launched on demand by the MCP client (`npx comfyui-mcp`); we do not fork it and do not bundle it. The user's install story stays single-source on the Python side.

Domain knowledge that artokun also distributes via its GitHub repo (`comfyui-core`, `troubleshooting`, `model-compatibility`, model-family skills like `wan-t2v-video`, `flux-txt2img`, etc.) is **vendored** into `comfy_opt/skills/domain/` with attribution under the upstream license, and re-curated against comfy-opt's six agent roles. We do not depend on the GitHub repo at runtime. The two pieces — server vs. skills — are decoupled by design.

LLM agents only see a **read-only allowlisted subset** of the MCP server's tools, configured per role on the MCP client:

| Role | MCP tools |
|---|---|
| `patch_proposer` | `list_nodes`, `get_node_info`, `list_local_models`, `analyze_workflow` |
| `validator` | proposer's set + `validate_workflow` |
| `experiment_planner` | proposer's set |
| `success_evaluator` / `failure_evaluator` / `memory_summarizer` | none |

The adapter itself (runner code, not an LLM agent) connects as a regular MCP client and calls execution tools — `enqueue_workflow`, queue/job status, `validate_workflow` — directly. Workflow-mutation tools artokun ships (e.g. `run_workflow` from saved workflows, asset publishing, `set_defaults` persistence) are **not** exposed to agents and **not** used by the adapter; the proposer edits files in the worktree under the no-patch model and the runner submits assembled API dicts via `enqueue_workflow`.

Two known gaps we own outside the MCP server:

1. **Stdout/stderr capture.** Artokun's MCP exposes no `get_logs` tool. Capture is a runner-side responsibility (also flagged upstream in `optimus/docs/TODO.md`): when comfy-opt launches its own ComfyUI subprocess we capture directly; when attaching to a user-launched instance we use a thin HTTP shim or process-attach.
2. **`validate_workflow` schema target.** Artokun's validator targets a particular ComfyUI version range. If the user's ComfyUI drifts past it, we fall back to letting submission validate.

## Why

- **Activity matters under churn.** MCP spec and ComfyUI's HTTP surface both move; a server with a recent commit and a maintainer is materially less risky than one frozen for months. Artokun is actively developed; the alternative we audited (`IO-AtelierTech/comfyui-mcp`) had its last commit ~5 months out and 11 stars. We weighed exact-shape fit highly until we realized that breadth we don't expose to agents costs us nothing — per-role allowlists make excess tools invisible.
- **We don't want to own a server.** Forking either candidate, or writing our own, makes us the maintainer. Artokun's tool surface (verified in the install at `ComfyUI/.github/`) covers every adapter-side need we have. There's no exact-shape gain worth the maintenance burden of a fork.
- **Per-role MCP-client allowlists give us tool-isolation that an HTTP API can't.** With raw HTTP the discipline is "the agent's prompt politely declines to call certain endpoints," which is no discipline at all. With MCP the client never advertises those tools to the model. This was the deciding consideration after we committed to using LLM agents heavily in the optimizer loop.
- **Vendoring skills decouples domain knowledge from server lifecycle.** Artokun's skills are written for a Claude-Code-driving-ComfyUI user; comfy-opt's roles are six different agents in a closed-loop optimizer. We need to re-curate the markdown per role anyway. Vendoring + attribution beats two-source installs and beats getting whipsawed by upstream cadence.
- **Workflow-mutation tools artokun ships (`run_workflow` over saved-workflow + parameter-overrides, asset publishing, etc.) don't fit our model.** Our model is "files in the worktree are the truth; runner assembles + submits." Saved-workflow + parameter-overrides bypasses the worktree-as-truth invariant and the no-patch validator-reads-`git diff` design. Allowlisting these out is the right call regardless of which server we use.

## Consequences

- The user's install story is `pip install comfy-opt` plus configuring an MCP client to launch `npx comfyui-mcp`. No GitHub clone, no submodule.
- Per-role allowlists are part of comfy-opt's MCP client configuration. The list above is the contract; expanding any role's allowlist requires re-evaluating the no-patch / files-as-truth invariants.
- We track artokun upstream loosely. We pin to `comfyui-mcp@0.8.x` initially; bumps require sanity-checking that the tools we depend on still exist and have stable signatures.
- We track artokun's skills tree manually for re-curation cycles — there's no automatic sync. License compliance (verified at vendor time) governs each lift.
- The two known gaps — stdout/stderr capture, validator-schema drift — are tracked as PRD open items and have non-MCP fallbacks. Neither blocks adoption.
- If artokun goes dormant or breaks compat in a way we can't pin around, the migration path is either fork-then-pin or write a minimal in-house server (~half day for the tools we use). Per-role allowlist config and our adapter's `comfy_client` wrapper are the only points that touch the server's tool names; the cost of switching is bounded.
