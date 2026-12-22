# Draft directive for Optimus • Agent-driven domain work

**Revised after Optimus and Trellis review.** This design requires amendments to Optimus R1, O4, P1 and the plugin and caller contracts. It also affects S4 reference execution and N2 usage reporting. The proposals below await engineer approval and evidence from a joint feasibility check. Keep affected integration work on hold.

## Decision requested

Let a domain plugin equip agents that Optimus commissions and governs. For comfy-opt, agents use Artokun's MCP tools directly for every interaction with ComfyUI. General role prompts, the agent runtime, model selection, credentials, independent contexts, limits and records belong to Optimus. The plugin supplies upstream and supplementary skills, role-specific instructions, permitted capabilities and domain evidence requirements.

The current interface delivers guidance as text and assigns execution and image analysis to plugin methods. A text hook alone cannot equip an agent. Requiring the plugin to drive a render would recreate a second MCP client and an execution loop outside the host's agent controls. Please propose the smallest host interface that lets an agent fulfill those responsibilities. Let plugins declare `hook` or `agent` execution. Preserve deterministic execution for other domains. Keep description, local Check and factual observation deterministic. For agent execution, revise the call order and responsibilities of `execute`, `analyze` and `cancel`. Optimus commissions and accounts for the executor and isolated observer. A small deterministic domain hook checks the host record against the assignment and retained evidence without operating ComfyUI.

## Requested changes to Optimus

| Area | Requested agreement | What to demonstrate |
|---|---|---|
| P1, P2 and plugin description | Let a plugin declare skills, tool connections, permitted actions and required environment per responsibility. Optimus applies the intersection with host and operator authority. Keep general prompts and runtime configuration in Optimus. | A builder reads a previously unseen node's published interface directly. It cannot render, read prior outcomes or delete a model through a mixed-action tool. |
| R1 and role isolation | Commission an independent executor after Check. Give it the pinned artifact, supplied inputs, neutral controls, limits and evidence destination. Keep the prediction, desired answers and private role histories out. | The builder receives mechanical repair details only. The evaluator sees actual differences and verification limitations without the prediction. |
| O4 and per-try call order | Permit model-backed execution for standalone runs, including more draws at a revision. Declare the runtime requirement and account for model work even with an empty rubric. | A run invokes execution without a proposer, builder, evaluator or new commit. Include S4 reference renders. Report model, usage, elapsed time and available cost by role under N2. A standalone run never changes its revision or commissions a repair. |
| Check, execution and discovery | Keep Check local. Allow agents to inspect live resources through directly attached tools, including when a caller requests discovery. Only the executor submits, monitors and retrieves renders. | A missing model rejected at submission produces an invalid candidate. An unavailable server produces an infrastructure failure. Neither requires a second catalog implementation. |
| N1 and F3 | Enforce grants before tool dispatch, including parallel calls and alternate actions. Bound model turns, submissions, observation and elapsed time. Preserve ambiguous or outstanding jobs after abandonment. | With one render left, only one competing call is admitted. Lost acknowledgement grants no retry. Any interruption is agent-issued through MCP and targets only the authorized job. |
| M1 and N3 | Run vision observation in an isolated host context using plugin instructions and typed questions. Supply an opaque measurement context for safe reuse. Keep retries and model configuration in Optimus. | The observer receives one image and its questions. Identical images can share analysis while retaining separate records. Observer failure leaves images and factual answers available. |

## Authority to demonstrate

A declaration identifies a server by logical name, pinned reference and required environment names. Operator policy approves launch. Intersect requested tools and named argument constraints with host and operator limits. The plugin supplies server-specific restriction settings within that approval. Optimus need not understand Artokun’s `action` convention. Refuse the role with a typed capability error if a required grant cannot be enforced.

Test separate server processes with tool and action allowlists per role, plus SDK tool-name restrictions. Block shared history, queue and output reads for the builder. The pinned server accepts inline graphs and paths on the same conversion action. Its action filter cannot distinguish them. Demonstrate enforced argument restrictions or filesystem confinement for conversion, upload sources and retrieval destinations. If neither works, seek an upstream restriction before enabling the affected grant.

Optimus observed hooks failing open on built-in tools. MCP behavior remains unverified. Test a pre-dispatch render counter with an independent host audit of calls and responses. Detect and report breaches even when enforcement fails. Detection alone cannot guarantee a hard cap. Demonstrate a reliable backstop or report that grant as unsupported.

## Caller and evidence amendments

**Before submission.** Publish the execution mode, runtime requirements, effective limits and typed, bounded controls. Return known missing capabilities and configuration failures in `clo validate` errors. Validation currently makes no model calls and has no side effects. An unprobed service has unknown reachability. Agree how an authorized agent can check live readiness before rendering without implying that static validation established it. Report runtime unavailability explicitly, including an unavailable executor model.

**Controls.** A Run takes count and declared `execution_controls`, with no free-text variation instruction. Change also accepts caller instructions and context. Optimization takes neutral controls from the proposer. Keep predictions out of that text through domain guidance and review. The host cannot guarantee semantic neutrality. Frozen inputs override experiment controls, which override executor discretion. Count alone permits only eligible randomness. Return conflicts as typed codes with affected input, prevailing constraint and bounded explanation.

**Durable results.** Put realized variations on each sample as typed input identities and original and submitted values, independent of rubric answers. Preserve missing output slots and execution failure facts separately from unavailable measurements on change and try records as well as run batches. Use final sample and output IDs for provisional events. Keep generated files outside Git.

**Verification proposal.** Carry `verified`, `incomplete` or `contradicted` separately from execution outcome, measurement availability and file `evidence_status`. Scope by `sample_id` and where applicable `output_id`. Include reason codes, bounded messages and available evidence references. Use the same representation in change and try records, run results, batches and combined views. No new live verification event is needed.

The host records submitted arguments, acknowledgements and job IDs. Correlate retrieval with that job and digest the saved files. Neither executor prose nor a history summary establishes the submitted graph. Keep evidence records apart from operational logs. Report any missing link and pursue server gaps upstream.

**Consequences for agreement.** Keep incomplete evidence visible with its limitations. Retain contradicted results for inspection but exclude affected evidence from summaries and target conditions, including combined views. Give an explicit exclusion reason. Preserve unaffected verified samples and normal selection for an otherwise completed try. For wholly contradicted execution, propose a budgeted new attempt in change or optimization, then abandonment for execution integrity if unresolved. A Run only reports the result. Confirm separately how incomplete-only evidence affects summaries and selection. Trellis renders the recorded decision and never infers eligibility.

**Interrupts.** On SIGINT, stop without a new model call or cancellation. After deadline expiry only, allow separately authorized cancellation with its own turn and time limits when a specific job can be targeted safely through MCP. Never rewrite the attempt outcome. Include outstanding jobs in the terminal event and error document with sample, known job ID and last known state or uncertainty. Ordinary output events need no job ID.

## Trellis handoff

Trellis confirmed Start and Change suffice. Show the setup card without a try. Accept a description alone or store the optional UI export as an attachment and pass its path as a declared file input. Prefill an editable first instruction such as “Establish the workflow from this.” The builder converts inline through MCP during Change. Replace conversion at upload. Show the supplied name, in-tree path and digest on the first change card.

Label the count as samples. Two submissions producing two images each are two samples and four outputs. Show verification limitations beside affected results, including after reopening a card.

## Joint feasibility check before contract approval

Comfy-opt should exercise the pinned server with Optimus’s SDK setup. Record the SDK and server builds, configuration, per-case results, unresolved gaps, turns, latency and cost. Use scripted-agent conformance cases for control flow. Reserve model work and live renders for separately authorized runs.

1. Test denied actions, action-free tools, compact dispatch and role isolation with disposable fixtures. Simulate destructive actions against a fake service only.
2. Convert an inline export and inspect an unfamiliar noise input. Test protected fixture reads through path alternatives, shared history access and writes outside a disposable evidence directory.
3. With two authorized submissions, exercise concurrent requests, excess requests and a failing counter against a fake service. Prove the cap before any live trial. Confirm typed refusals and host audit coverage.
4. Correlate two authorized samples with their job IDs and output digests. Use altered and incomplete fixture records to distinguish contradiction from missing proof. Check deadline, interrupt and late-result handling.

Return the evidence and unresolved contract choices to both projects before proceeding. No runtime enforcement result is assumed here.
