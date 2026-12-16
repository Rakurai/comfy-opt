# Domain and computational semantics

This document owns the meaning of comfy-opt's distinctive computations. Exact field shapes belong to the Pydantic models once they exist.

## Surface configuration and tunability

A surface configuration is the full set of values in the surface files at one point in the chain. Decomposition applies a link-versus-value rule: an input shaped as a node reference and slot index is a connection and is never surfaced; every other input is a value and is surfaced, so relevance is a user policy decision rather than a decomposition one. Each surfaced node lives in exactly one surface file.

Decomposition groups by the node's class type, tested in this order: a type containing `TextEncode` goes to `prompts.yaml`, one containing `Sampler` to `sampler.yaml`, one containing `Loader` to `model.yaml`, and any other type to `misc.yaml`. An image-loading node such as `LoadImage` is therefore not a model loader. A surface file maps each node ID, as a string, to that node's value inputs by name. A node with no value inputs has no entry, and a file with no entries does not exist. Decomposition regenerates the whole set from the API-format template alone and discards hand edits to surface files. Policy freezes are the `frozen` list under `platform_policy.tuning` in `clo/policy.yaml`, empty at import. An entry is a mapping with a `node_id` and a `key`, written like a goal pin without the value:

```yaml
platform_policy:
  tuning:
    frozen:
      - node_id: "3"
        key: cfg
```

A numeric `node_id` reads as its string. An entry holds exactly those two fields, both non-empty, and the same pair is not listed twice. A malformed entry fails the policy load with a structured error that names it by position. Policy keys other than the ones comfy-opt reads belong to optimus and are left alone.

A parameter is tunable unless frozen. Precedence is goal pin, then policy freeze, then tunable. A key that is both pinned and frozen is held by the pin, and a pin holds its key whether or not its value is withheld as trusted. Holds are per key, so freezing `cfg` leaves `steps` on the same node tunable. A parameter is a surfaced value input of the template: a connection, or a node and key the template lacks, is never tunable, though a pin or freeze naming one still records its hold. A trusted reference inside a tunable field does not freeze it: trust hides values, not fields. Freezes are enforced at key granularity by the proposer precheck; the framework's surface-compliance floor works at file granularity only and cannot express them.

Node IDs are stable under structural mutation: surviving nodes keep their IDs, new nodes get fresh non-colliding IDs, and removed nodes drop their surface entries.

## Seeds and replicas

A seed input is an integer workflow input (not a boolean, not a connection) whose key name matches `seed`, `noise_seed` or `rand_seed`, case-insensitive, or whose node's catalog entry marks the key `control_after_generate`. The runner reads the catalog for the template's class types through the facade; when it cannot be read, detection uses the names alone and the manifest's `seed_detection` reads `names_only` instead of `catalog`. The union of detected seed inputs is the iteration's vary-domain. Each is resolved independently by precedence: goal pin, then surface override, then runner draw. A surface override is a surface value that differs from the template's value for that input, so an untouched decomposition overrides nothing. Runner draws are deterministic from the chain seed, the run identity, the replica index and the input, so re-running a chain reproduces its seed sequence; a draw is an integer from 0 to 2^64 - 1. The chain seed defaults to a hash of the target's first commit (not its current head, so later commits leave it unchanged) and `platform_config.chain_seed` overrides it. The run identity is the run directory's name for an iteration run and the fixed label `evaluate` for a standalone run, so evaluating the same target state twice reproduces its seeds.

An iteration runs N seed replicas of one surface configuration, `platform_config.seed_replicas`, default four, at least one. When no seed input is drawn, because there is none or every one resolved by pin or surface override, it runs one replica. Replicas run one after another through the same submit, wait, collect and probe path. Replicas exist to avoid over-correcting on a single random trial; they are not candidates, and selection between configurations is what iterations are for.

The runner reports a seed strategy as a label plus the precedence step that decided it: `goal_pinned` (source `goal_pin`) when every seed came from goal pins, `clamped_for_isolation` (source `surface`) when at least one seed came from a surface override, `random` (source `random`) otherwise, and `no_seed_inputs` (source `none`) when none was detected. The proposer may clamp a seed within a single iteration to isolate an effect, but developing a multi-iteration chain on a clamped seed launders single-trial randomness into apparent learning. The runner detects that pattern and emits a warning that the planner reads as hypothesis-level signal; the proposer check does not inspect history.

Outputs with the same `sha256` across replicas form a dedupe group, numbered from 0 in order of first appearance and recorded on each output as `dedupe_group`; an output with no decoded image has none. The plugin evaluator scores each group once, from its first member's file, and propagates the score, so identical results never pay the vision-model cost repeatedly. Aggregation counts a group once per member.

## Comparable output

An iteration is comparable when no iteration-level fault was recorded and at least one replica decoded cleanly. A partial batch, for example three of four decoded, is still comparable and the evaluator scores the decoded replicas, exposing the decoded and total counts. Iteration-level faults are an unreachable ComfyUI, a rejected graph, a runtime error that took down every replica, and every replica failing to decode. A fault confined to one replica (a runtime error, a decode failure, a missing output) stays on that replica: the replica records its phase and code, its slots keep their statuses, and the other replicas still run. Submission rejection, unreachability, a wait that runs out, a reference upload failure and an answer the facade cannot read are run-level: the run stops at the replica that met them, which is recorded with the replicas before it, and the run's failure is that fault. When no replica produced a decoded output, the run's failure is the first replica's fault. The failure-evaluator route is keyed on that signal alone; the router never probes ad-hoc fields.

## Standalone evaluation runs

One `clo evaluate` call is one run: the plugin runner collects evidence from one replica, then the plugin evaluator scores it and writes the manifest. Optimus passes no output directory and no run identity to `clo evaluate`, so comfy-opt supplies both.

**Run identity.** A run id is 1 to 64 characters of letters, digits, `.`, `_` and `-`, starting with a letter or digit. A consumer that must know the id before the run ends supplies it in the environment variable `COMFY_OPT_RUN_ID`; otherwise comfy-opt mints one that sorts by start time. The id is claimed by creating the run directory, which fails when it already exists, so a reused id is refused without touching the first run, and a malformed one is refused before anything is written. The evaluation's `details` report the id and the run directory. Iteration runs under `clo optimize` pass an output directory and are described under Iteration runs.

**Output root and layout.** The output root is `platform_config.output_root`, resolved against the target when relative, and defaults to the target's gitignored `output/`. A run lives in `<output_root>/evaluations/<run_id>/` (layout version 1): `status.json`, `manifest.json`, `logs.txt` when logs were captured, and each retained output at `outputs/replica-<r>/<node_id>-<output_index>/<file>`. Paths inside the status and manifest are relative to the run directory. Nothing outside the output root is written; the assembled graph is never written anywhere, and the run keeps only its hash.

**Expected outputs.** An expected output is a template node whose class type is `SaveImage` (the declared image-output set). Its slots are `(node_id, output_index)`, the index counting that node's files in the order the history lists them; a node with no file keeps slot `(node_id, 0)` marked missing. Files of other nodes are not collected. The runner does not alter `filename_prefix` or any other input, so an unchanged target submits a byte-identical graph and ComfyUI's execution cache is reused.

**Evidence.** Seeds are the seed inputs of the submitted graph, recorded as the graph holds them. A reference image bound to a slot is uploaded as `comfy-opt-<first 16 hex of its sha256><extension>` and the name ComfyUI reports back is wired into the slot's node and recorded with the slot, binding path and file hash. The log capture is the window of the run, defined under Log window; `None` means no window could be established and `""` means the run logged nothing. Free text from ComfyUI (exception messages) is kept; the failed node's inputs, which the server may include, are not.

**Phase of each fault.** The runner probes reachability first. An unreachable ComfyUI at that point raises `comfy_unreachable` before anything is submitted and marks the run failed with phase `unreachable`. A local fault (a trusted reference with no value, a bound file that is missing) raises before any call to ComfyUI and marks the run failed with no phase. From then on a fault is returned as evidence:

| Fault | Phase |
| --- | --- |
| ComfyUI rejects the graph at submission (`comfy_rejected`, including rejected outputs) | `submit` |
| The job ends in error (the server names the failed node, which the failure records), or ends without success and names no node (no node id is recorded) | `runtime` |
| ComfyUI or the server becomes unreachable after the start, including while uploading a reference or fetching an output | `unreachable` |
| The wait runs out, a reference upload fails while ComfyUI is still reachable, or an answer the facade cannot read (including a history that does not know the run) | `mcp` |
| The run succeeded but no expected output is retrievable | `mcp` |
| The run succeeded, no output decoded, and at least one was retained undecodable | `decode` |

A fault fetching one file does not fail the run: that slot stays `missing` with the error text in prose. A run with at least one decoded output and no recorded fault is comparable, even when other slots are missing or undecodable.

**Status file.** `status.json` holds the layout version, run id, state (`running`, `complete`, `failed`), start and update times, and the failure (phase, code and message) when failed. It is written `running` when the run directory is claimed and replaced atomically (a complete temporary file renamed over it). The runner marks a run `failed` as soon as a fault is recorded; the evaluator marks it `complete` or `failed` after it has written the manifest, so a `complete` status always has a manifest beside it. A `failed` status is final. A consumer that restarts reads the status and does not relaunch a run it finds `complete` or `failed`.

**Results manifest.** `manifest.json` holds the layout version, run id, state, the submitted graph's hash, the evaluator version, one entry per replica (index, seeds, the hash of the graph it submitted, its fault when it had one, outputs), the aggregates, the seed strategy and seed detection, the references and the failure (phase and code). An output carries its identity (run id, replica index, node id, output index), its file, hash, dedupe group, size, scores and checks, and one status: `scored`; `missing` (the slot has no file); `render_failed` (a file was retained and does not decode); `evaluator_failed_with_image` (the scorer failed on a readable image, or a decoded output of a run with a recorded failure, which is not scored); `evaluator_failed_without_image` (the retained file could not be read at scoring time). All free text, including the failure message and per-output errors, lives under the single key `prose`, so a reader that must not see prose reads everything else. A run with no scored output has state `failed`: with the run's own failure when the run failed, otherwise with code `evaluator_failed`. Checks are empty until a feature defines them.

**Stub evaluator.** Until the evaluator feature, every declared axis scores 0.0 for every decoded output: structurally valid, with no assessment of the image, and the evaluator version `stub-1` marks it. Aggregates follow Metric aggregation. Both blend values are always reported, so whichever the policy names as its primary metric is present. Evidence that is not comparable yields no scores and empty aggregates.

## Iteration runs

Optimus calls the adapter's run with an output directory for the baseline before the first iteration, `<target>/clo/output/<chain run id>/baseline`, and for each iteration, `.../exp-<n>`. The baseline runs in the target's own checkout. An iteration runs in a worktree of tracked files at the iteration's baseline, so the proposer's edits are what it reads. Both then take the same iteration path: the same runner and stub evaluator as a standalone run.

**Run directory.** The supplied output directory is the run directory, in layout version 1, with `trust_audit.jsonl` beside the run's own files; there is no `evaluations/` level and `platform_config.output_root` does not apply. The run id is the directory's name (`baseline`, `exp-001`). The run is claimed by creating `status.json` exclusively, because the role runner writes `trust_audit.jsonl` into the directory before the run starts; a directory whose `status.json` exists is a reused id and is refused with `run_id_reused`. Re-running `clo optimize` with an existing chain run id therefore needs a fresh id or the old output removed.

**Trusted sidecar.** The sidecar is gitignored, so a worktree does not hold it. An iteration run reads it from the chain's own checkout, found as the parent of the worktree's common git directory, and never copies it into the worktree. Assembly, reference planning and scoring all read the goal this way. A run in the checkout itself reads its own sidecar.

**Chain start.** The first iteration-path run of an adapter instance is the chain start. Before claiming the directory it checks, in this order: role endpoints are configured (`role_endpoints_missing`), each tier's key variable is set and non-empty (`endpoint_key_missing`, naming the variable and never a value), the working tree has no uncommitted or untracked-and-unignored path (`target_not_clean`, naming up to a few paths), and the output directory is gitignored (`output_not_ignored`). The probe of ComfyUI then raises `comfy_unreachable`, with the status file reading failed with phase `unreachable`. On every later run the same probe failure is returned as evidence with phase `unreachable`, status failed, and the iteration is not comparable.

**Failure evidence for the failure evaluator.** The adapter renders a failed run for the failure evaluator as its phase, code, message and failed node id, then the log capture or a statement that none exists. It adds no output path, prompt or value.

**Log window.** The logs the server returns are the last 2000 lines the ComfyUI process holds, each written `<ISO local time> - <message>` with continuation lines unprefixed, in the order written. The runner reads the tail once just before submission and once after the run. The window is the lines after the pre-run tail's final block, which is its last timestamped line with the unprefixed lines that follow it, located as the last occurrence of that block in the post-run tail. A block not found means the log rolled over or the process restarted during the run, and the whole post-run tail is the window; it may then lack the run's earliest lines, a limit of the 2000-line cap. An empty pre-run tail makes the whole post-run tail the window. No clock is compared, so the host's time zone does not matter. A server that cannot give the pre-run tail or the post-run tail leaves no window: the capture is `None`, never an unwindowed tail, so lines of another job never reach the failure evaluator as the iteration's own. A run that fails before the post-run read has `None`.

## Metric aggregation

Goal axes are user-declared evaluation dimensions with a name, description and relative weight. Weights are normalized at load time and axis names must be unique. Forbidden and required elements ride as ordinary axes with continuous scores; there are no hard quality gates.

The primary metric is either the weighted blend of axis scores or a single named axis. The blend is computed per scored output, the sum of each normalized axis weight times that axis's score, and then reduced by median across outputs, so each value in the reduction is a real point in the iteration's distribution. A dedupe group counts once per member. A single-axis metric is the median of that axis across scored outputs. The evaluator always reports the weighted blend (`weighted_blend`), its population standard deviation across outputs (`weighted_blend_std`), and one median per declared axis, so either selection form works without extra plumbing. The names `weighted_blend` and `weighted_blend_std`, and any name starting with `checks.`, are reserved for the evaluator: the goal loader rejects an axis that uses one. A primary metric naming an undeclared axis fails the scaffold check, and import reports it as a finding.

When at least two outputs were scored, the evaluator reports an instability summary under `details["instability"]`: `std` (the blend's population standard deviation), `range` (largest minus smallest output blend), `scored` and `total` (scored outputs and expected output slots across all replicas), `worst_axis_spread` (the largest per-axis population standard deviation across scored outputs) and `bimodal`. The bimodality warning is raised when the gap between the top half's minimum and the bottom half's maximum exceeds `platform_config.bimodality_threshold`, a fraction in (0, 1] of the overall range, default 0.3; the halves are the highest and lowest `n // 2` output blends of the `n` scored outputs, so an odd middle blend belongs to neither, and a range of zero is never bimodal. With fewer than two scored outputs the summary is absent. This is a diagnostic for the planner, not a routing input; median aggregation stands.

## Goal partition

The goal loader splits a goal into a non-trusted half and a trusted half. Trust is opt-in by the sidecar's existence: with no sidecar there is no trusted half and everything `goal.yaml` says is non-trusted.

With a sidecar, a confidential field is held by the sidecar when the sidecar names it. The confidential fields are the prompt and negative prompt, style targets, notes, per-axis descriptions, per-element descriptions, trusted variables and trusted pinned-input values. A held field's value lives only in the trusted half, and the non-trusted half has the field absent. The user chooses which fields to hold, so a confidential field the sidecar does not name stays non-trusted, as does everything structural: axis names and normalized weights, element names, pinned-input structure and unknown top-level extra context. Axis and element names are therefore labels the frontier roles see in place of the hidden descriptions.

A field present in both files takes the sidecar's value and appears only in the trusted half: the value `goal.yaml` wrote for a held field is discarded, never moved or merged. A pinned input flagged trusted has its structure and flag in the non-trusted half and its value only in the sidecar; a pinned input the sidecar supplies a value for is withheld the same way whether or not it was flagged. A sidecar entry that matches nothing in `goal.yaml`, and any unknown sidecar key, is an error naming it, because a misspelled key would otherwise leave a value unprotected or silently unused.

The non-trusted half is built from `goal.yaml` plus the names of the fields the sidecar holds, never from the sidecar's values, so no trusted value can reach it by construction. An axis needs a description from one of the two files. Element names are unique across the required, optional and forbidden lists, so a per-element description has one target; a bare element name needs no description.

## Input slots and reference bindings

The goal declares input slots under the top-level key `input_slots`: a list of entries, each with a `name` and the `node_id` of the template node that loads the image for that slot, written like a goal pin's node. Slot names are unique and non-empty, a numeric `node_id` reads as its string, and an entry holds exactly those two fields. A violation fails the goal load as an invalid goal. A slot has no description: the operator's words about a reference live in its binding. Slot names and node ids are structural, so they stay in the non-trusted half, and the sidecar holds nothing for a slot.

A node is an image loader when its class type is `LoadImage` or `LoadImageMask`, the core nodes that read a named file from ComfyUI's input directory. The set is declared once in code. A slot whose node the template lacks, or whose node has another class type, is an import-time finding.

A reference binding file, `bindings.yaml` at the target root, maps declared slots to images. It holds one key, `bindings`, a list of entries with exactly the fields `slot`, `image` and `purpose`, all non-empty strings:

```yaml
bindings:
  - slot: reference
    image: input/ref.png
    purpose: The composition to match
```

An image path is relative to the target, starts with `input/` and has no `..` segment; the file lives in the target's `input/` directory. A slot is bound at most once; one image may feed several slots. A malformed file fails the load with a structured error that names the entry by position, or by slot when the entry repeats one. The file's own error never carries a purpose, because the operator may have written something confidential there. The bindings file and its purposes are non-trusted. A purpose that must stay confidential needs a trusted counterpart that a later feature defines, and this feature does not offer one.

Loading bindings against the goal's slots and the files on disk reports three failures, each naming the slot or path: a declared slot with no binding, a binding for an undeclared slot, and a bound image that does not exist. An image exists when its path resolves to a regular file inside the target's `input/` directory, so a link that leaves `input/` counts as missing. A target that declares no slots needs no bindings file, and an absent file means no bindings. Uploading references and recording which one fed which slot belong to the run and are outside this feature.

## Import-time checks and findings

Import runs the checks that need only the target's committed files, after the target is written, and reports what they find without removing or rolling back anything: the target is scaffolded, then warned about. A check is a function of the target directory alone, so it runs the same on a freshly imported target and on one the user has edited since. Import is the only caller in this feature; checking beyond import is optimus's scaffold check.

A finding has a severity, a rule, a message and a target. The rule is a stable machine identifier from a vocabulary the code owns, one per distinct problem a check can report. The target is a file path, a node and key, or a file with a node and key when the reference lives in a known file. An error means the target contradicts itself or cannot be used as written: a reference resolves to nothing, a value that must exist does not, or a file cannot be read. A warning means the target is usable but likely to mislead or leak. A finding names the file, node, key or label at fault and never carries a value from any file, so a trusted value cannot reach a finding, a log or the import result.

A file a check needs but cannot read is itself an error finding, not a failure of the check run. A check whose input did not load is skipped, so one bad file does not hide the findings in the others, and it does not report on what it could not read.

Pins and freezes need only name a node and a key present among that node's inputs, connection or value. A surface entry is stricter: it must name a value input, because a connection is never surfaced. Surface values are not compared with the template's, since surface values are what the proposer edits.

A top-level key of `goal.yaml` the schema does not declare reaches frontier roles as raw non-trusted context, so prose that belongs in the sidecar or a declared field is better kept out of it. The long-prose warning fires when any string inside such a value, at any depth, holds at least 200 characters. The threshold is a count of characters per string, not per value, and declared fields are never checked.

A pin flagged trusted loads without a value when no sidecar exists to supply it, and nothing downstream could tell the pin was ever meant to carry one. The checks report it as an error naming the pin. With a sidecar present a missing value is already a goal load error, which the goal check reports against the sidecar.

Slot and bindings checks follow the same rules. A slot check needs the goal and the template; the bindings checks need the goal and the files under the target, so a template that does not load does not hide a missing binding. A bindings file that does not load is one error finding against the file, and the checks that compare it with the slots are skipped. A target that declares no slots and has no bindings file draws nothing. A slot or binding finding names the slot or the image path in its message and carries no purpose; a missing image is reported with the image path as its target file.

## Setup brief

Import writes the setup brief as `AGENTS.md` at the target root and commits it with the rest of the target. It is guidance for an agent or a careful user, not a contract the code reads. It walks the setup in order: inspect `template.json` and the surface files, author `goal.yaml`, set freezes in `clo/policy.yaml`, author the trusted sidecar `goal.trusted.yaml`, and write `bindings.yaml` with the reference images under `input/`. It says that comfy-opt detects no model family and fills in no defaults, so every choice is the reader's, and it names no model family itself. The brief points to the scaffolded files for field shapes and does not restate them, so it cannot drift from the code that owns them. Import also scaffolds an empty `bindings.yaml`, whose comments show the entry shape, and an `input/` directory kept in git by a placeholder file, so a fresh target holds everything the brief mentions and draws no finding. Steps that belong to features not yet delivered, such as choosing skills, join the brief when those features land.

## Video segments and analysis

A segment is a start and length window with a stable identifier derived from policy. Per-segment scores and findings are kept, whole-clip scores are computed by the aggregator from segments, and problems that span segments, such as continuity breaks, are reported as cross-segment issues.

The vision analyst returns per-axis scores with short rationale and evidence references, per-element detections, issues, positive traits and a forward-looking improvement pressure. Its prose describes observable media only and never workflow language such as nodes, samplers or parameter values. This output-space discipline is established by the analyst's prompt and is the structural expression of "the evaluator describes problems and pressures; the planner prescribes fixes". It is not a schema check.

## Proposer check

The check judges legality only: whether a change satisfies user-declared constraints (freeze list, pinned inputs) and ComfyUI's structural requirements (graph parses, models exist, values in range). Quality of the change is the proposer's responsibility. The check does not read goal weights or evaluator output, because mixing legality with strategic value corrupts both.

A deterministic precheck reads the diff against the parent and reports four categorical findings: a frozen or pinned key touched, freeze-list drift in surface yaml, a surviving node renumbered, and a surface entry without a matching template node or the reverse. An advisory critic then makes one model call and adds prose objections about broken connections, missing models or illegal values. Both outputs are concatenated into one feedback block for the proposer.

The framework gate is binary: any objection re-feeds the proposer, and none lets the check proceed. Severity is presentation only and orders the rendered message. The internal finding carries a rule, target and evidence references that fold into the message prose at the optimus seam.

## Output transform invariants

The transform exists only when the trusted sidecar declares trusted content; otherwise it is identity. It may rewrite only prose fields on an adapter-owned allowlist: the success evaluator's lesson and summary, and the failure evaluator's diagnosis. Every other field, including the repair-or-revise routing decision and its directions, is taken from the original output regardless of what the scrubber returned. The allowlist fails safe: a field optimus adds later is sourced from the original until comfy-opt allowlists it. If the scrubber cannot produce valid output within its retry cap, the chain halts rather than emit unscrubbed prose.

## Evaluator-visible failure categories

The failure evaluator names the failure class in its diagnosis prose: rejected by ComfyUI, runtime error, unreachable, decode failure, missing output, MCP error, evaluator error or other. These are prompt vocabulary that shapes the diagnosis and informs the repair-or-revise choice. They are logged for audit and never branched on mechanically.
