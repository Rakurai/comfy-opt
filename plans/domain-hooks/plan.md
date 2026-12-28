# Domain hooks slice plan

The feature ends after its first slice and a correction slice that aligns the branch with Optimus's project-storage contract and the story on `main`. Retention destination at completion: `docs/stories/domain-hooks/plan.md`.

| # | Slice | Outcome | Status |
|---|---|---|---|
| 1 | Describe and Check | `ComfyOptPlugin.describe` publishes the inputs, environment, sampling and settings schema. `check` reports every local objection together, with no live query (H1, W3, K1, F4). | Merged (#241, PR #245) |
| 2 | Align with project storage | The pin moves to Optimus `e21d2a2` and its fixtures are refreshed. `images` is an optional multiple file input without a destination. `ui_export` is one optional JSON file at `ui-export/workflow.json`. Check drops the image-existence objection and compares frozen inputs with the basis of the change (H1, W2, W3, K1). The baseline adapter, its import CLI, conversion code, scaffold probe, their tests and its entry point are retired. | See the slice issue |

The plugin deliberately lacks `guidance` and `observe`, so it does not yet satisfy `DomainPlugin` and is not registered. Observation, the executor's report and agent equipment belong to the equip-agents feature.
