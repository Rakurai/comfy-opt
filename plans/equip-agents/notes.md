# Equip-agents notes

## Open

- **`COMFYUI_URL` attribution and default.** Deferred from intake (engineer, 28 December 2026). Affects only slice 2. Revisit when slice 2 is designed. Domain hooks attributed it to `execute`, which agent execution does not use.
- **Optimus agent runtime.** Not on Optimus `main` at `fdd970f`. Blocks slice 3 and the feature PR. Revisit when Optimus's builder, executor and observer milestone lands; a `For the project planner:` comment on the slice 1 issue asks the cross-repository coordinator to file the Optimus issue.

## Porting from `plugin-cutover`

- `plugin/measurements.py` and `plugin/observe.py` on `feature/plugin-cutover/main` are the starting point. The image measures reuse `comfy_opt.core.objective_metrics`, which the replacement feature may remove; slice 1 should leave that dependency visible rather than hide it.
- `sample_seed` in the cutover catalog depended on derived seeds and does not survive; the executor reports each sample's settings, and `observe` reads them from the report.
