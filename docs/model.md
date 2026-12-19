# Domain and computational semantics

This document owns the meaning of comfy-opt's distinctive computations: seeds, run evidence, scoring and the results manifest. Exact field shapes belong to the Pydantic models.

## The workflow

The project's workflow is `workflow.json` at the project root, in ComfyUI API format: node ids map to `{"class_type", "inputs"}`, and an input is a value or a connection `["<node id>", <output index>]`. It is the only workflow file, and what it holds is what runs. The runner submits it as written, apart from seed inputs in replicas after the first and the upload names of project images. A UI-format file in its place is refused with a message naming `comfy-opt import`.

An input the policy lists under `platform_policy.tuning.frozen` as `{node_id, key}` is frozen. Frozen means only that the builder may not change it: a frozen value, wiring included, must equal the parent's. It has no other effect on a run.

## Seeds and replicas

A seed input is an integer workflow input (not a boolean, not a connection) whose key is `seed`, `noise_seed` or `rand_seed`, case-insensitive, or which the node catalog marks `control_after_generate`. Without a catalog, names alone decide and the manifest records `seed_detection: names_only`.

The seed in the workflow is the seed used. Replica 1 submits the workflow's values unchanged. Replicas 2 to N change only the seed inputs, each to an integer in `0 .. 2^64 - 1` derived from that input's stored value and the replica index, and nothing else enters the derivation. A changed prompt therefore renders with the same seeds as the commit before it, a repeated request reproduces the same images, and another image is an edit of the seed, recorded in the commit. The builder is told to change a seed only to give a different image, never to improve a score.

N is `platform_policy.seed_replicas` (default 4) when the workflow has a seed input, else 1. Replicas exist to avoid over-correcting on one random draw; they are not candidates. Outputs with the same `sha256` share a dedupe group, numbered from 0 by first appearance. The evaluator judges each group once and every member takes the verdict.

## Project images

An `image` input of a `LoadImage` or `LoadImageMask` node that names a regular file inside the project, such as `input/photo.png`, is a project image. The runner uploads it once as `comfy-opt-<first 16 hex of sha256><extension>`, points the node at the uploaded name for the submission, and records node, path and digest. Any other value is left to ComfyUI. A path under `input/` that is no file of the project is an objection at Check.

## Comparable output

A run is comparable when no run-level fault was recorded and at least one replica decoded cleanly. A partial batch is comparable. Run-level faults are an unreachable ComfyUI, a rejected graph, a runtime error that took down every replica, a failed upload, a wait that ran out, an unreadable answer and every replica failing to decode. A fault confined to one replica stays on it. Each fault records a phase: `unreachable`, `submit`, `runtime`, `decode` or `mcp`. A ComfyUI that is unreachable is a platform failure that halts without a repair turn; any other fault is repairable evidence. The description released to the repair turn holds the phase, code and failed node id with a fixed sentence, never ComfyUI's words.

## Run directory and evidence

Every run writes one directory: `status.json` (`running`, `complete` or `failed`, replaced atomically), `manifest.json`, `logs.txt` when logs were captured, `analysis/<group>.json` for each judged group, and each output at `outputs/replica-<r>/<node_id>-<output_index>/<file>`. Inside an optimization the directory is the leaf optimus assigns, `clo/output/<run>/<experiment>/<attempt>`, and the files record that identity as given. A standalone `clo evaluate` claims `clo/output/evaluations/<run id>`; the run id comes from `COMFY_OPT_RUN_ID` or is minted, and a reused id is refused. The directory is never committed.

Expected outputs are the `SaveImage` nodes of the workflow, each keyed `(node_id, output_index)`. A missing file keeps its slot with status `missing`.

## Results manifest

`manifest.json` carries the layout version, run id, state, the evaluator identity, one entry per replica (index, seeds, fault, outputs), the aggregates, the aggregate checks, metric medians, missing-evidence counts, `seed_detection`, the project images uploaded, `analyst_skipped` when no analyst ran, and `execution` inside an optimization. An output has an identity (run id, replica, node id, output index), file, `sha256`, dedupe group, size, axis scores, element detections, objective metrics, missing evidence, checks and one status: `scored`, `missing`, `render_failed`, `evaluator_failed_with_image` or `evaluator_failed_without_image`. Free text lives under the single key `prose`, so a reader that must not see prose reads the rest. Layout changes are additive.

## Scoring

`goal.yaml` holds `task_type: text_to_image`, an `axes` list (`name`, `description`, `weight`) and the lists `required_elements`, `optional_elements` and `forbidden_elements`. Any other key is an error. Weights are normalized to sum to 1 and axis names are unique. The names `weighted_blend`, `weighted_blend_std` and any starting `checks.` are reserved.

The visual analyst judges one image of each dedupe group against the goal: per axis a score in [0, 1] with a rationale, per element `present`, `absent` or `not_judged` with a note, plus issues, positive traits and an improvement pressure, all in observable-image language. It is one OpenAI-compatible chat call with the image inline and a JSON-schema response format. A transport failure is retried twice after 2 and 4 seconds, and a schema mismatch twice at once with the rejected answer fed back. A group that exhausts a budget gets missing evidence `analyst_unavailable` or `analyst_malformed` and the others are still judged.

The primary metric is the weighted blend of axis scores per scored output, reduced by median across outputs; the evaluator also reports `weighted_blend_std` and one median per axis. With no scored output all are absent, never zero. A finite zero is a measurement. With at least two scored outputs `details["instability"]` reports the spread and a bimodality flag, which is a diagnostic only.

The analyst's endpoint is `platform_policy.analyst: {base_url, model}` and its key is `COMFY_OPT_ANALYST_API_KEY`. Without a goal, an endpoint or a key no analyst runs: the result is `judgment: unjudged` with the evidence reference, and optimus commits the try unscored with its images. A malformed goal, or an analyst that fails on every image, raises an evaluator failure and optimus commits the try unscored with its images.

## Output checks and evidence

A required element yields check `required.<name>` (wanted: `present`) and a forbidden element `forbidden.<name>` (wanted: `absent`). A check is `passed`, `failed` or `unverified` with a reason; the manifest aggregates each across every expected slot, so a partial batch never reads `passed`. Checks are evidence, not gates: they change no score, comparability or run state (ADR-0019). Optimus alone decides what a constraint excludes.

Objective metrics are `sharpness`, `luminance_mean`, `luminance_std`, `clipped_dark` and `clipped_bright`, measured with Pillow on every decodable output (version `metrics-1`). They never enter the blend. Missing evidence is a per-output list of `{kind, target}` with the closed kinds `replica_failed`, `analyst_not_configured`, `analyst_unavailable`, `analyst_malformed` and `not_judged`.

## Evaluation result and feedback

The result reports the manifest's aggregates as metrics, each check's status as a constraint, the evidence reference (relative to the project root) and the evaluator version. `details` carries run facts for readers and is forwarded to neither the conversation nor Git.

`feedback` is text for the builder's next try. For each distinct image, up to 4, it gives `Image k (blend 0.62):`, each axis scoring below 0.8 as `axis 0.4: rationale`, each failed required or forbidden element with its note, then the improvement pressure. Each note is cut to 200 characters and the whole to 3,000.
