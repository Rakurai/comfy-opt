# Node-ID stability is proposer discipline, not assembler magic

Surfaces under `surfaces/*.yaml` key entries by ComfyUI node ID. The proposer is allowed to make structural mutations to `template.json` (add, remove, rewire nodes — see [ADR-0003](0003-mechanical-decomposition-policy-driven-tunability.md)). This raises a stability question: after a structural mutation, what guarantees that surface keys still mean the same node?

The rule: **surviving nodes keep their original IDs; new nodes get fresh non-colliding IDs; removed nodes have their surface entries dropped in the same commit.** Re-numbering a surviving node is a proposer-check-blockable error (the **Proposer precheck** flags it). The proposer is the one responsible — neither the assembler nor decomposition runs after a structural edit.

*Delivery status.* The rule is the approved design; the precheck that enforces it is pending design, so nothing yet verifies it.

The **Proposer precheck** verifies the rule against `git diff <parent>..HEAD`: any node ID present in both `template.json@parent` and `template.json@HEAD` must refer to the same `class_type` (proxy for "same node"); any surface entry whose node ID was deleted from `template.json` must also be deleted; any surface entry whose node ID is new must point at a node that exists in `template.json@HEAD`.

## Why

- **Git diff legibility.** A `surfaces/sampler.yaml` diff that says "node 7's `cfg`: 7.0 → 9.0" reads cleanly; a diff that says "every node renumbered, all surfaces churned" hides intent and makes chain history nearly unreadable. Proposer-discipline keeps the diff signal-rich.
- **ComfyUI execution-cache reuse.** ComfyUI keys its node-execution cache by `(node_id, input_values)`. If model loaders, VAE encode/decode, or other heavy nodes keep their IDs across iterations and have unchanged inputs, ComfyUI reuses cached results — single-iteration runtime drops dramatically. Re-decomposition or content-hash keys would assign fresh IDs each iteration and force every node to re-execute, multiplying chain runtime by orders of magnitude on heavy workflows.
- **No-patch model alignment.** The **Proposer precheck** reads `git diff` directly. A re-decomposition strategy would require the precheck to *also* read the prior decomposition to know which keys are real renames vs. real edits — substantially more complex than the diff-against-rule check above.
- **Trust the proposer where ComfyUI's runtime already trusts it.** ComfyUI accepts arbitrary node IDs in API workflows; ID assignment is a UI convention, not a constraint. The proposer is an LLM agent reading `template.json` and making targeted edits — preserving IDs is a tractable instruction.

## Alternatives considered

- **Re-decompose after each structural mutation.** Cleaner conceptually but produces noisy diffs (every surface file churns whenever any node is added) and forfeits ComfyUI's execution cache. Fights the no-patch model: the **Proposer precheck** would need to reconstruct rename intent from what is mechanically a "drop all + add all" diff.
- **Content-hash surface keys** (e.g. hash of `class_type` + topological position). Robust to ID renumbering but loses the "node 7 is the KSampler" affordance, complicates assembler merge logic, and still doesn't solve the cache-reuse problem (ComfyUI keys on node ID, not hash).

## Consequences

- The proposer's prompt addendum (designed in `agent-design.md`) must include the rule: "preserve node IDs of surviving nodes; new nodes use fresh non-colliding IDs."
- The **Proposer precheck** (story 30, exposed via `adapter.proposer_precheck`) includes the renumbering check.
- The assembler does no ID rewriting. `surfaces/*.yaml` keys must literally match node IDs in `template.json@HEAD`.
- Re-running `comfy-opt decompose` mid-chain is out of scope (see the project intent's boundaries) partly for this reason — re-decomposition could renumber.
