# Domain hooks

## Outcome

The deterministic part of the comfy-opt plugin works on its own. Given a ComfyUI project and Optimus's plugin interface types, comfy-opt describes its domain and settings, reports every local objection to a candidate in one round, and answers a rubric's `run` questions from the evidence an execution left behind. Nothing in this feature renders, calls ComfyUI or the MCP server, or reads an image with a model. Execution is the executor agent's work and belongs to a later feature.

## Behavior

- The description publishes the artifact, editable surface, supplied inputs, required environment, typed domain settings with bounds and defaults, and the supported `run` measurements (H1, W3, B3). A caller can render a form from it alone. An unknown settings key is refused by name.
- Check compares frozen inputs with the parent tree, requires referenced project images under `input/` to be files and rejects unreadable workflows and UI exports in place of `workflow.json`. It reports all objections together, names the file, node, input and correction, and makes no live query (K1, W1).
- `run` questions are answered once per subject of the question's scope with availability, provenance and zero as a value. An empty rubric yields one record per output with its identity, digest, dimensions and decode status and no computed answer (B1, B2, B3, B6).
- Evidence references resolve against the evidence layout, and a failed reference reports exactly one of missing, unreadable, unsupported or mismatched (X6).
- No credential from a configured model or endpoint appears in any record the plugin writes (F4).

## Acceptance criteria

1. The PRD's acceptance statements for H1, W1, W3, K1, B1 to B3, B6 and F4 hold, tested offline against fixtures with no network.
2. Optimus's published fixtures for these hooks pass against the plugin's responses.
3. Verification is standalone: the hooks are exercised directly against Optimus's interface types and fixtures. Loading into `clo` and integration are not claimed and wait for the agreed agent-execution contract. No placeholder `execute`, compatibility shim or temporary execution mechanism exists to satisfy the interface.
4. Each retained responsibility names the capability of Optimus, the agent runtime or upstream tools that does not already provide it. Anything those supply is not reimplemented.
5. The code from the retired `plugin-cutover` feature that implements these behaviors is ported only where it meets the PRD. Nothing that drives ComfyUI is ported.

## Scope boundaries

- Execution, skills and permission declarations for agents, the verification check and the observer are outside this feature.
- Loading into `clo` waits for Optimus's agent-execution contract.
- Role guidance content waits for Optimus's first comparison (E1).

## Open questions

None that block the first slice. The PRD's agreements with Optimus still needed do not change these behaviors.
