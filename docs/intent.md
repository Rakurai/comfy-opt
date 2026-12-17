# Project intent

comfy-opt is the optimus `PlatformAdapter` for ComfyUI workflows, together with a small `comfy-opt` CLI for workflow-shape operations. The intended closed loop for ComfyUI image and video workflows lets optimus propose a change, run it on a live ComfyUI, judge the media against a stated goal, and learn from the result.

## Problem and users

A ComfyUI practitioner has a workflow whose output they want to improve: sharper, more on-prompt, fewer artifacts, more on-brand. Iterating by hand means editing a node, queuing, watching, judging and repeating for hours per dimension, with no memory across attempts. Optimus provides the closed loop in the abstract but knows nothing about ComfyUI: it cannot translate a visual-quality goal into workflow mutations, evaluate generated media, or diagnose ComfyUI failures. comfy-opt supplies that domain behavior.

The user does not want to learn optimus internals, write platform glue or fork prompts. They point the tools at a workflow and a description of what good looks like, and later collect a better workflow. Users run their own ComfyUI, a local vision model and an optimus install, driving the steps by hand or from an external orchestrator.

## Intended outcome

The user supplies a UI-format workflow and a goal spec and receives an exported UI-format workflow that scores better against the goal. The chain history records why each change was made and what it achieved, including negative results and abandoned directions.

## Behavior the product must provide

The following requirements include planned capabilities. Image evaluation is available. Video, export and safe mixed-trust operation are pending. Use only nonconfidential inputs until a safe release mechanism is in place.

- **Import and decomposition.** A UI workflow converts to API format without hand-editing. The original is preserved unchanged. Every non-connection parameter is surfaced in human-scannable yaml grouped by node role, so the user can see what is tunable. Decomposition is an onramp: the optimizer may also restructure the graph when surface edits are not enough.
- **Goal specification.** The user declares task type, weighted evaluation axes (relative ratios, no arithmetic), required, optional and forbidden elements, and pinned inputs. Unknown top-level keys are kept as non-trusted context.
- **Tuning policy.** Everything surfaced is tunable by default. The user freezes node and key pairs at key granularity. Goal pins override policy freezes.
- **Optimization runs.** Each iteration evaluates one surface configuration across several seed replicas so one unlucky seed does not mislead the chain. Scores aggregate by median, with instability visible. Low-quality results commit as ordinary results with a low metric, not as errors. Iteration-level faults route to a failure analysis that decides between repair and revise. Environment failures halt the chain visibly instead of producing repeated abandons.
- **Evaluation.** In the planned video path, video is scored per user-configured segment. Objective metrics are computed deterministically alongside vision-model critique. The vision analyst is replaceable.
- **Confidential content.** Users may declare content that frontier-tier roles must never see. Those roles hold references only, and evaluator output is redacted before it reaches frontier roles or durable history. A per-call audit log shows which tier each call ran on.
- **Export and inspection.** In the planned export path, the winning iteration exports to a fresh UI workflow, including graphs whose structure changed. The user can inspect the chain through optimus's own history commands.

## Boundaries

- comfy-opt is an adapter. Optimus owns the optimization loop, role wire schemas, routing, scoring, commit format and halt and abandon behavior. comfy-opt does not orchestrate multiple chains, schedule resources or supervise long runs; those belong to whatever drives it.
- A live ComfyUI is required for import, scaffold checks and rendering, reached through the `comfyui-mcp` server. comfy-opt duplicates no ComfyUI capability (graph checking, node catalog, model listing).
- A vision-capable model endpoint is required for the shipped analyst. Standalone evaluation can report unjudged results without it. Re-scoring retained outputs requires the endpoint and no live ComfyUI.
- One linear chain per experiment. No population search, pairwise tournaments, advanced motion metrics, model-compatibility solving, cost tracking or quality threshold gates.
- Re-decomposing a workflow that already has chain history has undefined behavior.
