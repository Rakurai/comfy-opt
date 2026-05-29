# PlatformAdapter and skill composition

Optimus's `RuntimeAdapter` (validate + run_and_evaluate) is replaced by a `PlatformAdapter` that contributes per-role prompt **addenda** (appended to optimus-owned base prompts) and per-iteration `ContextProvider`s for **six** LLM-driven roles:

- `patch_proposer`
- `validator` (the adversarial layer; the mechanical pre-check has no prompt)
- `success_evaluator`
- `failure_evaluator`
- `experiment_planner`
- `memory_summarizer`

Plus runtime methods: `validate(plugin_dir, manifest)`, `run(...) -> RunnerOutput`, `has_comparable_output(RunnerOutput) -> bool`, `evaluate(RunnerOutput, ...) -> EvaluationResult`. The single `run_and_evaluate` is gone; running and extracting insight are different responsibilities.

The adapter declares two Pydantic schemas as class attributes — `platform_config_schema` (validates `manifest.platform_config`) and `platform_policy_schema` (validates `policy.platform_policy`) — which the optimus registry checks at load time.

Adapters do **not** construct `Agent` instances directly. Optimus owns agent construction; the adapter contributes prompt fragments and context providers. A `GenericPlatformAdapter` preserves current optimus behavior.

For skills, comfy-opt reuses optimus's existing skills (`history_explorer`, `memory_reader`, `surface_reader`, `patch_writer`, `patch_validator`) unchanged and **adds ComfyUI-grounded read skills**: `comfy_node_catalog`, `comfy_workflow_inspector`, `comfy_goal_reader`, `comfy_eval_artifacts`.

A live ComfyUI instance is assumed available to the entire comfy-opt system. comfy-opt does not duplicate any capability ComfyUI already exposes (node catalog, graph validation, model listing). Catalog queries hit ComfyUI directly; no offline cache is maintained.

## Why

- Pure prompt customization (no extra skills) leaves the proposer ungrounded — it hallucinates node IDs and parameter names.
- Replacing optimus's skills wholesale is more invasion than necessary; the file-shaped operations (`read_file`, `write_file`, surface compliance) generalize cleanly to surface yaml.
- Adapter-as-prompt-contributor (rather than adapter-as-agent-factory) keeps optimus in control of LLM instantiation, cost tracking, and the `ContextProvider` lifecycle.
- Per-role declared schemas for `platform_config` / `platform_policy` give early, typed validation rather than fail-late KeyErrors at iteration time.

## Consequences

- comfy-opt depends on a reachable ComfyUI for the full lifecycle, including `clo validate` (small departure from optimus's current offline `CLIProcessAdapter`).
- The validator's prompt addendum, the proposer's RepairContextProvider extension, the memory summarizer's outcome-specific prompt, etc., all flow through the same adapter contract.
- comfy-opt contributes a memory summarizer prompt addendum even though our earlier grilling assumed memory_summarizer was deterministic — the revised optimus made it LLM-driven, and we get value from a ComfyUI-aware extraction prompt (axis-level evidence, ComfyUI failure patterns).
