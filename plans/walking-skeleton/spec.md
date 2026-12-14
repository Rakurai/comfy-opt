# Walking skeleton: specification

Source story: `docs/stories/walking-skeleton/story.md`, approved by the lead on 2026-12-14 (outcome, behavior, acceptance criteria and scope boundaries). This specification distills the implementation agreement from it. The story's archive destination is `docs/stories/walking-skeleton/`, which stays after the feature completes.

Feature branch: `feature/walking-skeleton/main`, created from `main` at `cc7fca3`. Slice branches follow `feature/walking-skeleton/slice-<issue-number>`. The slice plan is `plans/walking-skeleton/plan.md`.

## Decisions settled at intake

- **Slice order.** Three slices, the first a small facade rebase, then registration with standalone evaluation, then the optimization iteration. See the plan.
- **UI-to-API conversion.** Import keeps its own conversion. The rebase slice's live smoke test also runs the conversion fixture through the server's `strip` action and diffs the two as a cross-check. This is a test only, not a runtime dependency.
- **Role restriction is structural.** Optimus has no tool hook, so agents never speak to the MCP server. Read capabilities reach them only as comfy-opt-defined skills that call the facade; an action no skill wraps is unreachable. The test enumerates the skills against the facade's operations.
- **Union allowlist.** The one server process runs with the server's action allowlist set to the union of what the adapter itself uses, so an accidental install, restart or model deletion from a defect in comfy-opt's own code is unreachable.
- **Dependency resolution.** `clo` resolves beside `mcp` (verified 2026-12-14 with `uv lock --dry-run`, which selected `mcp` 1.30.0). The registration slice confirms a real optimus install loads the generated manifest and policy.

## Requirements

Requirement identifiers are assigned by each slice issue against the story's behavior and acceptance criteria. The story's acceptance criteria are the feature's acceptance.

## Constraints

- The facade is the only code that names MCP tools, actions, the pinned version or output shapes (ADR-0008, ADR-0015). Its public interface stays synchronous.
- The facade names only tools and actions on the surface the primer records for the pinned release. A bump is a facade change.
- Routine tests run offline against fakes. Live runs are the engineer's, on a local ComfyUI with a small image workflow and a capped iteration count; agents run only the offline suite and never start ComfyUI.
- Role schemas are optimus's frozen wire contracts; richer structure travels off-wire.
- The output directory layout and the manifest and status file carry a version marker and are additive-only after first release.

## Out of scope

As in the story's scope boundaries: seed replicas and aggregation, the vision analyst, the proposer check, the output transform and audit log, role prompts beyond stubs, export, video.
