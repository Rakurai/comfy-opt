# Bounded SDK proof

A manual operator check that the installed Optimus loop drives comfy-opt against a real ComfyUI, with one baseline and at most one subsequent enqueue request. It is separate from the offline rehearsal that `tests/test_bounded_sdk_proof.py` runs on every offline run, and it establishes nothing until the operator completes it.

## Before starting

- The operator starts ComfyUI. Agents never do.
- Calls to the visual analyst and to the optimizer each need their own live approval, with credentials the operator supplies in the environment. Do not run `clo optimize` until both are approved. The optimizer's key variable is `optimizer.api_key_env` in `clo/policy.yaml`; the analyst's is `platform_config.analyst.api_key_env` in `clo/manifest.json`. Set both in the environment you run `clo` from.
- Use Python 3.13 and the installed Optimus pin.

Use a fresh import for this check. Older targets may lack the manifest declarations for `COMFYUI_URL` and `COMFY_OPT_RUN_ID`. An undeclared variable does not reach the adapter. That can select the default server or generate a different standalone run identifier.

## Set up the target

1. With ComfyUI running, import the workflow: `comfy-opt import <workflow.json> <target>` (`--comfyui-url` or `COMFYUI_URL` names the server). `<target>` must not exist yet. The result lists every editable seed in `seed_inputs`, each as a `node_id` and `key`.
2. Configure the target as the `AGENTS.md` setup brief in `<target>` describes: goal, bindings, reference images and freezes. Then add the analyst in `clo/manifest.json`:
   - `platform_config.analyst` with `base_url`, `model` and `api_key_env`.
   - The same variable name under `secrets.evaluator.optional`. Without it the evaluator never receives the key, and `clo scaffold-check` reports an `analyst_key` finding.

   Run `clo scaffold-check -d <target> -o json` with ComfyUI running, because the check probes it. It must report `valid: true`; it makes no model call.
3. In `goal.yaml`, pin every `seed_inputs` entry to 42 under `pinned_inputs` (each entry is its `node_id` and `key` with `value: 42`), and set `platform_config.seed_replicas: 1` in `clo/manifest.json`.
4. In `clo/policy.yaml`, set exactly:

```yaml
stop_conditions:
  max_iterations: 1
  max_abandoned_iterations: 1
  repair_attempts_cap: 0
  check_retry_cap: 0
```

   `max_iterations: 0` means no limit in the installed loop, so the budget cap is 1, not 0. The two retry caps at 0 mean a rejected proposal or a failed submission ends its iteration with no second try, so the policy allows no request after the first experiment's.
5. Commit the target. A dirty surface is refused (exit 1, `DIRTY_SURFACE`).

## Run

```
clo optimize -d <target> -o json --run-id <new-id>
```

Do not use `--run-id` of an earlier run: it continues that run.

## Read the outcome

| Exit | Meaning | Recorded |
| --- | --- | --- |
| 0, `status: completed` | The run ended on a stop condition; read `stop_reason` (`max_iterations reached (1)` or `max_abandoned_iterations reached (1)`). | Measured and abandoned experiments |
| 0, `status: aborted` | The baseline was unusable (no comparable output or no finite primary score). No conversation ran. Its output stays under `clo/output/<run-id>/baseline/` but unmeasured. A repeat under the same run id is refused with `OUTPUT_CLAIMED` and renders nothing, so use a new run id. | Nothing |
| 1 | The command refused to start. Nothing was measured. | Nothing |
| 2 | A halt: ComfyUI lost mid-run, an analyst that could not judge any image, a measured file that changed during evaluation, or a conversation halt. The run was not told to repair the workflow. A halted baseline, and an experiment halted by a platform failure or a changed measured file, keep every attempt directory they claimed, with any image, receipt or partial file produced. A failure before claim, upload or enqueue may leave none, and no halt guarantees a job, an image or a measurement. An experiment halted by the conversation may have its unrecorded attempts removed. A retry with the same run id needs its own explicit operator approval; the run never repeats on its own. A retry takes the next attempt number, can add an enqueue request, and begins a fresh conversation for the same experiment, leaving retained earlier attempts untouched. | An experiment iteration is not recorded, abandoned or counted; a baseline is not measured |
| 130 | Interrupted. An interrupted baseline keeps its attempts; an interrupted experiment's unrecorded attempts may be removed. | The current iteration is not recorded |

Exit 0 alone is not success. A `completed` run with `total_experiments: 0` measured nothing after the baseline and cannot establish success. Abandoned experiments are listed in `experiments` with `abandon_reason`: `check_burnout` is a proposal rejected before any request is made (a frozen input, an upload-supplied image or an unreadable file), and `repair_burnout` is a run whose request or render failed to produce a comparable result.

## Count enqueue requests and measurements separately

- **Enqueue requests** are the `enqueue_workflow` requests comfy-opt made to ComfyUI, rejected ones included. With one replica each attempt makes at most one, so the policy allows at most two: the baseline and one experiment. Count them from an independent record the operator keeps of requests reaching ComfyUI. If no such record exists, the count is **unknown**: report it as unknown and do not retry the run to find out.
- Attempt directories under `clo/output/<run-id>/` (`baseline/attempt-001`, `<experiment>/attempt-NNN`) are not that count. The leaf is claimed before the request, so one can exist with no request made (for example when a reference upload fails first). Optimus keeps the leaves of an experiment that halted on an analyst or ComfyUI failure or on a changed measured file, and the leaves of a failed or interrupted baseline. It removes those of an unrecorded experiment iteration that ended on an interrupt or a conversation halt, so a request can leave none. A rejected proposal creates no leaf. Treat a leaf's presence as evidence of an attempt, not of a request.
- A retained attempt's `manifest.json` failure with phase `submit` and code `comfy_rejected` shows a request ComfyUI rejected. It is evidence only for leaves that survive, so it bounds the count from below and never fixes it.
- Measurements are the `measured` records in `clo history -d <target> --run <run-id> -o json`. Consult the recorded result and any retained `status.json` to investigate a missing measurement. After an authorized retry, an experiment's measurement references the attempt that succeeded: follow its `evidence_ref`, not the earlier attempt numbers, and keep the earlier attempts' directories as they are.

## Inspect the evidence

For the measured experiment, using `clo show <experiment-id> -d <target> --run <run-id> -o json`:

- `measured_parent` is the baseline's commit.
- The workflow change from that parent is the diff shown, limited to `template.json` and `surfaces/`.
- `evidence_ref` names the attempt directory. Its `manifest.json` has the attempt's identity, seed 42 for every replica, and each image's `sha256`; the retained image file must hash to that value (`shasum -a 256`).
- `eligible` follows only explicit constraints. A poor score does not make a result ineligible.

The proof succeeds when one experiment is measured with the baseline as its parent and its retained image matches the recorded digest. Report the revision, `stop_reason`, the enqueue-request count (or unknown), the measurement count and that digest.
