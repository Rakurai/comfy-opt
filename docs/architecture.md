# ComfyUI adapter

Loam supplies [project evidence](../../loam/docs/contracts/loam-project-and-inspection.md),
[adapter interfaces](../../loam/docs/contracts/loam-adapter.md) and the
[service](../../loam/docs/contracts/loam-service.md).
The adapter prepares formatted API graphs, captures layout and preview companions,
applies JSON Patch, validates candidates and renders fixed graphs via native ComfyUI.
Each job has its own prompt ID. Rendering never needs an agent.
The [Artokun primer](primer-comfyui-mcp.md) documents domain tools.
Trellis owns editable workspace paths and previews. A real workspace file
Trellis/ID.json uses the SaveImage prefix Trellis/ID/preview.
Managed outputs are retrieved separately into Loam's assigned run directory.

## Review and execution

Preview review copies the selected PNG once. Its stored prompt and layout
come from that same reference file. Reopening a published capture uses the
retained executable and controls, independent of later workspace edits.
Review restores the parent’s SaveImage prefix in place of preview routing.
A changed LoadImage filename can reflect staging. Check its bound material.

The adapter discovers stochastic inputs by node class and input role in
`sources.py`. A shared integer constant can vary only when its consumers are
seed inputs. An ambiguous link blocks preparation. Each LoadImage needs a
stable input binding. Missing bindings can be supplied during review.
Final validation compares the candidate with both the parent and the request
so removing a freeze does not authorize a change. Explicit seed edits require
a corresponding start value. Only the declared node classes support variation.

Artokun 1.3.0 converts UI saves to API graphs. The adapter retains its local
editable-copy writer and validation. In an offline comparison using synthetic
node definitions, Artokun reproduced the ordinary seed and links, but JavaScript
rounded 9007199254740993 to 9007199254740992 and its validator accepted strength
3 against a maximum of 1. The save tool accepts library-relative destinations.
Local writing preserves exact integers and targets the assigned workspace file.
For large seeds use API JSON or PNG prompt metadata. External canvas software
can lose precision, and the adapter cannot recover digits already lost.
Validation also needs to work without a live target and distinguish missing
resources from graph defects.
The editable copy stages each bound LoadImage file on ComfyUI before reading
node definitions, using the node- and content-specific upload names of managed
renders. A missing file, unusable binding or refused upload fails the copy
without writing it. A preview of the copy finds the staged file through the
configured `input_dir`. A frozen loader filename that differs from the upload
produces a copy warning. Publication still enforces the frozen value.

Loam assigns each change an opaque output scope. SaveImage prefixes use that
scope across runs. A new scope routes siblings independently and does not imply
independent randomness. Cached branches supply no new files. A wholly cached
draw retains submission evidence and a limitation without a completed sample.
An image output counts only if its pixels fully decode, checked off the event
loop. A truncated or non-image file is rejected by name and valid siblings,
including masks, are kept. A draw with no valid output fails.
The submitted file names the exact graph under the run's `submitted/` directory.
The record carries seed values and routing for display. Custom savers without
a literal filename prefix may not support scoped routing.

## Exact editing and sample settings

The [workflow editor](../../loam/docs/contracts/loam-adapter.md#optional-workflow-inspection)
projects supported literal fields from the project's installed node definitions.
It excludes links, frozen inputs, randomness sources, loader bindings and managed
output prefixes. If definitions are unavailable, expert JSON Patch remains
available. Apply changes through the ordinary edit and validation path.

A sample lock reads the submitted graph with exact integer values. Its
`overrides` record identifies submitted paths, policies and values for each
non-frozen randomness control, including fixed controls. Frozen sources are
resolved from the graph. Loader widgets must agree with the recorded uploads.
Missing or contradictory evidence prevents a complete lock. The caller supplies
the sample's effective input bindings separately. A lock returns new fixed
controls, leaves the original change untouched and provides no guarantee of
pixel-identical rendering.

## Live draw activity

Each draw opens ComfyUI’s native `/ws` with the same client ID as the HTTP
submission. Setup overlaps graph preparation. Submission proceeds as soon
as the graph is ready, even if the connection is still opening.
A slow handshake can miss early events. The socket's bounded receive queue
holds early frames until HTTP confirms the prompt ID. Only messages for the
assigned prompt contribute to [live progress](../../loam/docs/contracts/loam-adapter.md#optional-live-detail).
Use node class and ID, never the custom title, input data or error body.
A step updates just its current node. The next node, an execution outcome or
loss of detail clears the reading.

HTTP queue checks still account for waiting. A running queue entry or observed
start establishes execution. The WebSocket can report target completion before
history becomes available. Only history and file retrieval establish output.
If the socket drops, collection continues over HTTP. The next draw opens a new
connection. Progress callbacks run in-process and must return without blocking.
Unexpected callback or socket processing failures produce one local warning per
draw with the operation and exception type. Ordinary disconnects and connection
failures only reduce available detail.

## Agent equipment

Loam loads the bundled [builder guidance](../src/comfy_opt/builder.md), five
skills and four starting graphs. New workflow guidance is supplied directly
for new builds. The other four skills load on demand. The adapter applies delegated patches together
with changes to randomness, frozen paths and image bindings. Loam uses the
adapter's schema for these changes. A seed row copied from the parent can
change unless frozen. A new or different row in the request is binding.
The builder sees the binding rows and all frozen paths under `Must keep`.
New seeds default to fixed. Exact submissions retain their supplied controls.

The read-only MCP server exposes only `node_info` and `list_local_models`.
Each call invokes the corresponding Artokun action with a one-action allowlist.
For an exact class match, `node_info` returns just that class, including its
choices in verbose mode. Partial searches retain Artokun's suggestions.
Install Node and cache comfyui-mcp@1.3.0 before offline use. The image judge
receives labelled images without tools. A question's `parameters.reference`
is a project or external file reference resolved by Loam. A missing reference
only prevents that question from being answered.

## Rubric methods

The [catalog](../src/comfy_opt/observe.py) supplies method and output declarations
to discovery. The flat measurements list is a projection of its direct outputs.
Loam validates effective questions and computes summaries. The adapter reads
one image per output, including masks. Dimensions use stored pixels without
orientation correction. Aspect ratio is width divided by height. Luminance
uses Pillow’s 8-bit L conversion scaled to 0–1, ignoring alpha. Standard
deviation uses the population. [Sharpness](../src/comfy_opt/observe_measures.py)
retains its original definition. Each subject is decoded once and measured off
the event loop. Answers are reported in question order, and Stop is checked
between subjects.

All four visual templates share a judge request per output. Only include
questions with available references. A failed call can affect the whole
group. A missing or unusable answer affects only its own question. Retain
grouping until a controlled same-protocol comparison is reviewed.
