# Mechanical decomposition, policy-driven tunability

Surface decomposition is **mechanical**, not interpretive. The link-vs-value rule is the entire algorithm: any node input shaped `[node_id, slot_index]` is a structural connection and stays inline in `template.json`; everything else is a value and is extracted into a per-node entry in a surface yaml file. Decomposition is aggressive — every reasonable parameter becomes a yaml key, regardless of whether the user intends to tune it.

Decomposition is an **onramp**, not a constraint. Its purpose is to make the proposer's first-line edits land in human-scannable yaml so that `git diff` reads cleanly and the chain history is legible. The proposer is **not** restricted to surface edits — `template.json` remains the proposer's canvas, and structural mutations (add/remove nodes, rewire connections) land there directly. Surface yaml is the path of least resistance for value changes; the template is where structural changes go. The two stay in sync (any new node's value-shaped inputs get a corresponding entry in the appropriate surface file).

What the optimizer is **allowed to change** is a separate, user-owned decision: `policy.yaml.platform_policy.tuning` lists frozen node/key pairs. Default is tunable; the user only writes the policy when they want to lock something. Precedence: **Goal spec** pins (e.g. user-fixed seed) > policy freezes > tunable.

## Why

- Putting "is this relevant?" into an LLM decomposer makes the surface unpredictable and hides the user's policy decisions in the agent's choices.
- Aggressive surfacing means the proposer never needs to re-decompose for value changes. A too-conservative decomposer would force more edits to land in `template.json` than necessary, harming diff legibility.
- Default-tunable matches "press go" UX; opt-in restriction is cheap.
- Treating decomposition as an onramp rather than a hard scope boundary means structural mutations are first-class — comfy-opt isn't reduced to a fancy hyperparameter search the moment a workflow needs a node added.

## Consequences

- The validator (separately, ADR-0004; pending design, so no enforcement is delivered) enforces freezes at the key level inside surface yaml *and* on `template.json` — frozen keys can't be evaded by lifting a value out of yaml into the template. The validator inspects `git diff` against the iteration's parent commit (per the no-patch model in `optimus/docs/no-patch.PRD.md`).
- One node, one surface file — decomposition partitions nodes across surface files; same node ID does not appear in two files.
- Structural mutations to `template.json` must keep surfaces in sync: new nodes' value-shaped inputs get added to the appropriate surface file; removed nodes get pruned. The proposer is responsible; the validator checks.
- Re-decomposition mid-chain is a one-shot tool, not an automatic step. Running `comfy-opt decompose` on an experiment with chain history is allowed but undefined for prior history.
