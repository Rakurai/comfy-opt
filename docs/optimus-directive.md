# Draft directive for Optimus • Agent-driven domain work

**For review by Optimus and Trellis.** This is comfy-opt's request for agreement. It changes no shared contract by itself. Hold implementation and roadmap changes based on this proposal until both projects have responded and the open points are reconciled.

## Decision requested

Let a domain plugin equip agents that Optimus commissions and governs. For comfy-opt, agents use Artokun's MCP tools directly for every interaction with ComfyUI. General role prompts, the agent runtime, model selection, credentials, independent contexts, limits and records belong to Optimus. The plugin supplies upstream and supplementary skills, role-specific instructions, permitted capabilities and domain evidence requirements.

The current interface delivers guidance as text and assigns execution and image analysis to plugin methods. A text hook alone cannot equip an agent. Requiring the plugin to drive a render would recreate a second MCP client and an execution loop outside the host's agent controls. Please propose the smallest host interface that lets an agent fulfill those responsibilities. Other domains need not adopt agent execution.

## Requested changes to Optimus

| Area | Requested agreement | What to demonstrate |
|---|---|---|
| P1, P2 and plugin description | Let a plugin declare skills, tool connections, permitted actions and required environment per responsibility. Optimus applies the intersection with host and operator authority. Keep general prompts and runtime configuration in Optimus. | A builder reads a previously unseen node's published interface directly. It cannot render, read prior outcomes or delete a model through a mixed-action tool. |
| R1 and role isolation | Commission an independent executor after Check. Give it the pinned artifact, supplied inputs, neutral controls, limits and evidence destination. Keep the prediction, desired answers and private role histories out. | The builder receives mechanical repair details only. The evaluator sees actual differences and verification limitations without the prediction. |
| O4 and per-try call order | Permit model-backed execution for standalone runs, including more draws at a revision. Declare the runtime requirement and account for model work even with an empty rubric. | A run invokes execution without a proposer, builder, evaluator or new commit. A missing required capability is visible before a render is attempted. |
| Check, execution and discovery | Keep Check local. Allow agents to inspect live resources through directly attached tools, including when a caller requests discovery. Only the executor submits, monitors and retrieves renders. | A missing model rejected at submission produces an invalid candidate. An unavailable server produces an infrastructure failure. Neither requires a second catalog implementation. |
| N1 and F3 | Enforce grants before tool dispatch, including parallel calls and alternate actions. Bound model turns, submissions, observation and elapsed time. Preserve ambiguous or outstanding jobs after abandonment. | With one render left, only one competing call is admitted. Lost acknowledgement grants no retry. Any interruption is agent-issued through MCP and targets only the authorized job. |
| M1 and N3 | Run vision observation in an isolated host context using plugin instructions and typed questions. Supply an opaque measurement context for safe reuse. Keep retries and model configuration in Optimus. | The observer receives one image and its questions. Identical images can share analysis while retaining separate records. Observer failure leaves images and factual answers available. |

Use existing runtime facilities wherever possible. Verify permission enforcement against actual arguments, including path access and indirect calls. A tool name alone can cover both safe and destructive actions. The host should enforce declared permissions without embedding ComfyUI rules. If an action cannot be bounded safely, identify the missing capability for review. Do not introduce proxy tools, a scripted MCP driver or a direct HTTP fallback.

## What must cross the boundary

**Request and controls (O2, O3, O4, C4).** Pass a sample count, continuation context and neutral instructions about variation. The proposer supplies experiment controls during optimization. In a directed change or standalone run they come from the caller. Frozen inputs take precedence, followed by experiment controls, then executor discretion. By default, requesting more draws authorizes variation only in sources of randomness. The agent identifies those sources from workflow intent and published interfaces. A count never authorizes a prompt or sampler change.

**Result and evidence (G2, N3).** Preserve the revision, attempt, job, sample and output identities, requested and actual counts, every realized variation and references to local evidence. Distinguish sample count from image count. Keep generated files outside Git. Reconcile provisional events with final identities. A role's report alone cannot verify what ran.

**Verification.** Return machine-readable verification status, scope and reasons separately from completion and answer availability. Distinguish corroborated execution, incomplete evidence and an observed mismatch. Retain incomplete results and disclose limitations to the caller and evaluator. A known mismatch cannot substantiate the intended revision. Agree on the spelling and location of these fields together.

The pinned MCP history summary omits submitted inputs. Test what runtime call records, acknowledgements and retrieved metadata can establish independently. A submitted graph proves what was requested. Job completion and output attribution need their own evidence. Where the server lacks evidence, pursue an upstream issue or contribution to Artokun and preserve the limitation until resolved.

## Trellis review

Use the existing Start and Change operations. Start creates the project and setup commit without a try. Supply the UI export as an ordinary declared input to the first Change with the instruction “Establish the workflow from this.” The builder converts it through MCP, then the normal Check and execution process applies. The completed change is the first card. No import command, project setup hook or separate conversion card is needed.

Please confirm that Trellis can present this flow, convey caller controls, show model-backed standalone work and display verification limitations beside affected results. For example, two submissions producing two images each are two samples and four outputs. If only the second job lacks corroborating settings, keep its two images visible with that limitation.

## Response requested before advancing

- **Optimus** — identify which existing facilities satisfy each request, the smallest necessary contract changes and any incompatible guarantees. Include how grants, role isolation, controls and verification travel through a standalone run and a repaired change.
- **Trellis** — identify any missing request or result data for the first card, additional draws and partial verification. Confirm whether ordinary Start and Change suffice.
- **comfy-opt** — reconcile both responses against the product requirements. Separate unresolved product decisions from capabilities that need a live demonstration. Measure model turns, latency and cost in E1 before choosing operating limits.

Return disagreements with a concrete example and an alternative that preserves the intended guarantee. Agreement on behavior comes before implementation planning.
