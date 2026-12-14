# Roadmap

This document owns the project roadmap: the route of features toward the project outcome, the decisions that shape it, and open items that span features. The route below was agreed on 2026-12-08. Feature 2 is delivered on its feature branch and awaits the lead's review; features after it have not started. When a feature is planned, its outcome, behavior and acceptance criteria are written to `docs/stories/<slug>/story.md` and its implementation requirements to `plans/<feature>/spec.md`. A feature starting does not assign work.

The original product requirements document, including per-module contracts, schemas, storage layout and testing decisions, was dissolved into the owning documents; its full text remains in Git at commit `018f2c8` (`git show 018f2c8:docs/PRD.md`, and `docs/agent-architecture.md` at the same commit). Feature planning pulls the detail it needs from there into the feature spec. The PRD story numbers in the table refer to that document and are the traceability handle; they are distinct from the feature stories in `docs/stories/`, which are written when a feature is planned.

## Route

The route puts the biggest unknowns first and proves optimus conformance against a real ComfyUI before the rest of the system is built, because assumptions in the detailed design are most likely to break on the first live run. Trust structure is built into the first features, not retrofitted.

| # | Feature | Outcome | PRD stories | Needs from earlier work |
| --- | --- | --- | --- | --- |
| 1 | Feasibility spike | Findings from a real ComfyUI settle the go/no-go questions listed under Spike questions, and the vision endpoint default is chosen. A planning outcome, not a delivered capability. | none | Engineer's environment facts (see Open decisions) |
| 2 | Import, decomposition, goal and trust partition | A UI workflow imports non-interactively into a committed experiment target with preserved source, mutable template, grouped surfaces and setup brief; the goal spec loads with the non-trusted and trusted partition and sidecar; pins and key-level freezes work; the goal spec declares input slots and a bindings file maps each to a reference image. Image workflows only. | 1, 2, 3, 4, 5, 6, 7, 7a, 9, 10, 11, 12, 13, 14, 15, 31a (structural half) | Spike findings that change the layout or goal design |
| 3 | Walking skeleton | The adapter registers under optimus's platform entry-point group, passes scaffold check, and completes one real `clo optimize` iteration on a live ComfyUI with a single-replica runner, the assembler with trusted-reference substitution, per-role endpoint selection by role identity, comparable-output routing and a stub plugin evaluator. One authorized live smoke test passes. Standalone evaluation through `clo evaluate` works end to end for a consumer: a minted run id, an atomically updated status file, and a single-replica results manifest in the shape the consumer-interfaces section of the architecture documents. | 20, 21 | Feature 2's experiment target and goal loader |
| 4 | Export round trip | The unchanged workflow translates to API format and back and opens in ComfyUI; a chosen iteration can override the winner; new nodes get simple grid placement. | 32, 33 | Feature 2's translation; can run in parallel with 5 |
| 5 | Evaluator pipeline and seed replicas | Multiple seed replicas per iteration with seed resolution, dedupe and strategy reporting; objective metrics and a replaceable vision analyst; median aggregation with instability flagged; partial-replica batches still score. Image only. | 16, 17, 17a, 17b, 17c, 19a, 19b, 24, 26, 27, 28 | Feature 3's runner and routing; the spike's vision endpoint default |
| 6 | Proposer check | The deterministic precheck and advisory critic enforce legality, with burnout recorded in a marker commit. | 30, 30a, 30b, 30c | Feature 3's adapter hooks |
| 7 | Role prompts and skill composition | Each primary role receives comfy-opt prompt addenda and per-role context through the layered skill mechanism, inspectable per role. Prompts may start as stubs from feature 3. | 29 | Feature 6 for the critic's entries |
| 8 | Failure handling and chain semantics | Iteration-level faults reach the failure evaluator and route to repair or revise; low-quality results commit normally; abandon, halt and marker-commit semantics hold; the chain can be inspected. | 18, 19, 22, 22a, 34 | Features 3 and 5 |
| 9 | Output transform, audit log and debug capture | Evaluator prose is redacted before it crosses to frontier roles or durable history, every model call is audited by tier, and role-call capture is available opt-in. | 22b, 25, 31, 31a (remainder), 31b, 31c | Features 3, 7 and 8 |
| 10 | Video evaluation | Segmented video scoring with a video goal type, frame sampling and contact-sheet analysis, and video output retrieval. | 23 | Feature 5 and the image path working end to end |

Features 4 and 5 can start together after feature 3 because they share no result beyond the experiment target. Feature 3 is recommended to start first among the post-spike features because it exercises every optimus seam. Features 6 and 7 can overlap once feature 3 exists.

## Constraints on the route

- No run uses genuinely confidential content until feature 9 is complete. Features 2 and 3 build the structural half of trust (partition, sidecar, substitution, endpoint selection by role identity); feature 9 adds redaction and the audit trail.
- Routine tests run offline against fakes. Fakes can drift from the real MCP server, so an authorized live smoke test runs as soon as the skeleton exists and again whenever the facade changes.
- Live tests are run by the engineer, on a local ComfyUI with a small image workflow and a capped iteration count; agents run only the offline suite.

## Spike questions (feature 1)

The spike ran against the engineer's real ComfyUI and is complete. Its findings below inform feature 2's specification.

Answered (evidence in `spike-results/feasibility.md`, as of 2026-12-08):

- The MCP tools the facade depends on exist at the pinned version, except that `list_nodes` does not exist and `analyze_workflow` cannot inspect a passed graph; the read allowlists change accordingly.
- The artokun graph-shape check is structural only: it misses out-of-range values, wrong value types and invalid enum values, and reports a missing model as a warning, all of which ComfyUI's own submission validation rejects cleanly and cheaply before queueing. The check cannot be the sole legality probe.
- Submissions through the MCP server randomize seeds unless told not to; the facade must always disable that.
- Local HTTP to ComfyUI, Ollama and LiteLLM works from Python clients through both `localhost` and `127.0.0.1`.
- `get_logs` returns an engineer-launched ComfyUI's runtime logs, which closes the attach-mode log-capture question in principle.

- The LM Studio model `qwen3.8-27b-uncensored` is a fit vision analyst (valid structured output 10/10, clear separation of good, off-prompt and degraded images, about 15 s per image); `llama3.2-vision` separates them poorly and is not fit. The vision endpoint default is the LM Studio model.
- That model and the gateway's `sonnet` both filled all four optimus role schemas 12/12 times with strict structured output, so the skeleton's smoke test can run on the two-tier setup.

Video output layout is not a spike question; it is deferred with feature 10.

## Open decisions

- **Repository host and optimus reach.** Optimus lives on the enterprise host while this repository lives on github.com. For now the optimus pin is a commit SHA, installation requires enterprise access, development uses an editable sibling checkout, and no hosted CI runs. This reopens when hosted CI is wanted, when another project must install comfy-opt, or if the repository moves to the enterprise host.
- **Live environment facts.** Found on 2026-12-08: ComfyUI 0.47.0 (git `v0.47.0-48-g5732bd4cd`) in the sibling `../ComfyUI`, launched by the engineer with `make run` (`make run-usb` redirects input, output and user directories to an external drive); Apple M4 Max with 128 GB; Ollama installed with `llama3.2-vision` among its models and no `qwen2-vl`; the only image-generation checkpoint is Illustrious-XL (SDXL-class), the rest are video or large editing models. Smoke runs have no cost ceiling. Frontier-tier roles (planner, proposer) use the `sonnet` alias on the engineer's `claude-litellm` gateway at `localhost:4001` (Bedrock-backed; the key is in that repository's `.env`); local-tier roles (evaluators, analyst, critic, output transform) call LM Studio directly at `localhost:1337/v1` with the vision-capable model `qwen3.8-27b-uncensored` (port 4000 is held by another project's LiteLLM container); Ollama's `llama3.2-vision` was tested and rejected as analyst. The gateway's `local-coder`, `gemma` and `nemotron` aliases were failing when probed, and `local-coder` points at that other container. Local text models installed include `gpt-oss:20b`, `phi4:14b`, `deepseek-r1:14b` and `qwen2.5-coder:7b`.
- **Local models through optimus.** Optimus built every model client for its roles and its typed-call primitive through an Azure-only factory. On 2026-12-08 the factory was changed to use an OpenAI-compatible endpoint when `AZURE_AI_PROJECT_ENDPOINT` is unset and `OPENAI_BASE_URL` plus `OPENAI_API_KEY` are set; Azure still wins when both are set. A LiteLLM proxy on `localhost:4001` is the engineer's local endpoint, and the deployment name is the model alias it serves. That is enough for a single endpoint but not for the tier split, since the environment variable selects one endpoint per process. Optimus also gained an `Endpoint` value (base URL and key) that `typed_call`, the agent factory, the proposer critic and the client factory accept per call and that overrides the environment; behavior without it is unchanged. Both changes are merged into optimus's main branch. Comfy-opt's role runner selects the endpoint by role identity and passes it on each call, which satisfies the prerequisite of feature 3's per-role endpoint selection and of every internal local-tier call.
- **Value-level legality probe.** Because the graph-shape check misses value ranges, types and enum membership, the proposer-check feature must choose how value-level illegality is caught: leave it to submission and the failure path, or add a deterministic precheck rule that reads each input's declared range and options from the node catalog. This reopens when the proposer check is planned.
- **Import format.** Import accepts UI-format workflows only, which the export round trip and opening the result in ComfyUI depend on. Accepting a workflow drafted in API format was deferred on 2026-12-14; it reopens when a consumer reports that its drafting agent cannot produce UI format. Until then, API-format input is rejected with a clear error.
- **Experiment target shared with a consumer's repository.** A consumer may keep its project in the experiment target's repository. Optimization runs make worktrees and commits there, so consumer files must stay outside the surfaces and either be gitignored or tolerated by a clean-tree check. Decide when feature 3 first runs `clo optimize` against such a target. `clo evaluate` performs no git operations and is unaffected.
- **Image-first scope.** Video support waits for feature 10 and reopens when the engineer has a real video workflow to optimize.

## Open items

Tracked for resolution during the feature that touches them; none gates the architecture.

- **Live import check.** The engineer runs the smoke import (`tests/smoke/test_live_import.py` with `COMFY_OPT_SMOKE_WORKFLOW`) against a real ComfyUI. It confirms the facade's reading of `get_node_info` (input shape, `control_after_generate` on seed inputs, widget order against a saved workflow's `widgets_values`, ComfyUI down surfacing as a tool error). The parser is confined to `_parse_exact_entry` and `_input_spec` in `comfy_client.py`. The smoke test asserts only a non-empty template, so submitting the imported template to ComfyUI is first verified in feature 3.
- **Optimus load check.** The generated `clo/manifest.json` and `clo/policy.yaml` (including `platform_policy.tuning.frozen` and `objective.primary_metric`) have not been loaded by a real optimus install, because `clo` cannot be installed beside the pinned `mcp`. Confirm in feature 3, and resolve the `mcp` pin conflict with optimus's agent-framework at the same time.
- **Consumer notice.** Tell the consumer that import accepts UI-format workflows only (see Open decisions).
- **Slot-bound inputs.** The `image` input of a node tied to an input slot is surfaced and tunable, and nothing holds it against the bound reference. The walking skeleton or the proposer check decides whether slot inputs are held.
- **Import exit status.** Import exits zero even when a finding has error severity, so a driver reads the findings and does not rely on the exit code.
- **Axis named `weighted_blend`.** The primary-metric check cannot tell a goal axis with that name from the blend.
- **Attach-mode log capture.** The MCP server's log tool returns a user-launched ComfyUI's recent lines (up to 2000, timestamped). Decide in the runner feature how to bound them to an iteration's window and what absence means if the tool is unavailable.
- **Seed detection robustness.** The name-based heuristic misses custom-node seed inputs; consult ComfyUI's input metadata and decide a fallback order during feature 5.
- **ComfyUI cache determinism.** Check that the assembler emits byte-identical node JSON for unchanged surfaces so ComfyUI's execution cache is reused.
- **Cancel and clear-queue semantics.** Decide when the runner needs them (timeout, abandon).
- **Vendored skill license.** The artokun repository and package are MIT; re-check for a nested license file when the skills are vendored and keep attribution.
- **Setup brief: family and skills steps.** The brief import writes covers inspection, goal, freezes, sidecar and bindings. Model-family identification and skills selection join it in feature 7, when the skills exist.
- **Export layout algorithm.** Choose between grid placement in unoccupied regions and a full re-layout library, after feature 4's simple placement proves insufficient.
- **History re-injection for the owner.** A trusted-side command that re-inserts trusted descriptions and values into chain history so the owner can read it.
- **Evaluator calibration check.** Optional setup-time scoring of reference media to warn when the analyst endpoint separates good from bad poorly.
- **Empirical choices.** The critic's escalation policy and trusted model choice, analyst parallelism thresholds, and escalation triggers need measurement from real chains before they are fixed.
- **Upstream optimus fixes.** The `ProposerCheckObjection` docstring describes severity-tier gating that the implementation does not have: any non-empty list re-feeds the proposer and severity does not affect control flow. The docstring (in the abandon-envelope model, around lines 17-24) should say the gate is binary and severity is presentation only. Optimus also has no `--version` option on `clo`. Publish as optimus issues when the engineer approves.
