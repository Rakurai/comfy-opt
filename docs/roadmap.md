# Roadmap

The first complete image workflow starts with a ComfyUI project, runs a bounded exploration against the user's goal and returns a chosen iteration to ComfyUI. A score measures progress. The user chooses what to keep.

## Available on main

- [Feasibility findings](../spike-results/feasibility.md) established that a local ComfyUI can serve the image path.
- [Import and goal](stories/import-and-goal/story.md) creates a reusable Git target from a UI workflow. Import validates freeze references. Enforcing freezes on proposed edits remains open.
- [Standalone execution](stories/walking-skeleton/story.md) assembles workflows, uploads bound inputs and retains images and status through the installed platform.
- [Image evaluation](stories/evaluator-pipeline/story.md) supports replicas, optional visual scoring, output checks and rescoring without another render.

Live checks covered import, scaffold, standalone evaluation and visual scoring (#39, #46, #55, #95). They establish no result for the new Optimus integration.

## Next — run with the Claude Agent SDK

[#114](https://github.com/Rakurai/comfy-opt/issues/114) is paused. The installed dependency still predates the SDK integration. Resume only after explicit handoff of a reviewed, tested Optimus commit with a stable platform contract following cleanup. Reconcile the issue and provisional tests against current main before implementation. Development can then overlap the remaining Optimus release work.

1. Preserve standalone evaluation with or without a visual analyst. Verify real plugin discovery, import, scaffold, retained media and rescoring on the installed pair.
2. Use the same target for a measured baseline and a bounded exploration. Optimus owns the SDK conversation, directed feedback, execution limits, parent selection and history. comfy-opt supplies workflow guidance, checks proposed edits including freezes, runs ComfyUI and reports measurements, constraints and evidence. Preserve the link from each result to the attempt that produced it.
3. Before merging this integration, verify the Optimus release, pin its exact commit and repeat the installed checks. Confirm a reader can recover the workflow change from Git and resolve available media. Repeat the live scaffold and standalone checks and complete one capped optimization iteration against the operator's ComfyUI through Artokun's MCP server. Obtain fresh approval for live model calls.

## Then — export a chosen iteration

Rebuild a UI workflow from the selected revision, including graph edits. Preserve the original. Use its layout as a hint and give new nodes simple placement. Reopen both an unchanged round trip and a changed graph in ComfyUI and compare their executable graphs. The user can select a different revision from the one used for automatic search.

## Later decisions

- Add video retrieval and evaluation when a real video workflow is available.
- Revisit conversion for unsupported graph constructs when an actual import needs them.
- Use observed failures to decide which additional input checks merit preflight validation. Keep scoring calibration and performance tuning outside the first image workflow.
