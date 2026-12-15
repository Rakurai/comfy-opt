# The plugin runner and plugin evaluator are adapter modules, not scripts in each target

## Context

Optimus's manifest contract can name a runner entrypoint and an evaluator script, and its built-in `CLISubprocessAdapter` runs them as subprocesses. In the pinned optimus the manifest's `runtime` and `evaluation` blocks are optional, and only that built-in adapter reads them; the registry, the run loop, `clo evaluate` and `clo scaffold-check` never do. comfy-opt's adapter calls ComfyUI in-process through the facade (ADR-0015), which blocks on optimus's executor thread.

## Decision

The **Plugin runner** and **Plugin evaluator** are comfy-opt's own modules, `comfy_opt.runner` and `comfy_opt.evaluator`, invoked by the adapter's `run` and `evaluate`. Import writes no `clo/runner.py` or `clo/evaluator.py` into a target and the manifest carries no `runtime` or `evaluation` block. An experiment target holds data (template, surfaces, goal, bindings, optimus's manifest and policy); behavior ships with the installed adapter.

## Rationale

- Scripts written into a target would have to import comfy-opt to do anything, so each target would pin a copy that drifts from the installed adapter, and a comfy-opt upgrade would leave old targets running old logic.
- A script behind a subprocess boundary would bypass the facade's single event-loop thread and the trust discipline of resolving handles only inside the assembler.
- Proposer surfaces are declared files; extra scripts in `clo/` would either be editable by the proposer or need further surface exclusions.
- Nothing in the pinned optimus requires them for an adapter that is not `CLISubprocessAdapter`.

## Consequences

- The names `runner.py` and `evaluator.py` in other documents denote these two adapter modules, not files in a target.
- A consumer that wants to inspect a target's logic reads the installed comfy-opt, not the target.
- If a future optimus version requires the manifest's script entries for every adapter, this decision is revisited.
