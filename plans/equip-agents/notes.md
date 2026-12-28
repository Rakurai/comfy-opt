# Equip-agents notes

## Open

- **`COMFYUI_URL` attribution and default.** Deferred from intake (engineer, 28 December 2026). Affects only slice 2. Settled in the spec for slice 2 ("Slice 2 decisions"). Domain hooks attributed it to `execute`, which agent execution does not use.
- **Optimus agent runtime.** Not on Optimus `main` at `fdd970f`. Blocks slice 3 and the feature PR. Revisit when Optimus's builder, executor and observer milestone lands; a `For the project planner:` comment on the slice 1 issue asks the cross-repository coordinator to file the Optimus issue.

- **Story scope line.** `docs/stories/equip-agents/story.md` still says moving the entry point belongs to the replacement feature; the roadmap gives registration to this feature. Needs the lead's approval to edit the story.

## Porting from `plugin-cutover`

- `plugin/measurements.py` and `plugin/observe.py` on `feature/plugin-cutover/main` are the starting point. Their image measures reused `comfy_opt.core.objective_metrics`, which domain hooks removes; slice 1 reimplements them on Pillow or an existing dependency and justifies it under A2.
- `sample_seed` in the cutover catalog depended on derived seeds and does not survive; the executor reports each sample's settings, and `observe` reads them from the report.

## Carried to slice 3 and completion (from slice 2 review)

- The installed `comfy:comfyui-core` skill (plugin 0.1.0) names tools the pinned `comfyui-mcp@1.3.0` renames or withholds (`get_node_info`, `cancel_job`, `clear_queue`, `restart_comfyui`, `get_job_status`) and says `enqueue_workflow` randomizes seeds by default. Reconcile with the executor's `vary-randomness` and `stop-a-job` guidance in the live proof.
- Optimus's pinned loader (`clo.adapters.registry.load_adapter`) reads `platform_config_schema` and `platform_policy_schema`, which a `DomainPlugin` lacks. Optimus must load a `DomainPlugin` before slice 3 can run.
- No test asserts which capability each responsibility record names (`provider`); adding one needs a designer.
- Stale lines for feature completion: `docs/roadmap.md` lines 35 and 41, `docs/stories/domain-hooks/plan.md` line 10, and the story scope line about the entry point (needs the lead's approval).
