# Plugin cutover specification

## Source

- Story: [`docs/stories/plugin-cutover/story.md`](../../docs/stories/plugin-cutover/story.md), approved by the lead on 2026-12-22.
- Requirements: [`docs/PRD.md`](../../docs/PRD.md). The PRD's IDs (H, W, K, X, B, F, D, V) and scenarios X-A1 to X-A12 are the acceptance reference. Optimus's plugin contract outranks it.
- Route and handoffs: [`docs/roadmap.md`](../../docs/roadmap.md).

## Context

- Feature branch: `feature/plugin-cutover/main`, from `main` at `f20cd28`. Worktree: `.claude/worktrees/feature-plugin-cutover`, created by the workflow.
- Optimus plugin interface types: `src/clo/models/plugin.py` on Optimus `main` at `6c0f883` (PR 274). The pin moves on this branch only, to a commit that carries the interface. `clo run` is not yet available, so work needing it waits.
- Slice plan: [`plan.md`](plan.md). At completion it is retained at `docs/stories/plugin-cutover/plan.md`.

## Scope

Everything in the story. One coordinated cutover with no dual support and no reading of earlier records, layouts or adapter formats.

- The runner, facade, importer, Check logic and objective measures survive and are adapted.
- `evaluator.py`, the goal and output-check modules and `has_comparable_output` retire with the tests that track them.
- Incremental results (H12) and the documentation rewrites are late slices.

## Constraints

- Validation follows the primer: tasks run `make check-fast` and only named tests, and tests run offline against fakes. Live smoke tests follow the primer's limits.
- Do not edit sibling checkouts. An Optimus contract gap goes in a `For the project planner:` comment on the active issue.
- Open PRD questions are tested at the PRD's recommendations.
- Guidance holds only advice (D1) and ships as markdown in the package (D5).

## Plugin shape settled in slice 217

- The plugin is `comfy_opt.plugin.ComfyOptPlugin`, built over a function that opens the ComfyUI facade for a URL. The old adapter, runner, run record and run directory modules stay untouched and keep serving it until the retirement slice. The plugin reuses the facade, workflow reading, project image planning and image probe.
- Hooks read `COMFYUI_URL` from the environment Optimus supplies and fall back to `http://localhost:8188`.
- Domain configuration is the Pydantic model `comfy_opt.plugin.settings.PluginSettings`. The description publishes its JSON Schema as the single entry of `configuration`, because the contract leaves the declaration shape open.
- Sample ids are `sample-<index>` and output ids are `sample-<index>/<node id>-<output index>`, which is also the output's directory under `outputs/` in the evidence directory.
- A slot ComfyUI never produced has no output record, since an output record needs a retained file and its digest. The slot is a `partial_output` or `no_usable_output` failure fact whose subject names the output id, and the status record lists it with status `missing`.
- The status record `status.json` holds the state (`running`, `complete` or `failed`), the project images uploaded (node, image path, `sha256:` digest, uploaded name) and one slot per expected output. The plugin refuses an evidence directory that already holds a status record.
- `observe` answers one `Observation` per question and subject. An empty rubric has no questions, so it returns nothing and writes `observations.json` beside the outputs: one record per output with its identity, evidence path, `sha256:` digest, dimensions and decode status, and no computed value. A non-empty rubric is not supported until the slice that answers questions, and fails loudly.
- `execute` renders the samples a request names; slice 229 settles how (see "Sampling settled in slice 229").
- Optimus's contract names no way to register a plugin, so the plugin adds no entry point. Optimus's `clo.platforms` group still serves the old adapter.

## Observe settled in slice 225

- `describe` declares these ten measurements, and `sample_seed` joins them in slice 229. A `run` question names one by `measurement_id`, and the answer type and scope in the table are the only ones it answers.

  | `measurement_id` | Scope | Answer type | Value |
  |---|---|---|---|
  | `sample_count` | execution | integer | the number of samples in the execution result |
  | `output_width`, `output_height` | output | integer | pixels of the decoded image |
  | `output_decoded` | output | boolean | whether the retained file decodes as an image |
  | `output_sha256` | output | text | `sha256:` and the lowercase hex digest of the retained bytes, the form evidence references use |
  | `sharpness`, `luminance_mean`, `luminance_spread`, `clipped_dark_fraction`, `clipped_bright_fraction` | output | float | the five objective measures of the decoded image, reused from `comfy_opt.core.objective_metrics` (`luminance_spread` is its `luminance_std`) |

- Seeds were not a measurement in this slice. Slice 229 adds `sample_seed`, the eleventh, and sample-scope questions naming any other measurement are answered unavailable because the scope differs.
- A question is answered unavailable, with a reason, when it names no measurement or an undeclared one, when its scope or answer type differs from the measurement's, when the file cannot be read or decoded for a measurement that needs it, or when the value is not finite or breaks the question's bounds or allowed values. Types compare strictly: a boolean is not an integer and an integer is not a float. A value is never defaulted. `output_decoded` and `output_sha256` stay answerable for a file that exists but does not decode.
- One `Observation` is returned per question and subject, in question order and then subject order: the execution once, each sample of the result, each output record of the result. An output-scope observation carries its `OutputRecord`.
- Provenance holds `PACKAGE`, the revision `describe` reports, the question's measurement ID when it names a declared measurement (otherwise none), settings and evidence. Settings are `{"metrics": "metrics-1"}` (the objective metrics version) for the five image measures and empty for the rest. Evidence is the output's reference for output scope and empty otherwise.
- `observations.json` keeps its per-output records and gains an `observations` list holding the returned observations. A `vlm` question, or any non-`run` source, still raises `unsupported_rubric` before anything is written.

## Sampling settled in slice 229

- `execute` renders samples `first_sample_index` to `first_sample_index + count - 1`, one submission each, and refuses a `first_sample_index` or `count` below 1 with `ComfyOptError` code `invalid_sampling` before it claims the evidence directory. The project images are uploaded once for the whole execution. The deadline is one budget across the samples: each wait gets what remains.
- Seed inputs are those `comfy_opt.core.seeds.detect_seed_identities` finds, using the node catalog read from the facade. When the catalog cannot be read (a `ComfyOptError` other than unreachable) detection falls back to input names alone. The derivation reuses `derive_seed`: sample 1 submits the stored values unchanged, and sample `s` above 1 submits `derive_seed(stored, s)` for each seed input, so a seed is a function of the stored value and the sample index alone. The old `plan_seeds` and its replica numbering stay for the old evaluator until slice 7.
- A workflow with no seed input renders one sample, numbered `first_sample_index`, with empty `realized_inputs`, and the result reports `sampling_limitation: single_realization` whatever `count` says, including a count of 1. A workflow with a seed input never reports a limitation.
- `describe` takes no project, so it cannot know a workflow's seed inputs. It declares `sampling: seeded` as the plugin's capability and the execution result reports the limitation per workflow.
- Each `SampleRecord` of a submitted sample holds `realized_inputs` mapping `"<node id>.<input>"` to the integer seed submitted. The result lists every sample that was submitted, including one whose run failed.
- The status record gains a `samples` list, one entry per submitted sample with `sample_id`, `index` and `seeds` (the same mapping), and holds a slot for every requested sample's expected outputs, missing until retained. Its layout changes additively. The graph digest of PRD X6 is not recorded in this slice.
- A fault confined to one sample is recorded against that sample and the remaining samples still render. A run that reports a node error or a status other than success is an `execution_error` fact (candidate) whose subject names the sample and its slots stay `missing`. A graph ComfyUI rejects, or an unreachable ComfyUI, ends the attempt as in slice 1 and renders no further sample; refining these is slice 4.
- Missing-slot facts are decided after every sample has run: a missing slot is `partial_output` while any decoded output remains in the execution and `no_usable_output` otherwise, each with the slot's output id in its subject.
- The status state is `failed` when the execution recorded a failure fact and no decoded output remains, and `complete` otherwise. A request for samples after the first may start at any index; the plugin does not read earlier executions.
- `sample_seed` is a sample-scope integer measurement. Its answer for a sample is the value of its single realized seed input. A sample with no realized input or with several is unavailable with a reason, and no seed is chosen or defaulted. Its provenance names the measurement, has empty settings and no evidence, and the question's bounds and allowed values apply as for every measurement.

## Failures settled in slice 234

- Failure facts are built in `comfy_opt.plugin.failures` from what the facade reports. A `message` is at most 500 characters and a `diagnostic` at most 1000, cut with a trailing `…`. ComfyUI's own words for the failing node are kept inside those bounds and are never replaced by a fixed sentence (F3). A fact message states the failure and never names a rubric question.
- Classification, by cause:

  | Cause | Kind | Responsibility | Subject | Then |
  |---|---|---|---|---|
  | ComfyUI rejects the graph (including outputs it rejects) when no sample has yet been accepted | `invalid_candidate` | candidate | the execution only | The attempt ends |
  | The same rejection at a later sample, after an earlier one was accepted | `invalid_candidate` | candidate | that sample | Later samples still render |
  | A node fails at runtime | `execution_error` | candidate | that sample | Later samples still render |
  | A node fails for memory (the facade's `is_oom` is set) | `resource_exhausted` | candidate, or infrastructure when another sample of the execution produced a decoded output | that sample | Later samples still render |
  | The run ends with a status other than success and names no failing node | `service_unavailable` | infrastructure | that sample | Later samples still render |
  | The per-sample wait lapsed | `limit_exceeded` | candidate | that sample | The job is interrupted and later samples still render |
  | The request deadline's budget lapsed, before or during a wait | `service_unavailable` | infrastructure | the execution only | The job is interrupted and the attempt ends |
  | ComfyUI or the MCP server is unreachable | `service_unavailable` | infrastructure | the execution only | The attempt ends |
  | The run succeeded but a slot has no file | `partial_output` while a decoded output remains in the execution, else `no_usable_output` | candidate | the slot | Decided after the last sample |
  | A retained file does not decode | as the row above | candidate | the slot | Decided after the last sample |

- The memory row decides its responsibility after the last sample: a decoded output anywhere in the execution shows the workflow's own settings fit, so the fault is the environment's. With none it stays the candidate's. This is a mechanical rule, not a measurement of the settings.
- A rejection names the nodes ComfyUI named and its message for each. A runtime failure names the node id, its type and ComfyUI's message, and carries the exception type as the `diagnostic`. The node's input echo (`current_inputs`), the traceback and the rejection `details` are never read (F4).
- Any other `ComfyOptError` from the facade (an unrecognized answer, a withheld action) is a fault of the integration, not a fact about the candidate: the status record is left `failed` and the error propagates, as before.
- `authentication_failed` is not produced. The facade has no credential to refuse and the pinned server's error envelope has no code for an authentication gate that was observed. The kind stays declared by Optimus and unproduced here until a live observation names the envelope.
- Slots of samples that were never submitted stay `missing` in the status record and have no per-slot facts. The cause is already one execution-level fact, and a per-slot candidate fact would blame the candidate for work that never ran. A slot whose sample lapsed or failed likewise has only its sample's fact. Only slots of samples whose run succeeded receive missing or undecodable facts. The status state keeps its slice 229 rule: `failed` with a failure fact and no decoded output, `complete` otherwise, so `complete` does not mean every slot is filled.
- A message, diagnostic, log line or file never holds the endpoint address as configured or a credential in it. The address appears at most as host and port (`redact_address`, reused from `comfy_opt.core.released_feedback`; slice 7 relocates it if that module retires). Text the plugin takes from an error is scrubbed of the configured address before it is bounded.

### Bounded work and cancel

- `describe` declares one execution control, `sample_timeout_seconds`: type `float`, default 900.0, bounds 1.0 to 3600.0, units `seconds`. The contract leaves the declaration's keys open, so it is published as the object `{name, type, default, bounds: {min, max}, units}`. It is the only wait the plugin itself bounds.
- The value arrives in `ExecutionRequest.settings` beside the domain configuration. `comfy_opt.plugin.settings` separates the control from the configuration, and `check` accepts the control's key without an objection. A value that is not a number, is a boolean or lies outside the bounds is refused with `ComfyOptError` code `invalid_settings` before the evidence directory is claimed. Domain configuration stays `PluginSettings`, and its published schema does not list the control.
- Each sample waits `min(sample_timeout_seconds, what remains of the request deadline less a reserve)`, where the reserve is the smaller of 2 seconds and 5% of the deadline. When the control is the smaller, a lapse is `limit_exceeded` and names `sample_timeout_seconds` and its value. When what remains is the smaller, a lapse is the request deadline's budget, which the contract does not call `limit_exceeded`. A sample is not submitted when nothing remains.
- A job the plugin stops waiting for is removed from the ComfyUI queue if it is still pending (`queue` `cancel_queued`) and interrupted if it is running (`queue` `cancel`), each with its `prompt_id`, best effort. A failure of either never changes the fact.
- The plugin holds one submission lock for the whole plugin object. A sample takes it before submitting and releases it when its run ends or is abandoned, so two executions never have jobs from this plugin in ComfyUI together. Taking the lock is a wait inside the request deadline's budget and a lapse is the budget row of the table. Uploads and catalog reads need no lock.
- `cancel(execution_id, environment)` marks an execution in flight in this process as cancelled, stops and removes its current job through the facade that execution opened, and returns nothing. A cancelled execution submits no further sample and leaves its status record `failed`. An unknown or finished `execution_id` is a no-op. No fault of the stop is raised. It targets a `prompt_id`, so it cannot stop a later execution's job. A later call may start while the stop is still taking effect: the server's `cancel` may free models while verifying, which costs a later job a reload and nothing else.
- Queue interrupt: the pinned server (`comfyui-mcp` 0.52.208) offers `queue` `action:"cancel"` (interrupt the running job, optionally one `prompt_id`, waiting and verifying) and `action:"cancel_queued"` (remove one pending job). H15 is therefore kept. The primer's action list was stale and is corrected. Neither action has run against a live ComfyUI; the facade launches the server allowing both `queue:cancel` and `queue:cancel_queued` and never passes `clear_pending`.
