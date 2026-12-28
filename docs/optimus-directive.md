> Answered. This directive is no longer a source of requirements.

# Draft directive for Optimus • Agent-driven domain work

**Revised after Optimus and Trellis review.** This design requires amendments to Optimus R1, O4, P1 and the plugin and caller contracts. It also affects S4 reference execution and N2 usage reporting. The proposals below await engineer approval and evidence from a joint feasibility check. Keep affected integration work on hold.

## Decision requested

Let a domain plugin equip agents that Optimus commissions and governs. For comfy-opt, agents use Artokun's MCP tools directly for every interaction with ComfyUI. General role prompts, the agent runtime, model selection, credentials, independent contexts, limits and records belong to Optimus. The plugin supplies upstream and supplementary skills, role-specific instructions, permitted capabilities and domain evidence requirements.

The current interface delivers guidance as text and assigns execution and image analysis to plugin methods. A text hook alone cannot equip an agent. Requiring the plugin to drive a render would recreate a second MCP client and an execution loop outside the host's agent controls. Please propose the smallest host interface that lets an agent fulfill those responsibilities. Let plugins declare `hook` or `agent` execution. Preserve deterministic execution for other domains. Keep description, local Check and factual observation deterministic. For agent execution, revise the call order and responsibilities of `execute`, `analyze` and `cancel`. Optimus commissions and accounts for the executor and isolated observer. A small deterministic domain hook checks the host record against the assignment and retained evidence without operating ComfyUI.

## Requested changes to Optimus

| Area | Requested agreement | What to demonstrate |
|---|---|---|
| P1, P2 and plugin description | Let a plugin declare skills, tool connections, permitted actions and required environment per responsibility. Optimus applies the intersection with host and operator authority. Keep general prompts and runtime configuration in Optimus. | A builder reads a previously unseen node's published interface directly. It cannot render, read prior outcomes or delete a model through a mixed-action tool. |
| R1 and role independence | Commission an independent executor after Check. Give it the pinned artifact, supplied inputs, neutral controls, limits and evidence destination. Keep the prediction, desired answers and other roles’ conversation histories out. | The builder receives mechanical repair details only. The evaluator sees actual differences and verification limitations without the prediction. |
| O4 and per-try call order | Permit model-backed execution for standalone runs, including more draws at a revision. Declare the runtime requirement and account for model work even with an empty rubric. | A run invokes execution without a proposer, builder, evaluator or new commit. Include S4 reference renders. Report model, usage, elapsed time and available cost by role under N2. A standalone run never changes its revision or commissions a repair. |
| Check, execution and discovery | Keep Check local. Allow agents to inspect live resources through directly attached tools, including when a caller requests discovery. Only the executor submits, monitors and retrieves renders. | A missing model rejected at submission produces an invalid candidate. An unavailable server produces an infrastructure failure. Neither requires a second catalog implementation. |
| N1 and F3 | Enforce grants before tool dispatch, including parallel calls and alternate actions. Bound model turns, submissions, observation and elapsed time. Preserve ambiguous or outstanding jobs after abandonment. | With one render left, only one competing call is admitted. Lost acknowledgement grants no retry. Any interruption is agent-issued through MCP and targets only the authorized job. |
| M1 and N3 | Run vision observation in an isolated host context using plugin instructions and typed questions. Supply an opaque measurement context for safe reuse. Keep retries and model configuration in Optimus. | The observer receives one image and its questions. Identical images can share analysis while retaining separate records. Observer failure leaves images and factual answers available. |

## Authority to demonstrate

A declaration identifies a server by logical name, pinned reference and required environment names. Operator policy approves launch. Intersect requested tools and named argument constraints with host and operator limits. The plugin supplies server-specific restriction settings within that approval. Optimus need not understand Artokun’s `action` convention. Refuse the role with a typed capability error if a required grant cannot be enforced.

**R1 amendment requested.** All configured models are locally owned and trusted with project content. We need independent judgments, separate conversations and appropriate task context. We do not require confidentiality between models. Optimus currently tests whether a role could retrieve withheld information through any permitted path. For trusted agents, propose checking what the host supplies and what agents actually read or receive in prompts, tool results, attachments and follow-ups. This changes the acceptance test and needs explicit Optimus agreement.

Give the builder discovery and, on the first change with an export, inline conversion. Omit history, queue inspection and output retrieval from its tools. Check that the builder works without prior results and the evaluator without predictions. A conversion action that also accepts a path does not justify a filesystem privacy layer, an upstream path restriction or a replacement tool. Preserve operational limits on rendering, destructive actions, candidate edits and evidence writes.

Optimus observed hooks failing open on built-in tools. Test the SDK permission callback separately from pre-tool hooks. Do not infer MCP behavior from either the built-in result or a healthy denial. Independently audit host calls and responses. Detecting an extra submission cannot enforce a hard cap.

**Owner decision if enforcement fails.** Refuse operations requiring an unenforceable hard cap. For local operator-owned compute, a separately approved N1 amendment could permit a bounded overrun only with a demonstrated finite maximum, typed breach reporting and exclusion of excess outputs. Report the measured failure mode and worst-case bound before requesting that decision. No overrun is authorized here. Hard spending limits still require prevention.

## Caller and evidence amendments

**Before submission.** Keep `clo validate` model-free and side-effect-free. Publish mode, requirements, limits and typed controls. Report each prerequisite in `effective` as satisfied, unsatisfied or not probed. Unsatisfied prerequisites also produce typed errors, including missing model configuration, missing required environment or an unapproved server. Trellis may enable Submit for unprobed services while showing “not checked”.

**Live readiness.** The first bounded stage of Change, Optimize and Run checks live dependencies through an authorized agent. Account for usage under N2. Failure returns a typed code, stage and guidance before a render, try slot, commit or card. No separate readiness command.

**Controls.** A Run takes count and declared `execution_controls`, with no free-text variation instruction. Change also accepts caller instructions and context. Optimization takes neutral controls from the proposer. Keep predictions out of that text through domain guidance and review. The host cannot guarantee semantic neutrality. Frozen inputs override experiment controls, which override executor discretion. Count alone permits only eligible randomness. Return conflicts as typed codes with affected input, prevailing constraint and bounded explanation.

**Durable results.** Expose per-role usage and per-sample realized settings in change and try records, run results and batch entries. Include model, elapsed time, token usage and cost where available, marking unavailable figures explicitly. Key settings by sample identity with typed input identities and original and submitted values, independent of rubric answers. Preserve missing output slots and execution failure facts separately from unavailable measurements. Use final sample and output IDs for provisional events. Keep generated files outside Git.

**Verification proposal.** Carry `verified`, `incomplete` or `contradicted` separately from execution outcome, measurement availability and file `evidence_status`. Scope by `sample_id` and where applicable `output_id`. Include reason codes, bounded messages and available evidence references. Use the same representation in change and try records, run results, batches and combined views. No new live verification event is needed.

Optimus supplies a generic host record of call identity, time, tool, arguments and response. Correlate acknowledged jobs and retrievals with retained file digests. Neither executor prose nor a history summary establishes the submitted graph. Keep evidence records apart from operational logs. Report any missing link and pursue server gaps upstream.

**Coverage and targets (M2, S3, C4).** Include incomplete evidence in summaries with verified and incomplete counts alongside total, available and missing. Retain contradicted evidence for inspection but exclude it from reductions and target decisions. Count exclusions separately with reasons, never as missing measurements. In combined views preserve counts per source and identify the affected `sample_id` within its batch, retaining unaffected siblings. A mechanical predicate that depends on incomplete evidence is inconclusive. The evaluator must cite limitations in qualitative judgments. Incomplete evidence alone cannot establish target attainment.

**Selection and re-execution.** Every completed try remains selectable with limitations visible. Missing corroboration alone never causes abandonment. For a wholly contradicted execution in Change or Optimize, propose a new attempt at the unchanged candidate only under an explicit re-execution cap and fresh attempt identity. This consumes no builder repair turn and remains within overall limits. If no such attempt is authorized or the contradiction persists through the cap, abandon for execution integrity. Run reports the result without repair or automatic re-execution.

**Interrupts.** On SIGINT, stop without a new model call or cancellation. After deadline expiry only, allow separately authorized cancellation with its own turn and time limits when a specific job can be targeted safely through MCP. Never rewrite the attempt outcome. Include outstanding jobs in the terminal event and error document with sample, known job ID and last known state or uncertainty. Ordinary output events need no job ID. Persist unresolved jobs across restarts and expose their last known state through read-only `clo status` until later evidence resolves them. Distinguish them from an active Optimus operation. Status performs no probe or cancellation.

**Caller fixtures after approval.** Request examples for all three verification states, a combined view with one sample excluded, an unprobed prerequisite, a typed control conflict and an interrupted operation with an outstanding job still visible after restart.

## Trellis handoff

Trellis confirmed Start and Change suffice. Show the setup card without a try. Accept a description alone or store the optional UI export as an attachment and pass its path as a declared file input. Prefill an editable first instruction such as “Establish the workflow from this.” The builder converts inline through MCP during Change. Replace conversion at upload. Show the supplied name, in-tree path and digest on the first change card.

Label the count as samples. Two submissions producing two images each are two samples and four outputs. Show verification limitations beside affected results, including after reopening a card.

## Joint feasibility check before contract approval

Propose using Optimus’s SDK harness with comfy-opt’s pinned server, subject to both owners’ approval. Record the SDK and server builds, configuration, per-case results, unresolved gaps, turns, latency and cost. Use scripted-agent conformance cases for control flow. Reserve model work and live renders for separately authorized runs.

1. Test denied operations, action-free tools and compact dispatch with disposable fixtures. Simulate destructive actions against a fake service only.
2. Convert an inline export and inspect an unfamiliar noise input. Inspect the actual role contexts and tool results for evaluation feedback reaching the builder or predictions reaching the evaluator. Verify that output writes stay inside the assigned evidence directory.
3. Test the permission callback and pre-tool hooks independently against a fake service. With one render remaining, two concurrent requests must start at most one job. An exception, timeout or invalid decision must admit zero submissions under the tested enforcement stack. Confirm typed refusals and independent audit coverage before live work.
4. Require both samples of an ordinary authorized two-sample run to verify from host-captured submissions, responses and saved-file digests without executor testimony. Use altered and incomplete fixtures to distinguish contradiction from missing proof. Check deadline, interrupt, restart and late-result handling.

Return the evidence and unresolved contract choices to both projects before proceeding. No runtime enforcement result is assumed here.
