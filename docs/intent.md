# Project intent

comfy-opt gives Optimus the ComfyUI knowledge to create, change and run image workflows. A practitioner can direct one change at a time or delegate a bounded search. They can inspect what actually changed and which inputs produced an image, then decide what to keep.

## What a practitioner can ask for

Start with an empty project, an imported UI workflow or a recorded version. Prepare a graph with named inputs and adjustable controls before images are available. Preserve the original on import. Let the operator inspect dependencies, supply or replace images, adjust a control, change the graph or simply render again. Export an explicitly chosen version as an editable UI workflow.

A request such as “remove Texture but keep the tint” can affect connections, controls and image bindings together. Show the actual changes, missing resources and any decisions still needed before rendering. Protect pinned values and frozen inputs. A repair that changes what the operator approved needs fresh review.

Every operation available to autonomous search must also be independently usable by a human-directed client under the same domain constraints and authorization boundaries. Directed creation, edits and reruns work without a search objective, scoring fields, a visual analyst or a prior measurement. A successful render remains useful if assessment is absent or fails.

## When measurement helps

A practitioner can request measurements later against chosen criteria, compare judgments and keep the original evidence. A goal can weight visual axes and specify required, optional and forbidden elements. A search can use several seeds, median scores and visible variation to decide what to try next. A low score is a measurement. Explicit constraints can affect automatic selection. The operator can still inspect and choose a result.

## Boundaries

Optimus coordinates the editor, enforces scope and budget, records history and publishes approved results. The client conveys the operator's decision. comfy-opt supplies domain operations and evidence. It never ranks candidates for publication, writes Main or runs a second search loop.

Actual rendering requires an operator-provided ComfyUI installation reached through the Artokun MCP server. Visual assessment needs a compatible vision endpoint. Video, population search, tournaments, model compatibility solving and score threshold gates are outside this image milestone. Preserve existing projects and their history when preparing a new version.

See the [roadmap](roadmap.md) for what works today and what is planned.
