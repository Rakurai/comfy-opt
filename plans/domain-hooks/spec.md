# Domain hooks specification

## Source

- Story: [`docs/stories/domain-hooks/story.md`](../../docs/stories/domain-hooks/story.md), copied unchanged from the `planning/agent-driven-roadmap` branch (commit `6057761`, still unmerged) on 2026-12-22. The lead approved the feature agreement the same day.
- Requirements: [`docs/PRD.md`](../../docs/PRD.md). The IDs the story cites (H1, W1, W3, K1, B1 to B3, B6, X6, F4) are the acceptance reference. Optimus's plugin contract outranks the PRD.
- Route: feature 1 of `docs/roadmap.md` on the `planning/agent-driven-roadmap` branch. `main`'s roadmap describes the retired plan until that planning PR merges.

## Context

- Feature branch: `feature/domain-hooks/main`, from `main` at `9943332`. Worktree: `.claude/worktrees/feature-domain-hooks`, created by the workflow.
- Slice plan: [`plan.md`](plan.md). At completion it is retained at `docs/stories/domain-hooks/plan.md`.
- Optimus pin: moves to `073c60e` in slice 1. `main` pins `666e374`, which predates Optimus's plugin interface types.
- This feature edits neither `docs/PRD.md` nor the primer. A needed change goes to the project planner in a `For the project planner:` comment.

## Scope

Everything in the story. The retired `plugin-cutover` branch (`feature/plugin-cutover/main`) is a source to port from, never a base.

- **Hooks.** `describe`, `check` and `observe`. No `execute`, `guidance`, `discover`, `analyze` or `cancel`, and no placeholder for any of them.
- **Shape.** One class, `comfy_opt.plugin.ComfyOptPlugin`, in a new `src/comfy_opt/plugin/` package beside the unchanged baseline adapter. It is not registered on the `clo.platforms` entry point, so `clo` cannot load it. Tests call the hooks directly. Optimus's `DomainPlugin` Protocol is not satisfied until the agent-execution contract lands, which is expected.
- **Port, don't carry.** From the cutover branch's `plugin/` package: port Check (minus its catalog queries), `settings`, the measurement declarations and the evidence reader (narrowed, see slice 2). Do not port `execute`, `sampling`, derived seeds, the facade-based project image upload or the observer client.

## Settled decisions

### Description (slice 1)

- **Surface:** `workflow.json`.
- **Inputs:** two.
  - `images`: a directory input, destination `input`, image media types, optional (as in cutover).
  - `ui_export`: a file input for the V1 first change, optional, JSON media type, destination `ui-export`. The builder converts it inline through MCP (V1), so the file only has to be supplied and recorded.
- **Why `ui-export` and not `inputs`.** `inputs/` sits one letter from `input/`, where the PRD and Check look for image-loader files. The builder and operators would confuse them. Optimus's contract treats `destination` as a free in-tree path and its code does not yet implement destinations, so nothing forces a name. The name `ui-export` carries no such risk. The builder skill (feature 2) states that `ui-export/` holds the supplied export, an unchanged input, and `input/` holds project images referenced by loader nodes.
- **Open question for Optimus, returned in `notes.md`:** the contract does not say whether a `file` input's `destination` is the file's path or the directory it lands in. This feature declares `ui-export` as a directory the file lands in under its base name, as the contract states for `directory` inputs, and revisits when Optimus implements destinations.
- **Environment:** `COMFYUI_URL`, optional, not secret, attributed to `execute`, the only existing hook name that fits. Optimus's `EnvironmentDeclaration` has no default field, so the default `http://localhost:8188` belongs to the code that reads the variable (feature 2). Feature 2 re-attributes it with the agent-execution contract. `check` receives none: it makes no live query.
- **Sampling:** `single_realization`. The executor agent chooses what varies (X2), so a seed schedule cannot be promised.
- **Execution controls:** none. No bounded control exists yet. Feature 2 adds them when the executor's brief shows what it needs.
- **Settings schema:** one Pydantic model published as JSON Schema in `configuration`: frozen workflow inputs as `{node_id, key}` pairs and an upper bound on sample count with a default. Unknown keys are refused by name. No model endpoint, key or credential appears in settings (F4).
- **Measurements:** the `run` measurements declared in slice 2, from the cutover table less seed and the five derived image metrics (`sharpness`, `luminance_mean`, `luminance_spread`, `clipped_dark_fraction`, `clipped_bright_fraction`). B3 defers derived metrics until a concrete rubric needs them. Remaining: `sample_count`, `output_width`, `output_height`, `output_decoded`, `output_sha256`. `sample_seed` waits for a rubric that needs it because the executor's realized settings are free-form.

### Check (slice 1)

- Reports every local objection in one round, naming file, node, input and correction (K1).
- Frozen inputs compare by value between the parent and candidate trees. No readable parent workflow means nothing to compare.
- Each project image a loader references must be a file under `input/`.
- An unreadable workflow, and a UI export at `workflow.json`, are objections. The UI-export objection tells the operator to supply the export to the builder through `clo change` (W1, V1). It does not mention an import command.
- No live query. The cutover Check's installed-class and model-file objections are dropped: a missing model is an `invalid_candidate` at submission (K1).
- Settings errors are objections naming the key.

### Observe (slice 2)

- Answers `run` questions once per subject of the question's scope, with availability, provenance and zero as a value (B1, B6).
- An empty rubric yields one record per output: identity, digest, dimensions and decode status, and no computed value (B2).
- A question that names no declared measurement, the wrong scope or type, or a file that cannot be read or decoded is unavailable with a reason. No default is filled in.
- `vlm` questions never reach `observe` (Optimus routes them to `analyze`). Not this feature's concern.

### Evidence reader (slice 2)

Kept under conditions the lead set (2026-12-22): it must justify itself against what Optimus already provides, and it is dropped if it turns out redundant.

- **What Optimus's types give.** `OutputRecord` and `EvidenceReference` carry identity, path, media type and a digest. `ExecutionResult` carries samples, outputs and failure facts. Optimus's own code offers only a boolean `evidence_available`, and nothing that reads a reference.
- **What they do not give, and the reader supplies.**
  1. The four-way outcome for a reference (missing, unreadable, unsupported, mismatched). The plugin contract assigns this to "a reader" and defines no reader.
  2. Decode status and pixel dimensions of an output file. `OutputRecord` has neither, and B2 and B3 require both.
  3. Rejection of an absolute or escaping path when resolving a reference against the evidence directory.
- **Not read:** the X6 status record (`status.json`), upload list and slot list. `ExecutionResult` already carries samples, outputs and failures, and `observe` needs nothing else. Its writer is the executor (feature 2), and a reader for a file nobody writes yet would be unverified machinery. Feature 2 decides whether the host's records or this layout carry execution state.
- **Removal condition.** Delete the reader and its tests if Optimus's agent-execution contract (or its runtime) supplies the four-way reference outcome, decode status and dimensions. See `notes.md`.

## Constraints

- Validation follows the primer: `make check-fast` and only the tests an assignment names. Tests run offline, with no network and no ComfyUI or MCP.
- Optimus's published fixtures (`docs/fixtures/plugin/*.json` at `073c60e`) are vendored under `tests/fixtures/optimus/` with their source commit recorded. Sibling checkouts are not read from tests and not edited.
- Reuse what Optimus supplies: its interface types, its fixtures. Hand-roll nothing they already provide.
- Documents that describe the code as built (`architecture.md`, `model.md`) keep describing the baseline until the replacement merges (feature 3). This feature adds no prose to them.
- Credentials never enter a record the plugin writes (F4). This feature writes no record outside tests.

## Acceptance criteria

The story's five criteria, plus:

6. `describe` declares the two inputs, the environment, `single_realization`, no execution controls and the settings schema (slice 1), and the measurements above (slice 2). A form can be rendered from the description alone (H1, W3).
7. The Optimus-pin move to `073c60e` in `pyproject.toml` is the only dependency change from `main`. `uv.lock` is untracked in this repository, so it carries no change.
8. Each hook is exercised with no `execute` method present on the class, and the class is not importable through the `clo.platforms` entry point.
