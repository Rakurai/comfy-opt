# Walking skeleton

_Delivered in PR #68. Statements here about who runs live tests describe the workflow at the time; the current rules are in `docs/agents/workflow.md`._

## Outcome

An imported experiment target runs end to end on a live ComfyUI. The comfy-opt adapter registers with optimus, the target passes optimus's scaffold check, and one real `clo optimize` iteration completes: a planned change is made, the workflow is assembled and run, the output is collected and routed, a stub plugin evaluator scores it, and the result is committed. A consumer can also score a workflow once with `clo evaluate` and read the result from a status file and a results manifest. The skeleton exercises every optimus seam with minimal behavior in each; later features deepen them.

## Behavior

- **Pinned server surface.** The ComfyUI facade drives the `comfyui-mcp` release that ADR-0008 pins. The recorded node-catalog fixture comes from that release. A fixed-seed submission shows that the server submits the seeds it is given unchanged.
- **Registration and scaffold check.** The adapter registers as platform `comfy-opt` through optimus's entry-point group. The generated manifest and policy load in a real optimus install. The plugin runner and plugin evaluator are modules of the adapter, so an imported target carries no scripts, and it passes optimus's scaffold check. Checks that need ComfyUI or model files run against the live instance.
- **Fail fast.** With ComfyUI unreachable at run start, the run fails clearly before any iteration. An unreachable ComfyUI during an iteration is recorded as a failure on that iteration and routes to the failure path.
- **Single-replica run.** The plugin runner assembles the API graph by merging surface values into the template by node ID, substituting trusted references from the sidecar, resolving and recording the seed, submitting through the MCP server, waiting for completion, and collecting the outputs into a per-run output directory outside the worktree. It hashes and decode-probes outputs and emits raw evidence with no interpretation. Failures are recorded by phase.
- **Reference inputs.** Reference images bound to declared input slots are uploaded to ComfyUI before the run, and the run records which reference fed which slot.
- **Comparable-output routing and stub evaluator.** The result router decides from the runner's evidence whether the output is comparable. A stub plugin evaluator returns structurally valid per-axis scores for comparable output, without a vision analyst.
- **Per-role endpoints.** Each role calls the endpoint its tier designates, selected by role identity: frontier roles (planner, proposer) on the frontier endpoint, local roles (evaluators, and the internal analyst, critic and transform when they exist) on the local endpoint. A run records which endpoint each role used.
- **Role access.** Agents never reach the MCP server directly. The read capabilities they may use are skills that comfy-opt defines and that call the facade, so an action no skill wraps is unreachable by an agent. Separately, the one server process runs with an action allowlist covering only what the adapter itself uses, so nothing that installs, restarts or deletes is reachable even by a defect in comfy-opt's own code. This feature builds and tests the restriction; the per-role read sets themselves arrive with the role prompts and the proposer check.
- **Standalone evaluation.** `clo evaluate` runs the run and evaluate steps against the target's current state, with no git operations and no optimization iterations. comfy-opt mints a run id for each evaluation, refuses a reused id, writes under its own output root, replaces a status file atomically as the run moves from running to complete or failed, and writes a single-replica results manifest in the shape the architecture's consumer-interfaces section describes.
- **Live smoke test.** One authorized live test, run by the engineer on a local ComfyUI with a small image workflow and a capped iteration count, drives one optimization iteration and one standalone evaluation.

## Acceptance criteria

- The facade's calls name only tools and actions on the pinned surface, and the catalog fixture is recorded from that release. The engineer's live smoke import succeeds against it.
- A fixed-seed submission through the server runs with exactly the supplied seed.
- The adapter is discovered by optimus under its name, the generated manifest and policy load in a real optimus install, and an imported target passes the scaffold check.
- With ComfyUI unreachable, `clo optimize` and `clo evaluate` fail before any iteration with a clear error. No iteration commit is made and the original branch is untouched; optimus's own empty start commit and experiment branch may remain.
- On the live smoke test, one `clo optimize` iteration with a cap of one completes with a committed result whose commit carries only evaluator output and numeric metrics, and whose raw media and logs live in the gitignored output directory.
- Rerunning the same assembled graph with a recorded seed submits that seed unchanged.
- A trusted reference in the template is substituted at submission and never appears in committed files.
- Planner and proposer calls go to the frontier endpoint and evaluator calls to the local endpoint, verified from the per-call record.
- A reference bound to an input slot is uploaded and recorded against its slot.
- A missing output keeps its slot in the manifest with status `missing`; a failed run leaves a status file reading failed; a reused run id is refused.
- No agent skill wraps a facade operation that queues, writes, installs, restarts or deletes; verified by enumerating the skills against the facade's operations. The server's action allowlist rejects an excluded action when the facade is made to attempt it.
- Routine tests run offline against fakes; the live test is the engineer's.

## Scope boundaries

- One replica per iteration; seed replicas, dedupe and median aggregation belong to the evaluator feature.
- The evaluator is a stub; the vision analyst and objective metrics belong to the evaluator feature.
- No proposer check (precheck or critic), no output transform or audit log, no role prompts beyond stubs, and no export. Each has its own feature.
- Agents receive no ComfyUI read capabilities in this feature; the restriction mechanism is proven without them.
- Image workflows only.
- Substitution is structural trust only; redaction before evaluator output crosses to frontier roles belongs to the output-transform feature, so no run uses genuinely confidential content yet.
- Import keeps its own UI-to-API conversion; the server's conversion is compared against it in a test only.

## Open questions

None blocking. Deferred beyond this feature:

- **Slot-bound inputs.** Whether the image input of a slot-bound node is held against its bound reference. Decided with the proposer check; the skeleton only records which reference fed which slot.
- **Local faults mid-iteration.** Whether a fault in comfy-opt's own preparation of an iteration (an unresolved trusted reference, an invalid template, a missing bound reference file) should route to the failure evaluator instead of halting the chain. Decided with the proposer check, which is the intended guard.
