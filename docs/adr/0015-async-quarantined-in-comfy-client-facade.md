# Async is quarantined inside the comfy_client facade

## Context

Optimus's `PlatformAdapter.run` and `evaluate` are **synchronous** (`def run(...) -> RunnerOutput`), and optimus calls `adapter.run` directly from inside `runner_executor`, which is an `async` executor running on optimus's single event loop (`optimize()` → `asyncio.run(_optimize_async(...))`). The reference `CLISubprocessAdapter` calls `subprocess.run(...)` at exactly this seam — so optimus **expects the runner to block its loop thread** for the whole plugin execution. The chain is linear; nothing else needs that loop during the runner window.

comfy-opt's I/O, by contrast, is async — but for exactly one reason: the **MCP Python SDK is async-only** (`ClientSession`, `stdio_client` are async context managers; there is no sync API). Per ADR-0008, all MCP contact is confined to the `comfy_client` facade. HTTP submission, completion polling, and media decode are not independently async; they are async only because they sit behind that one MCP-driven facade.

The only thing that actually breaks is calling `asyncio.run()` while a loop is already running — the nested-loop `RuntimeError`. There is no "must be async" pressure from optimus and no "must not block" pressure either.

## Decision

Quarantine all async inside the `comfy_client` facade. The facade owns **one persistent MCP session on a dedicated event-loop thread**, started once for the chain (the `npx comfyui-mcp` server is a persistent process; one session, not one per call). The facade's public methods (submit, graph-shape check, node catalog, poll, …) are **synchronous** — each marshals its coroutine onto the facade thread via `run_coroutine_threadsafe(...).result()` and blocks.

Everything upstream — `runner.py`, `evaluator.py`, the prechecks, `adapter.run`, `adapter.evaluate` — is ordinary synchronous Python. `adapter.run` blocks optimus's executor thread, exactly as optimus expects. No portal, no async/sync straddle anywhere except inside the one genuinely-async seam.

The VisualAnalyst's VLM `typed_call` (optimus's own async primitive, used inside `evaluate`) rides the same facade thread rather than spinning up a second loop. *Superseded by ADR-0018:* the analyst's client is synchronous, owns no event loop and does not use the facade thread.

## Considered alternatives

- **Portal threaded through the adapter** (`anyio.from_thread.start_blocking_portal()` at adapter init, awaited from `run`/`evaluate`): works, but smears the bridge across the runner/evaluator instead of containing it at the MCP seam. Rejected for locating the complexity in the wrong place.
- **Synchronous comfy client** (sync HTTP + sync poll, no MCP async): fights the MCP SDK's async-only nature and loses concurrent replica submission. Rejected.

## Consequences

- The async bridge lives in exactly one file (`comfy_client`), matching ADR-0008's facade discipline. The rest of the codebase has no awareness of event loops.
- `adapter.run` blocking optimus's loop is correct and expected, not a workaround.
- If the MCP SDK ever ships a sync API, the dedicated thread can be removed without touching any caller.
