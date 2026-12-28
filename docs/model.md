# Domain and computational semantics

> This document describes retired code: the baseline adapter was removed from the repository, and a later documents feature rewrites it.

This describes the current adapter. The agent-driven design in the product requirements is pending implementation.

This document owns the meaning of comfy-opt's distinctive computations: seeds, run evidence, scoring and the results manifest. Exact field shapes belong to the Pydantic models.

## The workflow

The project's workflow is `workflow.json` at the project root, in ComfyUI API format: node ids map to `{"class_type", "inputs"}`, and an input is a value or a connection `["<node id>", <output index>]`. It is the only workflow file, and what it holds is what runs. The runner submits it as written, apart from seed inputs in replicas after the first and the upload names of project images. A UI-format file in its place is refused with a message naming `comfy-opt import`.

A frozen input, listed under `platform_policy.tuning.frozen`, has no effect on a run. Its value, wiring included, must equal the parent's, and a proposal that changes it draws an objection at Check.

## Seeds and replicas

A seed input is an integer workflow input (not a boolean, not a connection) whose key is `seed`, `noise_seed` or `rand_seed`, case-insensitive, or which the node catalog marks `control_after_generate`. Without a catalog, names alone decide and the manifest records `seed_detection: names_only`.

The seed in the workflow is the seed used. Replica 1 submits the workflow's values unchanged. Replicas 2 to N change only the seed inputs, each to an integer in `0 .. 2^64 - 1` derived from that input's stored value and the replica index, and nothing else enters the derivation. A changed prompt therefore renders with the same seeds as the commit before it, and a repeated request reproduces the same images.

N is `platform_policy.seed_replicas` when the workflow has a seed input, else 1. Replicas exist to avoid over-correcting on one random draw; they are not candidates. Outputs with the same `sha256` share a dedupe group, numbered from 0 by first appearance. The evaluator judges each group once and every member takes the verdict.

## Project images

An `image` input of a `LoadImage` or `LoadImageMask` node that names a regular file inside the project, such as `input/photo.png`, is a project image. The runner uploads it once as `comfy-opt-<first 16 hex of sha256><extension>`, points the node at the uploaded name for the submission, and records node, path and digest. Any other value is left to ComfyUI. A path under `input/` that is no file of the project is an objection at Check.

## Comparable output

A run is comparable when no run-level fault was recorded and at least one replica decoded cleanly. A partial batch is comparable. Run-level faults are an unreachable ComfyUI, a rejected graph, a runtime error that took down every replica, a failed upload, a wait that ran out, an unreadable answer and every replica failing to decode. A fault confined to one replica stays on it. Each fault records the phase it arose in. A ComfyUI that is unreachable is a platform failure that halts without a repair turn; any other fault is repairable evidence. The description released to the repair turn holds the phase, code and failed node id with a fixed sentence, never ComfyUI's words.

## Run directory and evidence

Every run writes one directory: `status.json` (`running`, `complete` or `failed`, replaced atomically), `manifest.json`, `logs.txt` when logs were captured, `analysis/<group>.json` for each judged group, and each output at `outputs/replica-<r>/<node_id>-<output_index>/<file>`. Inside an optimization the directory is the leaf optimus assigns, `clo/output/<run>/<experiment>/<attempt>`, and the files record that identity as given. A standalone `clo evaluate` claims `clo/output/evaluations/<run id>`; the run id comes from `COMFY_OPT_RUN_ID` or is minted, and a reused id is refused. The directory is never committed.

Expected outputs are the `SaveImage` nodes of the workflow, each keyed `(node_id, output_index)`. A missing file keeps its slot with status `missing`.

## Results manifest

`manifest.json` records the run's state and evaluator identity, one entry per replica with its seeds and fault, the aggregates and aggregate checks, `seed_detection`, the project images uploaded, `analyst_skipped` when no analyst ran, and `execution` inside an optimization. Each expected output has an identity (run id, replica, node id, output index), its file and `sha256`, dedupe group, axis scores, element detections, objective metrics, missing evidence, checks and a status that says whether it was scored, missing, failed to render, or kept after an evaluator failure. Free text lives under the single key `prose`, so a reader that must not see prose reads the rest. The layout carries a version and changes are additive.

## Scoring

`goal.yaml` holds `task_type: text_to_image`, an `axes` list (`name`, `description`, `weight`) and the lists `required_elements`, `optional_elements` and `forbidden_elements`. Any other key is an error. Weights are normalized to sum to 1 and axis names are unique. The names `weighted_blend`, `weighted_blend_std` and any starting `checks.` are reserved.

The visual analyst judges one image of each dedupe group against the goal: per axis a score in [0, 1] with a rationale, per element `present`, `absent` or `not_judged` with a note, plus issues, positive traits and an improvement pressure, all in observable-image language. It is one OpenAI-compatible chat call with the image inline and a JSON-schema response format. A transport failure is retried after a wait, and a schema mismatch is retried at once with the rejected answer fed back, each within a bounded budget. A group that exhausts a budget gets missing evidence `analyst_unavailable` or `analyst_malformed` and the others are still judged.

The primary metric is the weighted blend of axis scores per scored output, reduced by median across outputs; the evaluator also reports `weighted_blend_std` and one median per axis. With no scored output all are absent, never zero. A finite zero is a measurement. With at least two scored outputs `details["instability"]` reports the spread and a bimodality flag, which is a diagnostic only.

Without a goal, an endpoint or a key no analyst runs, and each output records which is missing as `goal_missing`, `analyst_not_configured` or `analyst_key_missing`: the result is `judgment: unjudged` with the evidence reference, and optimus commits the try unscored with its images. A malformed goal, or an analyst that fails on every image, raises an evaluator failure and optimus commits the try unscored with its images.

## Output checks and evidence

A required element yields check `required.<name>` (wanted: `present`) and a forbidden element `forbidden.<name>` (wanted: `absent`). A check is `passed`, `failed` or `unverified` with a reason; the manifest aggregates each across every expected slot, so a partial batch never reads `passed`. Checks are evidence, not gates: they change no score, comparability or run state. Optimus alone decides what a constraint excludes.

Objective metrics are five deterministic Pillow measures (sharpness, luminance mean and spread, clipped dark and clipped bright), taken on every decodable output and versioned. They never enter the blend. Missing evidence is a per-output list of `{kind, target}` over a closed set of kinds that says why evidence is absent: a replica failed, there was no goal (`goal_missing`), no analyst endpoint was configured (`analyst_not_configured`), its key was unset (`analyst_key_missing`), the analyst was unavailable or malformed, or an element was not judged.

## Evaluation result and feedback

The result reports the manifest's aggregates as metrics, each check's status as a constraint, the evidence reference (relative to the project root) and the evaluator version. `details` carries run facts for readers and is forwarded to neither the conversation nor Git.

`feedback` is text for the builder's next try. For each distinct image, up to a cap, it gives `Image k (blend 0.62):`, each weak axis as `axis 0.4: rationale`, each failed required or forbidden element with its note, then the improvement pressure. Notes and the whole text are length-capped.
