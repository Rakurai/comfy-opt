# Evaluator pipeline and seed replicas

_Story stub from project planning, 2026-12-16. Feature intake expands the behavior and acceptance criteria and pulls detail from the PRD at commit `018f2c8` (stories 16, 17, 17a-c, 19a, 19b, 24, 26, 27 and 28). The route entry in `docs/roadmap.md` (feature 5) holds the agreed scope._

## Outcome

An optimization run scores each iteration against the user's goal instead of the walking skeleton's stub. Each iteration renders several seed replicas, with seeds resolved, deduplicated and the seed strategy reported. Each replica is scored by deterministic objective metrics and by a replaceable vision analyst against the goal's axes and its required, optional and forbidden elements. The per-axis scores are aggregated by median, instability across replicas is flagged, and a batch in which some replicas failed still scores from the replicas that succeeded. Standalone evaluation through `clo evaluate` reports the same scores in its results manifest, as numeric evidence only. Image workflows only.

## Where "good" comes from

_Working assumption, not yet confirmed by the engineer._ comfy-opt and optimus define what a good result is, through the goal spec and bindings that import-and-goal established, and the evaluator scores only against those. A caller that drives comfy-opt passes the user's own description through into the goal and bindings and adds no scoring rules, rubric or acceptance logic of its own. If this is wrong, the goal spec's ownership of the scoring criteria changes and feature intake must revisit it.

## Integration boundary

- The scores enter optimus through the evaluation result of the adapter contract comfy-opt targets today (the pinned `3e068cc`). Feature P re-points that result at the SDK loop's published contract, so the feature keeps the evaluator independent of optimus's retiring Role runner.
- The analyst calls its model through a comfy-opt-owned client behind the adapter's single endpoint-selection point, not through optimus's `typed_call`. The default endpoint is the local vision model chosen in the feasibility spike.
- The results manifest and any commit envelope carry numeric evidence only. Analyst prose stays inside comfy-opt's local boundary until the mixed-trust feature adds a release rule.
- Trust seams in `docs/roadmap.md` (Trust seams to keep open) are constraints on this feature.

## Not in this feature

Video segments and video scoring (feature 10), the output transform and audit log beyond the existing audit line (feature 9), the proposer check (feature 6), and an evaluator calibration check against reference media.

## Open questions

- Seed input detection beyond the name-based heuristic (roadmap open item: seed detection robustness).
- Replica count and parallelism defaults, which need measurement on the engineer's machine.
