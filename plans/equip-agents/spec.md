# Equip-agents specification

## Source

- Story: [`docs/stories/equip-agents/story.md`](../../docs/stories/equip-agents/story.md), taken from `main` at `9e7996e` (28 December 2026).
- Requirements: [`docs/PRD.md`](../../docs/PRD.md). The IDs the story cites (A1 to A4, B1 to B6, D1 to D6, V1, W2, X1 to X6, H9) are the acceptance reference. Optimus's plugin contract outranks the PRD.
- Optimus contract: `docs/plugin-contract.md` at Optimus `main`.

## Context

- Feature branch: `feature/equip-agents/main`, from `origin/main` at `9e7996e`. Worktree: `.claude/worktrees/feature-equip-agents`.
- Slice plan: [`plan.md`](plan.md). At completion it is retained at `docs/stories/equip-agents/plan.md`.
- Builds on the `plugin/` package and the Optimus pin that [domain hooks](../../docs/stories/domain-hooks/story.md) leaves on `main`. **No slice starts before the domain-hooks PR merges**, because both features would edit the pin in `pyproject.toml` and the package. The first slice branches from `main` after that merge.
- This feature edits neither `docs/PRD.md` nor the primer. A needed change goes to the project planner in a `For the project planner:` comment.

## Optimus runtime status (confirmed at intake)

Optimus `main` (`fdd970f`, 28 December 2026) does **not** run agent execution. `execution` and `equipment` exist only as types in `src/clo/models/plugin.py`, and no runtime code reads either. Optimus's architecture document says role equipment and the common execution report "are defined in the contract types only", and its roadmap schedules the builder, executor and observer in a later milestone.

Consequence for this feature:

- The plugin side (description, equipment, observation) is built and tested offline against Optimus's types and fixtures.
- Acceptance criteria 3 to 7 run against a live ComfyUI and need Optimus's agent runtime. They cannot pass until it lands, so the feature PR waits for that runtime. The dependency is recorded for the project planner on the first slice issue.

## Scope

Everything in the story, split by whether Optimus's runtime is needed:

- **Offline, buildable now:** `observe` and the `run` measurement declarations (criterion 2), the description's agent execution and per-role equipment (criteria 1, 7 and 8), the MCP connection configuration, the role instructions and the `COMFYUI_URL` re-attribution.
- **Live, waits for Optimus's runtime:** criteria 3 to 6, and the live check of criterion 7 against the pinned server.

## Settled decisions

- **Port, don't carry.** From the retired `plugin-cutover` branch (`feature/plugin-cutover/main`, a source to port from, never a base): the `run` measurement declarations and `observe` answers, narrowed to what the executor's report and the output files support. Not carried: the evidence reader, the render loop, derived seeds and sampling, failure classification from the plugin's own runs, plugin-side cancel and serialized submission, and the observer client.
- **`observe` reads Optimus's `ObservationRequest`.** The report comes from the request, the images from the files the report names under the output directory. It answers once per applicable subject, treats zero and false as values, gives a reason for an answer it cannot take, and asks for no measurement when no question is asked (B1 to B3, B6).
- **Stop instructions name the job.** The pinned server's `queue` `cancel` interrupts whatever runs when no job is named, so the executor's instruction to stop a job names the job (primer, from `plugin-cutover` slice 4).
- **Unequipped.** Installation, process management, model downloads, training and destructive queue operations (story).
- **Guidance only where equipment leaves a gap (D1, A2).** Each retained responsibility names the capability of Optimus, the agent runtime or the upstream tools that does not already provide it.

## Deferred

- **`COMFYUI_URL` attribution and default.** Domain hooks attributes it to `execute`. Under agent execution it reaches the MCP server's environment. The re-attribution and the carrying of `http://localhost:8188` to the code that reads it happen in the equipment slice, which is the first to need it. It does not block the observation slice. Recorded in [`notes.md`](notes.md).

## Constraints

- Validation follows the primer: `make check-fast` and only the tests an assignment names. Offline tests use no network, ComfyUI or MCP. Live criteria carry the `smoke` marker and the primer's smoke policy.
- Reuse what Optimus supplies: its interface types and fixtures. Declare nothing in a shape of our own.
- Documents that describe the code as built (`architecture.md`, `model.md`) keep describing the baseline until the replacement feature merges. This feature adds no prose to them.
- The baseline adapter stays in place and the entry point stays unchanged. Moving the entry point belongs to the replacement feature.
- Credentials never enter a record the plugin writes (F4).

## Acceptance criteria

The story's eight criteria, with this ordering note: 1, 2 and 8 and the offline part of 7 are provable without Optimus's runtime. 3 to 6 and the live part of 7 are not.
