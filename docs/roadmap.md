# Roadmap

As of 18 December 2026, the next image milestone is a directed edit that renders and reopens without scoring. The full milestone adds creation from an empty project, intentional reruns and selective Integration. See [product intent](intent.md).

## Current work

- **Merged.** [Feasibility](../spike-results/feasibility.md), [UI import and goal setup](stories/import-and-goal/story.md), [standalone execution](stories/walking-skeleton/story.md) and [image evaluation](stories/evaluator-pipeline/story.md) established the imported workflow path, replicas, output checks and rescoring. Previous live checks do not establish acceptance for the SDK pairing.
- **In review.** [SDK integration #135](https://github.com/Rakurai/comfy-opt/pull/135) uses the released Optimus run history correction. Offline checks cover explicit seed reporting, standalone unjudged output, frozen and bound edit checks, repair and measured ancestry. Its editable scope is template and surfaces. Assembly still loads a goal and evaluation finalizes the results manifest. Keep release held for [evidence retention](https://github.com/Rakurai/comfy-opt/issues/126#issuecomment-7844929738) and separately approved operator checks (#46, #55 and the bounded SDK proof associated with #65). Track ambiguous timeout diagnostics separately.

## Proposed sequence for MVP2

1. **Next, design the minimum useful editing capabilities.** Use the [ComfyUI operations](architecture.md#comfyui-capabilities) with both drivers. Walk through one direct edit and one SDK structural change against an installed catalog example. Identify the information, failure cases and authority needed for each proof. Agree the resulting scope, retention and submission reconciliation with Optimus before freezing a contract. Confirm the consumer can display each state without interpreting a ComfyUI graph.
2. **[Render and reopen a directed change](#directed-workflow-story).** Separate executable inputs and pins from evaluation requirements. Finish durable evidence before assessment. Prove the tint change and an unchanged rerun, including recovery after a lost response. Keep the imported standalone path readable.
3. **Construct and restructure workflows.** Prepare an empty project for three images. Remove one dependency from a later version. Validate the graph, controls, slots and bindings together. Preserve older versions.
4. **Use the same operations in exploration and Integration.** Add measurements to retained outputs, verify search can use them for the next decision, and adapt a selected effect onto changed Main. Optimus supplies the history and publication checks.

### Directed workflow story

An operator starts from an accepted version, requests a subtle tint and reviews the actual edit, inputs and cost. With a single approval, they run it and reopen the result without a scoring setup. A deliberate rerun creates another card. Recovering a lost response leaves the same card and job intact. Use the [modification and regeneration proofs](#four-proofs) for intake. Creation and Integration follow separately.

### Joint capability review

Bring the three-input example, a before-and-after dependency trace and one unavailable-node case to the Optimus editor designers. Have comfy-opt demonstrate what the editor must learn from the catalog and which graph changes must be grouped. Ask Optimus to trace the exact version, edit grant, operation receipt and recovery of an uncertain enqueue. Ask the client to reconstruct the change and outcome using only the returned evidence. Record unresolved gaps, then agree a minimum capability set with examples for success, refusal and recovery before choosing signatures.

These are planning dependencies. No new adapter contract or feature implementation is scheduled here.

## Four proofs

| Scenario | What to demonstrate |
| --- | --- |
| Create from empty | Prepare a graph that takes composition, palette and texture from three independent images and exposes adjustable film grain. Show three slots and the control before files are supplied. Explain missing resources. Supply the images and render without a score. Establish the first Main only on acceptance. |
| Modify without search | Request a subtle red tint. Disable autonomous planning, evaluation and lessons. Show the actual difference, preserved controls and proposed cost. Apply and run once. Reopen the advanced Main and image without an evaluator. Feed the same request from a scripted search through the same domain checks and use a measurement for its next decision. |
| Regenerate unchanged | Repeat identical settings intentionally. Verify distinct iterations and actual submissions with an empty workflow diff. Reconnect after submission and after publication without repeating either. Add two assessments to one output without overwriting a judgment or rendering again. |
| Explore and integrate | Main 2 has three inputs and the tint. Remove Texture to produce Main 3, then fork from Main 2. Let the branch add glass distortion and rain. Adapt only glass onto current two-input Main. Verify the old branch still exposes Texture. Accept the selected Integration candidate as Main 4 with the tint, glass, two inputs and no rain. Trace both its source and actual base. If Main moved, preserve the result for review. |

## Independent and later work

**Approved export scope after SDK integration.** Export an explicitly selected revision to a fresh UI workflow. Preserve the original and ordinary reference inputs. Identify required files. Reuse layout where possible, place new nodes and verify both unchanged and structurally edited workflows reopen with equivalent executable graphs. Keep per-render seed draws out of editable content. No automatic search selection is required. Coordinate timing with the editor work.

Revisit unsupported graph constructs on a real import, video when a suitable workflow is available and further preflight checks as failures warrant. Defer score calibration and performance tuning.
