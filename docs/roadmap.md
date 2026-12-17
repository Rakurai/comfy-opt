# Roadmap

The next integration is **Port P**. Optimus has merged its SDK adapter contract. The packaged adapter still targets the earlier runtime pinned in the package configuration. Standalone image evaluation works on that pairing. A live optimization iteration remains outstanding.

## Delivered scope and evidence

Stories record acceptance at delivery. The import story predates scaffold support, and the walking skeleton's single replica and stub evaluator describe that milestone only.

- **1. Feasibility.** The [spike](../spike-results/feasibility.md) established local connectivity, attach-mode log access and a viable local vision analyst. The endpoint selected for the spike distinguished degraded and off-prompt images and returned structured responses reliably. The older tool inventory and role schema trials do not establish SDK compatibility.
- **2. [Import, decomposition and goal setup](stories/import-and-goal/story.md).** Import preserves a UI workflow and creates a committed image experiment target with editable surfaces, a setup brief, pins, freezes, goal partition, sidecar and reference bindings. Drivers must inspect findings even on a zero exit. API input loses layout, groups, notes and execution modes. Revisit it if a drafting client cannot produce UI format. Keep local conversion unless subgraphs or group nodes expose a mismatch with ComfyUI.
- **3. [Walking skeleton](stories/walking-skeleton/story.md).** The adapter registers with Optimus, assembles trusted references, selects endpoints by role, runs images and routes comparable outputs. Standalone evaluation publishes run identity, atomic status and results. The live checks #39, #46 and #55 passed on 2026-12-16 against ComfyUI 0.47.0 (PR #69), covering the catalog fixture, import, conversion against the server's strip action, fixed seed, scaffold and standalone evaluation. **#65 remains open** for one capped live optimization iteration on the original pairing.
- **5. [Evaluator pipeline and seed replicas](stories/evaluator-pipeline/story.md)** ([delivery plan](stories/evaluator-pipeline/plan.md), PR #112). Seed resolution and deduplication, objective metrics and a replaceable vision analyst support median scores and instability reporting across available replicas. Partial batches can score. Missing judgments remain explicit. Required and forbidden output checks are evidence per output and in aggregate. Rescoring retained outputs preserves their source without rendering again. The live check #95 on PR #96 demonstrated four scored outputs. It did not exercise later output checks or rescoring.

## Open decisions

**Live environment and cost.** The engineer starts ComfyUI with `make run`. The verified image setup used ComfyUI 0.47.0, an installed image checkpoint and a local vision model serving structured responses. The pinned optimization smoke path also needs a configured frontier deployment for planning and proposals. Confirm endpoint availability and credentials locally before a run. Smoke runs have no separate monetary ceiling. Per-run model authorization, iteration and run limits still apply. The engineer owns #65.

**Migration and maintenance.** The 2026-12-16 decision to port single-tier first keeps the first image demonstration independent of confidential content. Confirm that import clients provide UI workflows. During the port, reassess the old objection-severity wording and CLI version reporting against the SDK before proposing upstream changes. The testing standard's HTTP fixture description needs separate reconciliation with the MCP fakes.

## Integration and release gates

**P. Single-tier SDK port.** Plan against the [merged adapter contract](https://github.com/Rakurai/optimus/blob/f7dcb8c76754a15cf2e920c0ed8e7ee23804b328/docs/architecture.md#adapters) and [CLI outcomes](https://github.com/Rakurai/optimus/blob/f7dcb8c76754a15cf2e920c0ed8e7ee23804b328/docs/architecture.md#cli-run-outcomes). Repin with the port. Replace the previous role runner, typed calls and endpoint imports with the SDK experiment conversation, checks and adapter evaluation. Keep the analyst client independent. Decide how output-check evidence maps to native constraints and promotion eligibility, including missing judgments. Quality scores have no pass threshold.

Preserve the standalone reader contract for earlier runs, scored and unjudged results, status, output identity and retained evidence. Check the clean-target precondition on shared repositories, including ignored output files. Repeat scaffold and standalone checks (#46 and #55) and exercise one capped live `clo optimize` iteration on the port. Record its pairing separately from #65.

Use the restricted Artokun MCP server, a local vision endpoint and an installed checkpoint for real image runs. Routine tests use fakes. Repeat an authorized smoke test after facade changes. The engineer starts ComfyUI and sets the limits for a small nonconfidential workflow. Verify reference upload and repeat upload, log windows and line prefixes, excluded actions and the handling of unverified enqueue responses. Check cache reuse for unchanged surfaces and custom-node seed ranges. Decide whether timeout or abandon needs cancellation or queue clearing before expanding server access.

**4. Export round trip.** Eligible independently after import. Reopen an unchanged workflow in ComfyUI and export a selected iteration even when it differs from the winner. Start with simple placement of new nodes. Evaluate preserving layout, groups and notes by editing the original if rebuilding with layout hints proves insufficient.

## Work after the port

- **6. Proposer checks.** Split deterministic legality checks from any advisory critic warranted by evidence. Graph checks miss ranges and types. Choose between catalog validation and submission-time handling. Decide how to protect slot-bound image inputs, record exhausted attempts and handle local preparation errors that currently halt a chain.
- **7. Experiment guidance and skills.** Adapt role drafts to the SDK conversation. Keep the resulting guidance inspectable. Check license and attribution for each vendored skill, then add family identification and skill selection to setup.
- **8. Failure handling and chain inspection.** Reconcile repair, revision, abandon, halt and marker outcomes with SDK behavior. Decide what evidence survives retries and where local faults enter failure accounting. Preserve normal recording of low-quality results. Use real chains to assess analyst concurrency, calibration and whether escalation helps.
- **9. Mixed trust.** Deferred until Optimus supplies a hosted release boundary. A free-text scrubber leaked a value in a scripted trial, and shell access reached a gitignored sidecar. Resolve tool confinement or sidecar isolation and evidence release before hosted operation. Include failures that echo values, audit coverage, opt-in debug capture and whether owners need trusted history reconstruction.
- **10. Video.** Deferred until the image path works end to end and there is a real video workflow. Then revisit retrieval, video goals, segment and frame selection and contact-sheet scoring.

Until feature 9, use no genuinely confidential material. Preserve partition, sidecar and substitution tests and central endpoint selection by conversation or role, including the analyst. Keep resolved secrets out of arguments, commits, goals, run files and logs. Keep evaluator evidence structured and numeric without adding free-form prose to manifests or commit envelopes. Preserve content-free audit records of role, endpoint, tier and outcome. ComfyUI errors can still echo inputs.

## Original requirements index

Feature P keeps the existing numbering intact. The original PRD is retained in Git history.

| Feature | PRD stories |
| --- | --- |
| 1 | none |
| 2 | 1, 2, 3, 4, 5, 6, 7, 7a, 9, 10, 11, 12, 13, 14, 15, 31a (structural half) |
| 3 | 20, 21 |
| 4 | 32, 33 |
| 5 | 16, 17, 17a, 17b, 17c, 19a, 19b, 24, 26, 27, 28 |
| P | 20, 21 (to re-verify) |
| 6 | 30, 30a, 30b, 30c |
| 7 | 29 |
| 8 | 18, 19, 22, 22a, 34 |
| 9 | 22b, 25, 31, 31a (remainder), 31b, 31c |
| 10 | 23 |
