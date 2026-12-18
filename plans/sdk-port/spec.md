# ComfyUI support for the Claude Agent SDK

Requirements for the [image workflow story](../../docs/stories/sdk-port/story.md). Branch `feature/sdk-integration/main` starts at `682d60aa9ba1bcf11d79a2c281d8c833b9f5b0a6`. Use the [reviewed adapter interface](https://github.com/Rakurai/optimus/blob/07668d9a99321519ed9cb10e7eaba8cde39ef1a6/docs/adapter-interface.md) on Python 3.12 or 3.13 with claude-agent-sdk 0.1.48. The [plan](plan.md) moves beside the story at completion.

## One optimizer

Optimus owns the SDK conversation configured by `policy.optimizer`, the policy snapshot, allowed edits, execution budget, repair decisions and Git history. Use its platform interface directly. Give the experimenter ComfyUI guidance and deterministic feedback on invalid edits. Check frozen inputs against the parent, including edits through the template. Preserve goal pin precedence. Reject an edit to a bound image input before rendering and explain that upload supplies the image. Keep the binding intact. Other inputs remain subject to their own rules. Reject invalid changes before queueing and let Optimus direct correction in the same conversation.

Use one `goal.yaml`. Replace `platform_config.role_endpoints` with optional `platform_config.analyst` (base URL, model and API key environment variable). Remove the old settings, assumptions and fixtures in the same change. Do not translate earlier configurations or retain an alternate optimizer. Update installation instructions, generated targets and affected architecture and standards together.

Keep optimizer credentials out of the analyst, ComfyUI and MCP processes. Pass each child only its declared inputs and required runtime environment. Keep secrets out of feedback, logs, arguments and history. Check the scaffold without resolving credentials.

## Import for explicit seed selection

Every successful import reports a top-level `seed_inputs` array on stdout. Return each editable seed once as a string `node_id` and string `key` pair, or an empty array when there are none. Use the same detection as the runner on the converted graph with the already fetched node catalog. Preserve the rest of the response and avoid extra discovery. The caller can then pin every reported input to the approved seed.

## Standalone execution

Honor `COMFYUI_URL`, `COMFY_OPT_RUN_ID` and an absolute `platform_config.output_root`. Claim a new directory under `evaluations/<provided-id>` for standalone runs. Preserve [status and manifest semantics](../../docs/architecture.md#consumer-interfaces), relative media paths and digests. Preserve [replica and rescoring behavior](../../docs/stories/evaluator-pipeline/story.md). Unjudged success has retained evidence and empty score metrics. Broken execution reports a failure with a cause.

## Optimization

Use the original project for persistent outputs and the execution checkout for the proposed workflow. Use the engine's per-call context for execution and evaluation. Keep a stable run and experiment identity across attempts. Seed draws follow the experiment. Claim the fresh output location assigned for each attempt. Never derive identity from directory names. A rejected change consumes no render. Diagnose repairable workflow faults separately from an unavailable environment.

Report native scores, explicit constraints and an evidence reference. Delete the synthetic `checks.required_failed` and `checks.required_unverified` metrics and duplicate constraints in result details. Preserve per-output observations. Report unavailable judgments explicitly. Only comparable results with a finite primary can be measured. A secondary score cannot substitute. Preserve evidence if scoring fails or measured inputs drift.

Optimus selects the latest eligible measurement or falls back to the measured baseline. Fallback never rewrites a constraint. Preserve the exact measured attempt in the result so readers can resolve its manifest and verify image bytes after cleanup. Keep the baseline separate.
