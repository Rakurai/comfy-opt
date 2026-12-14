# Domain and computational semantics

This document owns the meaning of comfy-opt's distinctive computations. Exact field shapes belong to the Pydantic models once they exist.

## Surface configuration and tunability

A surface configuration is the full set of values in the surface files at one point in the chain. Decomposition applies a link-versus-value rule: an input shaped as a node reference and slot index is a connection and is never surfaced; every other input is a value and is surfaced, so relevance is a user policy decision rather than a decomposition one. Each surfaced node lives in exactly one surface file.

Decomposition groups by the node's class type, tested in this order: a type containing `TextEncode` goes to `prompts.yaml`, one containing `Sampler` to `sampler.yaml`, one containing `Loader` to `model.yaml`, and any other type to `misc.yaml`. An image-loading node such as `LoadImage` is therefore not a model loader. A surface file maps each node ID, as a string, to that node's value inputs by name. A node with no value inputs has no entry, and a file with no entries does not exist. Decomposition regenerates the whole set from the API-format template alone and discards hand edits to surface files. Policy freezes are the `frozen` list under `platform_policy.tuning`, empty at import.

A parameter is tunable unless frozen. Precedence is goal pin, then policy freeze, then tunable. A trusted reference inside a tunable field does not freeze it: trust hides values, not fields. Freezes are enforced at key granularity by the proposer precheck; the framework's surface-compliance floor works at file granularity only and cannot express them.

Node IDs are stable under structural mutation: surviving nodes keep their IDs, new nodes get fresh non-colliding IDs, and removed nodes drop their surface entries.

## Seeds and replicas

A seed input is an integer workflow input whose key name matches `seed`, `noise_seed` or `rand_seed`, case-insensitive. The union of detected seed inputs is the iteration's vary-domain. Each is resolved independently by precedence: goal pin, then surface override, then runner draw. Runner draws are deterministic from the chain seed and iteration identity, so re-running a chain reproduces its seed sequence. The chain seed defaults to a hash of the first commit and can be overridden in configuration.

An iteration runs N seed replicas of one surface configuration, default four. Replicas exist to avoid over-correcting on a single random trial; they are not candidates, and selection between configurations is what iterations are for.

The runner reports a seed strategy as a label plus the precedence step that won: goal-pinned when every seed came from goal pins, clamped for isolation when at least one seed was pinned at the surface level, random otherwise. The proposer may clamp a seed within a single iteration to isolate an effect, but developing a multi-iteration chain on a clamped seed launders single-trial randomness into apparent learning. The runner detects that pattern and emits a warning that the planner reads as hypothesis-level signal; the proposer check does not inspect history.

Replicas with byte-identical outputs form a dedupe group. The plugin evaluator scores each group once and propagates the score, so identical results never pay the vision-model cost repeatedly.

## Comparable output

An iteration is comparable when no iteration-level fault was recorded and at least one replica decoded cleanly. A partial batch, for example three of four decoded, is still comparable and the evaluator scores the decoded replicas, exposing the decoded and total counts. Iteration-level faults are an unreachable ComfyUI, a rejected graph, a runtime error that took down every replica, and every replica failing to decode. The failure-evaluator route is keyed on that signal alone; the router never probes ad-hoc fields.

## Metric aggregation

Goal axes are user-declared evaluation dimensions with a name, description and relative weight. Weights are normalized at load time and axis names must be unique. Forbidden and required elements ride as ordinary axes with continuous scores; there are no hard quality gates.

The primary metric is either the weighted blend of axis scores or a single named axis. The blend is computed per replica and then reduced by median across replicas, so each value in the reduction is a real point in the iteration's distribution. A single-axis metric is the median of that axis across replicas. The evaluator always reports the weighted blend, its standard deviation across replicas, and one median per declared axis, so either selection form works without extra plumbing. A primary metric naming an undeclared axis fails the scaffold check.

When at least two replicas decoded, the evaluator reports an instability summary: spread, range, counts, and a bimodality warning raised when the gap between the top half's minimum and the bottom half's maximum exceeds a configurable fraction of the overall range, default 0.3. This is a diagnostic for the planner, not a routing input; median aggregation stands.

## Goal partition

The goal loader splits a goal into a non-trusted half and a trusted half. Trust is opt-in by the sidecar's existence: with no sidecar there is no trusted half and everything `goal.yaml` says is non-trusted.

With a sidecar, a confidential field is held by the sidecar when the sidecar names it. The confidential fields are the prompt and negative prompt, style targets, notes, per-axis descriptions, per-element descriptions, trusted variables and trusted pinned-input values. A held field's value lives only in the trusted half, and the non-trusted half has the field absent. The user chooses which fields to hold, so a confidential field the sidecar does not name stays non-trusted, as does everything structural: axis names and normalized weights, element names, pinned-input structure and unknown top-level extra context. Axis and element names are therefore labels the frontier roles see in place of the hidden descriptions.

A field present in both files takes the sidecar's value and appears only in the trusted half: the value `goal.yaml` wrote for a held field is discarded, never moved or merged. A pinned input flagged trusted has its structure and flag in the non-trusted half and its value only in the sidecar; a pinned input the sidecar supplies a value for is withheld the same way whether or not it was flagged. A sidecar entry that matches nothing in `goal.yaml`, and any unknown sidecar key, is an error naming it, because a misspelled key would otherwise leave a value unprotected or silently unused.

The non-trusted half is built from `goal.yaml` plus the names of the fields the sidecar holds, never from the sidecar's values, so no trusted value can reach it by construction. An axis needs a description from one of the two files. Element names are unique across the required, optional and forbidden lists, so a per-element description has one target; a bare element name needs no description.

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
