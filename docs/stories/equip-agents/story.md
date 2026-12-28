# Equip the agents

## Outcome

Optimus loads comfy-opt for agent execution and commissions a builder, executor, proposer, evaluator and observer that can do their assignments in ComfyUI through Artokun's MCP server. A run's deterministic measurements come from the executor's own report and the files it names.

## Behavior

The description declares agent execution and equipment for each role: upstream and supplementary skills, the MCP server connection with the environment it needs, and short instructions where the upstream skills leave a gap (A1, A3, A4, D5). The plugin supplies guidance for a role only where the equipment does not already cover it (D1).

The builder can convert a supplied UI export inline, inspect an unfamiliar node's published interface and look up installed models (V1, H9). It edits and validates the API graph with Artokun's `create_workflow` actions, uploads the supplied images the workflow uses under distinct names that include the source filename, and writes the returned names in the loaders (W2, D2). The executor submits one graph per sample, restores a supplied image ComfyUI has lost from its recorded path under the same name, varies only the randomness the controls allow, and reports requested and realized samples, settings, files and failures (X1 to X3, X6, W2, D6). The proposer and evaluator receive the ComfyUI context their assignments need (D3, D4). The observer applies the anchors for bounded ratings (B4). Installation, process management, model downloads, training and destructive queue operations are not equipped.

`observe` answers the `run` questions the description declares from the request, the executor's report and the files under the output directory. It answers once per applicable subject, treats zero and false as values, gives a reason for an answer it cannot take and asks for no measurement when no question is asked (B1 to B3, B6).

## Acceptance criteria

1. Optimus's interface types accept the plugin: it satisfies `DomainPlugin` without `execute`, and the description declares agent execution and equipment for each role. Offline.
2. `observe` returns the answers the PRD describes for a readable image, a corrupt sibling, a zero value and an empty question list, with provenance. Offline, against Optimus's fixtures and local images.
3. A builder commissioned with a UI export containing bypassed nodes, reroutes and primitive inputs writes the intended API workflow, and an unresolved connection is named by node and input (V1).
4. An executor assigned four samples reports requested and realized counts separately with settings, files and any failure cause (X3, X6).
5. A builder given a supplied portrait uploads it once for two loaders under a name that another project's `portrait.png` cannot replace, and the recorded workflow stays unchanged across additional runs. After ComfyUI loses the upload, the executor restores it under the same name, and when the source path is also missing the run fails and names the file and path (W2, X4).
6. With a locked source shared by two randomness inputs, the executor leaves it fixed and reports why (X2).
7. The configured MCP connection withholds the operations outside scope, checked against the server the plugin pins.
8. Each retained responsibility names the capability of Optimus, the agent runtime or the upstream tools that does not already provide it (A2).

Criteria 3 to 7 run against a live ComfyUI under the repository's smoke policy.

## Scope boundaries

Description, settings and local Check belong to [domain hooks](../domain-hooks/story.md). The baseline adapter and its entry point were removed there. Registering the plugin on the entry point belongs to this feature. Optimus owns the agent runtime, limits, stop, progress and the roles' general prompts.

## Open questions

- Whether Optimus accepts an unset `COMFYUI_URL` when the description declares it, given that the plugin supplies the default (see the [roadmap](../../../plans/roadmap.html)).
- Optimus's runtime does not yet run agent execution. Criteria 3 to 7 wait for it, and criterion 5 also needs additional runs (see the roadmap).
