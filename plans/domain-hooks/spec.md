# Domain hooks specification

## Source

- Story: [`docs/stories/domain-hooks/story.md`](../../docs/stories/domain-hooks/story.md). The first slice completes the feature. Observation, agent equipment and rendering belong to the equip-agents feature ([story](../../docs/stories/equip-agents/story.md)).
- Requirements: [`docs/PRD.md`](../../docs/PRD.md). The IDs the story cites (H1, W3, K1, V1, W2) are the acceptance reference. Optimus's plugin contract outranks the PRD.
- Optimus contract: `docs/plugin-contract.md` at Optimus `e21d2a2`, "Description and equipment" and "Assignment and report".

## Context

- Feature branch: `feature/domain-hooks/main`. Worktree: `.claude/worktrees/feature-domain-hooks`.
- Slice plan: [`plan.md`](plan.md). At completion it is retained at `docs/stories/domain-hooks/plan.md`.
- Optimus pin: `e21d2a2`, Optimus's merged project-storage contract. `main` pins an earlier commit that predates Optimus's plugin interface types.
- This feature edits neither `docs/PRD.md` nor the primer. A needed change goes to the project planner in a `For the project planner:` comment.

## Scope

Everything in the story: `describe` and `check`, and the retirement of the baseline adapter. The retired `plugin-cutover` branch (`feature/plugin-cutover/main`) is a source to port from, never a base.

- **Hooks.** `describe` and `check`. No `execute`, `guidance`, `observe`, `discover`, `analyze` or `cancel`, and no placeholder for any of them.
- **Shape.** One class, `comfy_opt.plugin.ComfyOptPlugin`, in a new `src/comfy_opt/plugin/` package where the baseline adapter used to be. The plugin deliberately lacks `guidance` and `observe`, so it does not yet satisfy Optimus's `DomainPlugin` Protocol, and it is not registered on the `clo.platforms` entry point, so `clo` cannot load it. Tests call the hooks directly. Feature equip-agents adds the missing hooks and the registration decision.
- **Retirement.** The new pin breaks the baseline adapter, so the adapter, its dedicated import CLI, Python conversion code, scaffold probe and their tests are removed with the `clo.platforms` entry point that loaded it (story criterion 6). What the plugin and its tests need stays: `core/errors`, `core/policy` (`FreezeEntry`), `core/workflow_file` and `core/workflow_format` (`ApiWorkflow`). `architecture.md`, `model.md`, `operator-proof.md` and the README carry a note that they describe retired code until a later documents feature rewrites them.
- **Port, don't carry.** From the cutover branch's `plugin/` package: Check (minus its catalog queries and image check) and `settings`. Nothing that drives ComfyUI.

## Settled decisions

### Description

- **Surface:** `workflow.json`, which is also the artifact.
- **Inputs:** two, both optional, declared with Optimus's current `InputDeclaration`.
  - `images`: kind `file`, `multiple: true`, image media types, no destination. The value is an ordered list of paths, kept intact even for one image (W2, W3).
  - `ui_export`: kind `file`, one JSON file, destination `ui-export/workflow.json`, the path of the working copy itself. The builder converts it inline through MCP (V1), so the file only has to be supplied and recorded.
- **Environment:** `COMFYUI_URL`, declared by name. Optimus's `environment` is a list of names, so the default `http://localhost:8188` and the variable's non-secret status belong to the code that reads it (equip-agents).
- **Sampling:** `single_realization`. The executor agent chooses what varies, so a seed schedule cannot be promised.
- **Execution controls:** none.
- **Settings schema:** one Pydantic model published as JSON Schema in `configuration`: frozen workflow inputs as `{node_id, key}` pairs and an upper bound on sample count with a default. Unknown keys are refused by name. No model endpoint, key or credential appears in settings (F4).
- **Execution mode and equipment:** the description declares agent execution with no equipment. Equipment arrives with equip-agents.
- **Measurements:** none declared. `run` measurements, `observe` and the reading of the executor's report and output files belong to equip-agents.

### Check

- Reports every local objection in one round, naming file, node, input and correction (K1).
- Frozen inputs compare by value between the candidate and `parent_dir`, the workflow the change builds on, including a starting workflow when present. An empty or unreadable basis means nothing to compare.
- An unreadable workflow and a UI export at `workflow.json` are objections. The UI-export objection tells the operator to supply the export to the first change (V1). It does not mention an import command.
- No check on referenced images. A loader can name an image already in ComfyUI, and ComfyUI reports a missing image at submission (W2).
- No live query. A missing model or an uninstalled class is an `invalid_candidate` at submission (K1).
- Settings errors are objections naming the key.

## Constraints

- Validation follows the primer: `make check-fast` and only the tests an assignment names. Tests run offline, with no network and no ComfyUI or MCP.
- Optimus's published plugin fixtures (`docs/fixtures/plugin/*.json` at `e21d2a2`) are vendored under `tests/fixtures/optimus/` with their source commit recorded. Sibling checkouts are not read from tests and not edited.
- Reuse what Optimus supplies: its interface types and fixtures. Declare nothing in a shape of our own.
- Documents that describe the retired adapter keep their text and gain one note line. This feature rewrites no prose in them.
- Credentials never enter a record the plugin writes (F4). This feature writes no record outside tests.

## Acceptance criteria

The story's five criteria, plus:

6. The Optimus pin is `e21d2a2` and the vendored fixtures name that commit. The pin move and the dependencies the retirement frees (`typer`, `mcp`, `pyyaml`, `pillow`, `httpx`) are the only dependency changes from `main`.
7. Each hook is exercised with no `execute`, `guidance` or `observe` method present on the class, and the class is not importable through the `clo.platforms` entry point.
8. The baseline adapter, import CLI, conversion code, scaffold probe, their tests and the adapter entry point are removed. The package type-checks and the named tests run at the pin.
9. Code, tests and documents this feature touches say "supplied image", not "project image".
