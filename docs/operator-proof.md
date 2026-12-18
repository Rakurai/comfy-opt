# Bounded SDK proof

A manual operator check that the installed Optimus loop drives comfy-opt against a real ComfyUI, with one baseline and at most one subsequent submission. It is separate from the offline rehearsal that `tests/test_bounded_sdk_proof.py` runs on every offline run, and it establishes nothing until the operator completes it.

## Before starting

- The operator starts ComfyUI. Agents never do.
- Calls to the visual analyst and to the optimizer each need their own live approval, with credentials the operator supplies in the environment. Do not run `clo optimize` until both are approved. The optimizer's key variable is `optimizer.api_key_env` in `clo/policy.yaml`; the analyst's is `platform_config.analyst`'s key variable.
- Use Python 3.13 and the installed Optimus pin.

## Set up the target

1. Import the workflow. The import output lists every editable seed in `seed_inputs`.
2. Configure the target as its setup brief describes: goal, bindings, reference images, freezes and the analyst block. Run `clo scaffold-check -d <target> -o json`; it must report `valid: true`.
3. In `goal.yaml`, pin every `seed_inputs` entry to 42 under `pinned_inputs`, and set `platform_config.seed_replicas: 1` in `clo/manifest.json`.
4. In `clo/policy.yaml`, set exactly:

```yaml
stop_conditions:
  max_iterations: 1
  max_abandoned_iterations: 1
  repair_attempts_cap: 0
  check_retry_cap: 0
```

   `max_iterations: 0` means no limit in the installed loop, so the budget cap is 1, not 0. The two retry caps at 0 mean a rejected proposal or a failed submission ends its iteration with no second try, so the run cannot exceed one subsequent submission.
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
| 0, `status: aborted` | The baseline was unusable (no comparable output or no finite primary score). No conversation ran. | Nothing |
| 1 | The command refused to start. Nothing was measured. | Nothing |
| 2 | A halt, including ComfyUI or the analyst becoming unavailable at any point. The run was not told to repair the workflow. | The current iteration is not recorded |
| 130 | Interrupted. | The current iteration is not recorded |

Exit 0 alone is not success. A `completed` run with `total_experiments: 0` measured nothing after the baseline and cannot establish success. Abandoned experiments are listed in `experiments` with `abandon_reason`: `check_burnout` is a proposal rejected before any submission (a frozen input, an upload-supplied image or an unreadable file), and `repair_burnout` is a submission that failed to produce a comparable result.

## Count submissions and measurements separately

- Submissions are the attempt directories under `clo/output/<run-id>/`: `baseline/attempt-001` and `<experiment>/attempt-NNN`. There must be at most two. A rejected proposal creates none.
- Measurements are the `measured` records in `clo history --run <run-id> -o json`. An attempt directory without one is a submission that was not measured; its local `status.json` says why.

## Inspect the evidence

For the measured experiment, using `clo show <experiment-id> --run <run-id> -o json`:

- `measured_parent` is the baseline's commit.
- The workflow change from that parent is the diff shown, limited to `template.json` and `surfaces/`.
- `evidence_ref` names the attempt directory. Its `manifest.json` has the attempt's identity, seed 42 for every replica, and each image's `sha256`; the retained image file must hash to that value (`shasum -a 256`).
- `eligible` follows only explicit constraints. A poor score does not make a result ineligible.

The proof succeeds when one experiment is measured with the baseline as its parent and its retained image matches the recorded digest. Report the revision, `stop_reason`, the submission and measurement counts and that digest.
