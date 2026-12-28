# Equip the agents

## Outcome

comfy-opt declares agent execution and equips a builder, executor, proposer, evaluator and observer to do their assignments in ComfyUI through Artokun's MCP server, in the shape Optimus's plugin contract defines. Each role receives only the operations its assignment needs. A run's deterministic measurements come from the executor's own report and the files it names, and the caller's form offers a question for every measurement the plugin declares. Using the finished applications together on a real change belongs to [First change in ComfyUI](../../../plans/roadmap.html#s-first-change).

## Behavior

The description declares agent execution and equipment for each role: upstream and supplementary skills, the MCP server connection with the environment it needs, and short instructions where the upstream skills leave a gap (A1, A3, A4, D5). The plugin supplies guidance for a role only where the equipment does not already cover it (D1).

The builder can convert a supplied UI export inline, inspect an unfamiliar node's published interface and look up installed models (V1, H9). It edits and validates the API graph with Artokun's `create_workflow` actions, uploads the supplied images the workflow uses under distinct names that include the source filename, and writes the returned names in the loaders (W2, D2). The executor submits one graph per sample, restores a supplied image ComfyUI has lost from its recorded path under the same name, varies only the randomness the controls allow, and reports requested and realized samples, settings, files and failures (X1 to X3, X6, W2, D6). The proposer and evaluator receive the ComfyUI context their assignments need (D3, D4). The observer applies the anchors for bounded ratings (B4). Installation, process management, model downloads, training and destructive queue operations are not equipped.

`observe` answers the `run` questions the description declares from the request, the executor's report and the files under the output directory. It answers once per applicable subject, treats zero and false as values, gives a reason for an answer it cannot take and asks for no measurement when no question is asked (B1 to B3, B6).

## Acceptance criteria

1. Optimus's interface types accept the plugin: it satisfies `DomainPlugin` without `execute`, and the description declares agent execution and equipment for each role. Offline.
2. `observe` returns the answers the PRD describes for a readable image, a corrupt sibling, a zero value and an empty question list, with provenance. Offline, against Optimus's fixtures and local images.
7. The configured MCP connections withhold the operations outside each role's scope, checked against the server the plugin pins alone, without Optimus or ComfyUI. A role's connection leaves out the operations belonging to the other roles, such as `enqueue_workflow` and `queue` `cancel` for the builder and `create_workflow` `modify` for the executor.
8. Each retained responsibility names the capability of Optimus, the agent runtime or the upstream tools that does not already provide it (A2).
9. Every measurement the description declares has a question template in `row_kinds`, so the caller's form can offer it. The templates also include the judgment questions the PRD needs: yes or no, a bounded rating and free text (B1, B4).

The criteria keep their numbers. Criteria 3 to 6, which need a live ComfyUI and Optimus's runtime, belong to First change in ComfyUI. This feature's criteria run offline except criterion 7, which needs only the pinned MCP server.

## Scope boundaries

Description, settings and local Check belong to [domain hooks](../domain-hooks/story.md). The baseline adapter and its entry point were removed there. Registering the plugin for Optimus's discovery belongs to this feature. Building a UI export into a workflow, rendering samples, restoring a lost supplied image and holding a locked source fixed are proven in First change in ComfyUI, after Optimus's Directed change and Branching and additional runs. Optimus owns the agent runtime, limits, stop, progress and the roles' general prompts.

## Open questions

None. Optimus's plugin contract defines how plugins are discovered, how a declared tool server is configured and what the environment declaration lists.
