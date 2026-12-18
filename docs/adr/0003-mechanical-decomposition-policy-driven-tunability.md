# Mechanical decomposition, policy-driven tunability

Surface decomposition is **mechanical**, not interpretive. The link-vs-value rule is the entire algorithm: any node input shaped `[node_id, slot_index]` is a structural connection and stays inline in `template.json`; everything else is a value and is extracted into a per-node entry in a surface yaml file. Decomposition is aggressive — every reasonable parameter becomes a yaml key, regardless of whether the user intends to tune it. It runs once, at import.

Decomposition is an **onramp**, not a constraint. Its purpose is to make the proposer's first-line edits land in human-scannable yaml so that `git diff` reads cleanly and the chain history is legible. The proposer is **not** restricted to surface edits — `template.json` remains the proposer's canvas, and structural mutations (add/remove nodes, rewire connections) land there directly. The two stay in sync: a new node's value-shaped inputs get entries in the appropriate surface file.

What the optimizer is **allowed to change** is a separate, user-owned decision: `policy.yaml.platform_policy.tuning` lists frozen node/key pairs. Default is tunable; the user only writes the policy when they want to lock something. Goal pins override policy freezes.

## Why

- Putting "is this relevant?" into an LLM decomposer makes the surface unpredictable and hides the user's policy decisions in the agent's choices.
- Aggressive surfacing means the proposer never needs to re-decompose for value changes. A too-conservative decomposer would force more edits to land in `template.json` than necessary, harming diff legibility.
- Default-tunable matches "press go" UX; opt-in restriction is cheap.
- Treating decomposition as an onramp rather than a hard scope boundary means structural mutations are first-class — comfy-opt isn't reduced to a fancy hyperparameter search the moment a workflow needs a node added.

## Consequences

- One node, one surface file — decomposition partitions nodes across surface files; the same node ID does not appear in two files.
- Re-decomposition mid-chain is out of scope; the import-time decomposition is the only one.
- Freezes are recorded and checked for existence at import, but nothing enforces them at edit time: optimus's surface-compliance floor works at file granularity and cannot express key-level freezes. Enforcement at key granularity needs a proposer check that does not exist yet.
