# Evaluator pipeline and seed replicas

_Story stub from project planning, 2026-12-16. Feature intake expands the behavior and acceptance criteria and pulls detail from the PRD at commit `018f2c8` (stories 16, 17, 17a-c, 19a, 19b, 24, 26, 27 and 28). The route entry in `docs/roadmap.md` (feature 5) holds the agreed scope._

## Outcome

An optimization run scores each iteration against the user's goal instead of the walking skeleton's stub. Each iteration renders several seed replicas, with seeds resolved, deduplicated and the seed strategy reported. Each replica is scored by deterministic objective metrics and by a replaceable vision analyst against the goal's axes and its required, optional and forbidden elements. The per-axis scores are aggregated by median, instability across replicas is flagged, and a batch in which some replicas failed still scores from the replicas that succeeded. Standalone evaluation through `clo evaluate` reports the same scores in its results manifest, as numeric evidence only. Image workflows only.

## Attributable evidence

Beyond the primary metric optimus searches on, the evaluator produces evidence a reader can attribute, for each output and in aggregate: which output was evaluated (its identity in comfy-opt's output layout), which evaluator and version produced the score, which goal axis or element the score is for, and which evidence is missing, such as a failed replica, an unavailable analyst or an element the analyst could not judge. The evidence is structured fields and numbers, not prose, so it fits the numeric-only manifest seam.

## Ownership

The operator defines the objective upstream, in the goal spec and bindings that import-and-goal established. comfy-opt owns the evaluator's semantics, output identity, the output layout, `COMFY_OPT_RUN_ID`, reference binding, and the status and results manifest schemas. Optimus owns `clo evaluate` and `clo optimize`, adapter discovery and experiment history, and consumes only the evaluation result its adapter contract defines.

## Integration boundary

- Planned in parallel with optimus's SDK-native loop against an agreed evaluation result: the loop publishes its shape early, and this feature builds the evaluator so its output maps onto that result as well as onto the contract comfy-opt targets today (the pinned `3e068cc`). The evaluator does not depend on optimus's retiring Role runner.
- The analyst calls its model through a comfy-opt-owned client behind the adapter's single endpoint-selection point, not through optimus's `typed_call`. The default endpoint is the local vision model chosen in the feasibility spike.
- The results manifest and any commit envelope carry numeric evidence only. Analyst prose stays inside comfy-opt's local boundary until the mixed-trust feature adds a release rule.
- Trust seams in `docs/roadmap.md` (Trust seams to keep open) are constraints on this feature.

## Not in this feature

Video segments and video scoring (feature 10), the output transform and audit log beyond the existing audit line (feature 9), the proposer check (feature 6), and an evaluator calibration check against reference media.

## Open questions

- Seed input detection beyond the name-based heuristic (roadmap open item: seed detection robustness).
- Replica count and parallelism defaults, which need measurement on the engineer's machine.
