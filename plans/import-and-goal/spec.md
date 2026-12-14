# Specification: import-and-goal

Roadmap feature 2. Source: `docs/stories/import-and-goal/story.md` (approved by the lead, 2026-12-14). Feature branch `feature/import-and-goal/main`, created from `main` at `78bf617`. Slice plan: `plans/import-and-goal/plan.md`. The story is archived at `docs/stories/import-and-goal/` when the feature completes.

## Requirements

Behavior and acceptance criteria are those of the story. Implementation requirements and decisions follow.

- **I1. Package.** This feature creates the Python package: `pyproject.toml` with ruff, mypy and pytest configured, the optimus dependency pinned to a commit SHA of optimus's main branch, a `smoke` pytest marker, and the `comfy-opt` console script. The primer's validation row is updated to name the commands.
- **I2. Core independence.** Workflow primitives (conversion, decomposition, goal loading, tuning policy, bindings, checks) live in a core layer that imports neither optimus nor the ComfyUI transport.
- **I3. Facade.** One module owns all contact with the artokun MCP server. This feature adds its node-catalog read (`get_node_info`) behind a synchronous interface. Conversion consumes a catalog value, not the facade, so tests supply a recorded or fake catalog.
- **I4. Conversion.** `ui_to_api` names and orders widget values from the catalog, including widgets that exist only in the UI (such as the control-after-generate widget on seed inputs). Muted nodes drop, bypassed nodes rewire through, reroute and primitive nodes resolve. Subgraphs, group nodes and node types absent from the catalog fail with a structured error naming the node. Import writes nothing when conversion fails.
- **I5. CLI contract.** `comfy-opt` commands print a bare typed result as JSON on stdout. Failures print a structured error with a machine-readable code, a message and optional details as JSON on stderr and exit non-zero. `--version` is offered. `import` never prompts.
- **I6. Target layout.** The target holds `source.json` (byte-identical to the input), `template.json`, `surfaces/*.yaml`, `goal.yaml`, `input/`, `clo/manifest.json`, `clo/policy.yaml` and the setup brief. The manifest declares `surfaces/` as a directory surface entry and `template.json` as a file entry. The sidecar and output directory are gitignored.
- **I7. Decomposition.** Inputs shaped as a node reference and slot index are connections and are never surfaced; every other input is surfaced. Node IDs are preserved. Initial grouping: text encoders to a prompts file, samplers to a sampler file, loaders to a model file, everything else to a miscellaneous file.
- **I8. Goal.** A discriminated union on task type with only the image type in this feature. Nested objects forbid unknown keys; unknown top-level keys go to non-trusted extra context. Input slots are declared by name, each tied to an image-loading node.
- **I9. Trust partition.** The loader partitions confidential fields (prompts, descriptions, notes, style targets, trusted variables, trusted pinned values) into the trusted half from the sidecar. The trusted half has no code path into the non-trusted half. Sidecar existence is the only trust input.
- **I10. Tunability.** A function resolves the frozen key set from goal pins and policy freezes, with pin over freeze over tunable, at node-and-key granularity. Trust does not freeze a field.
- **I11. Bindings.** Loading validates the bindings file against the goal's slots and the files on disk.
- **I12. Checks.** The import-time checks of the story are core functions returning findings; import reports them and keeps what it wrote.

## Constraints

- Import needs a live ComfyUI; routine tests do not. A live import is a `smoke` test the engineer runs.
- The architecture document describes import as needing a live ComfyUI.
- Tests mock at the facade boundary and never call real models or a real ComfyUI in routine runs.
- Out of scope: runner, evaluator, adapter registration, assembler substitution, export, round-trip check, upload of references, skills composition.

## Decisions settled during planning

- Import accepts UI format only; API-format input is deferred until a consumer reports it needs it (roadmap decision).
- No feasibility spike: the main unknown, whether the live node catalog's widget order matches saved workflows, is answered by slice 1's live smoke import.
- Slice PRs merge into the feature branch automatically once reviewed and green; the lead reviews the single feature PR.
