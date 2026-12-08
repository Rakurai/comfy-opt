# Roadmap

This document owns the project roadmap: candidate and active features, and open items that span features. Nothing here is sequenced or approved for implementation; project planning orders the features and selects the first. Each feature's approved requirements move into `plans/<feature>/spec.md` when it is planned.

The repository has no source yet. The original product requirements document, including per-module contracts, schemas, storage layout and testing decisions, was dissolved into the owning documents; its full text remains available in Git at commit `018f2c8` (`git show 018f2c8:docs/PRD.md`, and `docs/agent-architecture.md` at the same commit). Feature planning should pull the detail it needs from there into the feature spec, not recreate it from memory. Story numbers below refer to that document and are the traceability handle.

## Candidate features

Status: all `proposed`.

| Feature | Outcome | Stories |
| --- | --- | --- |
| Workflow import and decomposition | A UI workflow imports into a committed experiment target with preserved source, mutable API template, grouped surface files, re-decomposition, and an agent-assisted setup brief. | 1, 2, 3, 4, 5, 6, 7, 7a |
| Goal spec and tuning policy | A goal spec loads with normalized weights and task-type dispatch, keeps unknown keys as non-trusted context, supports pins, and freezes at key granularity with the agreed precedence. | 9, 10, 11, 12, 13, 14, 15 |
| Runner and seed replicas | The runner assembles, submits replicas against ComfyUI, resolves seeds by precedence, dedupes identical outputs, reports its seed strategy and clamp warnings, and fails clearly when ComfyUI is unreachable. | 16, 17a, 17b, 17c, 20, 21 |
| Evaluator pipeline | Replica scores aggregate by median with instability visible, video is segmented and scored per segment, objective metrics sit beside a replaceable vision analyst, and everything is configurable. | 17, 19b, 23, 24, 26, 27, 28 |
| Adapter, routing and failure handling | The adapter conforms to the optimus contract: comparable-output routing including partial replicas, failure-evaluator repair or revise, low-quality results committing normally, abandon and halt semantics, marker commits, and chain inspection. | 18, 19, 19a, 22, 22a, 34 |
| Proposer check | Mechanical precheck and advisory critic enforce legality, with burnout recorded in a marker commit. | 30, 30a, 30b, 30c |
| Role prompts and skill composition | Each primary role receives comfy-opt prompt addenda and per-role context through the layered skill mechanism, inspectable per role. | 29 |
| Trust topology and output transform | Trusted content stays out of frontier roles by construction, evaluator prose is redacted before crossing the boundary, and a per-call audit log and opt-in debug capture exist. | 22b, 25, 31, 31a, 31b, 31c |
| Export | The winning iteration exports to a fresh UI workflow, handling structural changes and auto-placement of new nodes. | 32, 33 |

## Open items

Tracked for resolution during the feature that touches them; none gates the architecture.

- **Optimus pin.** Choose and record the concrete optimus ref in `pyproject.toml` when the package is created.
- **Package and tooling setup.** Create `pyproject.toml` with ruff, mypy and pytest configuration, then fill the primer's validation row.
- **Attach-mode log capture.** Logs are absent when ComfyUI is user-launched. A small shim or process-attach strategy would provide them.
- **Seed detection robustness.** The name-based heuristic misses custom-node seed inputs; consult ComfyUI's input metadata and decide a fallback order during runner work.
- **ComfyUI cache determinism.** Check that the assembler emits byte-identical node JSON for unchanged surfaces so ComfyUI's execution cache is reused.
- **Graph-shape check version drift.** The artokun tool was last audited against older ComfyUI versions; confirm against the user's version or fall back to rejecting at submission.
- **Cancel and clear-queue semantics.** Decide when the runner needs them (timeout, abandon).
- **Video output retrieval.** Confirm the on-disk layout for video outputs maps onto the per-iteration output directory.
- **Vendored skill license.** Confirm the artokun skills license before vendoring any markdown.
- **Setup brief authoring.** Write the concrete brief that import drops into the experiment target.
- **Vision endpoint default (blocks a turnkey install).** Recommend a concrete local vision model and install steps, and document the trust trade-off of choosing a hosted endpoint.
- **Export layout algorithm.** Choose between grid placement in unoccupied regions and a full re-layout library.
- **Export winner selection override.** Default is the best successful iteration; decide the flag for choosing another.
- **History re-injection for the owner.** A trusted-side command that re-inserts trusted descriptions and values into chain history so the owner can read it.
- **Evaluator calibration check.** Optional setup-time scoring of reference media to warn when the analyst endpoint separates good from bad poorly.
- **Empirical choices.** The critic's escalation policy and trusted model choice, analyst parallelism thresholds, and escalation triggers need measurement from real chains before they are fixed.
- **Upstream optimus fix.** The `ProposerCheckObjection` docstring describes severity-tier gating that the implementation does not have: any non-empty list re-feeds the proposer and severity does not affect control flow. The docstring (in the abandon-envelope model, around lines 17-24) should say the gate is binary and severity is presentation only. Publish as an optimus issue when the engineer approves.
