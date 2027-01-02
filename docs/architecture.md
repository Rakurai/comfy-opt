# ComfyUI adapter

Loam supplies [project evidence](../../loam/docs/contracts/loam-project-and-inspection.md),
[adapter interfaces](../../loam/docs/contracts/loam-adapter.md) and the
[service](../../loam/docs/contracts/loam-service.md).
The adapter prepares API graphs, captures layout and preview companions,
applies JSON Patch, validates candidates and renders fixed graphs via native ComfyUI.
Loam assigns work and records evidence. Trellis manages the per-project
ComfyUI process. Optimus can request work through Loam but has no role in
executing a draw.
Trellis owns editable workspace paths and previews. The adapter derives the
SaveImage or SaveVideo prefix `Trellis/ID/preview` from the assigned filename `ID.json`.
Inspection copies never supply a new change automatically.
Managed saves stay in the project output directory. Loam records their project-relative paths.

## Review and execution

Preview review reads the selected shared PNG in place. The capture snapshots
its prompt and available layout, and retains the original by reference. Reopening a published capture uses the
retained executable and controls, independent of later workspace edits.
Review restores the parent’s SaveImage or SaveVideo prefix in place of preview routing.
Review flags changed loader filenames. Two distinct paths conflict when they
claim the same logical binding, even when their bytes match. Capture also
blocks a missing file paired with a resolved file under one binding. A directory
import requires the resolved `workflow.json` to stay inside the selected directory,
including when the directory is inside the project.

Preparation reports the classes used by the executable graph that the installed
ComfyUI catalog marks with `api_node`. This is an advisory check. Unmarked
custom nodes may also access the network. An unavailable catalog defers the check.

The adapter discovers stochastic inputs by node class and input role in
`sources.py`. A shared integer constant can vary only when its consumers are
seed inputs. Fixed and varying policies target the literal, never a wire.
Freezing a JSON path covers all fields under that path. A frozen seed socket
also protects its upstream constant. An ambiguous link blocks preparation.
Each LoadImage or LoadVideo needs a
stable input binding. Review uses the prior binding for a retained loader and
its node ID otherwise. A missing input identifies that binding separately from
the filename in the example.
Final validation compares the candidate with both the parent and the request
so removing a freeze does not authorize a change. Explicit seed edits require
a corresponding start value. Only the declared node classes support variation.

[Artokun](primer-comfyui-mcp.md) converts UI saves to API graphs. The adapter retains its local
editable-copy writer and validation. In an offline comparison using synthetic
node definitions, Artokun reproduced the ordinary seed and links, but JavaScript
rounded 9007199254740993 to 9007199254740992 and its validator accepted strength
3 against a maximum of 1. The save tool accepts library-relative destinations.
Local writing preserves exact integers and targets the assigned workspace file.
Editable copies require canonical nonnegative decimal node IDs below 2^53
so browser conversion preserves the original IDs used for bindings and links.
For saves with only named widget values, the adapter passes the map to
Artokun in its supported `widgets_values` field without altering the stored canvas.
For UI saves, the adapter temporarily replaces widget integers outside the
JavaScript safe range with unique strings before conversion. It restores
those exact integers in the converted graph before review. The stored layout
keeps the original numbers. Precision already lost in a canvas before saving
cannot be recovered.
Link types compare the producing output with the consuming input. A
`COMFY_MATCHTYPE_V3` input accepts its template's allowed types and any other linked
input sharing the template must agree with it. Its output takes the concrete type of
the linked inputs that share the template. An unlinked or unresolved template stays
unknown and is not an objection. A true mismatch still names both types.
Validation also needs to work without a live target and distinguish missing
resources from graph defects. An unavailable target defers installed-resource
checks. Invalid graph structure can still be reported offline.

## Shared storage

[SharedMedia](../src/comfy_opt/shared.py) resolves both configured directories
against the current project root. Both must be present inside the project.
Trellis checks the running instance. Independent callers must ensure ComfyUI
sees the same directories. Use additive writes. Old private and external files
need explicit import before binding. Historical evidence remains readable.

Capture, editable copies and execution use native loader names. A file
in the input directory uses its relative name. A result can be reused as
`Loam/managed/example/8_00001_.png [output]`. Temporary references, escaping
paths and symlink aliases are rejected. The first path of a list supplies
the single loader. The editable copy uses the initial execution overrides
over construction inputs. A conflict with a frozen filename warns on copy
and blocks submission. The existing `submitted.uploads` map holds exact
loader values for lock checks. No transfer is involved.

Loam assigns a stable scope per change in a project. Each SaveImage or SaveVideo needs a literal
prefix. Execution replaces it with `Loam/managed/<scope>/<node token>`.
Numeric node IDs retain their spelling. Other IDs use a deterministic digest.
PreviewImage can write temporary results. Other output nodes are unsupported.
Never direct manual saves to the managed subtree or replace existing files.
Native counters and cache reuse depend on this convention.

Only the assigned prompt’s history can nominate outputs. Verify the producing
saver, output type, folder, counter filename, regular file and full pixel decode.
Exclude previously reported paths, cached branches and duplicates. A wholly
cached repeat retains submission evidence without a sample. A draw with no
usable originals otherwise fails. Report valid siblings, including masks, together
with any rejections. Sample facts map each project-relative path to its producer.
The exact submitted graph stays under the run’s `submitted/` directory.
`submitted.save_image_inputs` records upstream bindings when present.
Preparation and validation use the same traversal to warn when a bound
source has no path to any declared SaveImage or SaveVideo. This warning
leaves execution available. Wiring does not establish visual influence.

## Movies

Typed slots map a loader node and widget to a binding and media kind. Savers
declare the expected kind and minimum count per node. A shared binding must
have one kind. Legacy image controls remain readable. LoadVideo takes the
original file and retains its literal slice settings. SaveVideo requires
explicit MP4 and H.264 selections. The adapter checks nested options against
the installed schema and reconciles UI widget values with Artokun conversion.
An extra legacy codec default of `auto` can be discarded during conversion.
Contradictory selections block review.

[Movie inspection](../src/comfy_opt/movies.py) opens originals locally with
PyAV. Metadata inspection and in-memory JPEG frame extraction can handle
clips with audio. Frame results include the decoded presentation timestamp
and time base. Processing requires a silent constant-rate H.264 MP4 up to
64 MiB, 30 seconds, 1080p and 30 fps. Before submission, check decoder
availability even for generated frames and fully decode movie inputs.
Verify saved movies by decoding through the final frame. Only a completed
validation records the decoded frame count alongside the duration in sample
media facts. A metadata probe leaves the count unknown. Constant rate is
judged on the decoded timestamps. Each must lie within the tolerance of
the line through the first and last frame, and the final frame plus one period
must end within two such quanta of the stream duration, because the duration
also rounds the last packet. The tolerance is
timestamp quantization: about 1 ms or one stream tick, whichever is larger,
capped at 5% of a frame period so it stays small against gross jitter at high
rates. The end allowance has the same cap. It is never a fraction of the period alone, which would accept tens of
milliseconds at low rates. A 16 fps clip at 16,000 ticks per second can
alternate 1,008 and 992 tick steps. A dropped or repeated frame, a gradual rate change and true variable
rate exceed the tolerance. Declared average rates are not used, because they
inherit the same quantization. Two inspections
can run concurrently. Each gets 15 seconds with cooperative cancellation.
A group shares 30 seconds, 128 MiB and 1,800 frames at 1080p.

Movie inspection distinguishes an unavailable original, busy decoder, missing
decoder, cancellation, budget limits, unsupported input and corrupt media.
Frame requests carry the same issue codes. Unexpected programming faults
propagate to the caller.

A missing saver or rejected file leaves verified siblings available as
partial evidence. Sample facts include media details by project-relative
path. Still measurements and image judging are unavailable for movie samples.

## Authoring

Workflow inspection joins effective filenames supplied by the caller to
image bindings and direct consumer ports. The caller identifies overrides.
A lookup that finds nothing says what it covered. A missing node class reports
that only installed classes were searched and where files and techniques live. Guide
matching ranks by the share of terms found, ignores filler words and reports the
unmatched terms. An empty gallery result is scoped as examples only and drops
the provider's generic retry advice, keeping its other explanations such as
unmatched words. Compact node answers add
numeric bounds and match-type rules from the memoized full definition, because
the compact provider form reports only type names.
The snapshot checks literal resource choices against the same project node
definitions used for validation. A listing cannot prove a file will load.
Missing definitions leave availability unknown without hiding bindings.

For new workflows, [starting guidance](../src/comfy_opt/comfy-opt-plugin/skills/new-workflow/SKILL.md)
directs the builder to check filenames on the project server. It describes what
each starter contains: txt2img, img2img and inpaint load one checkpoint, while
upscale loads an upscale model and has no checkpoint or sampler. Model files and
sampler settings are replaceable defaults, and txt2img also has a replaceable size.
Starters come only from the assignment, and guides and gallery examples cannot
create a graph. The builder prefers a listed starter or reference that fits. Otherwise it
starts from the closest listed one and replaces its loaders and wiring by edits,
following a guide for the pattern.
Savers need no registration, only a literal prefix. A configured
[checkpoint](../README.md#starting-checkpoint) is advice for a compatible
txt2img start. Existing graphs and corrections receive no such default.
Resource checks still apply to the selected filename.

The [image input skill](../src/comfy_opt/comfy-opt-plugin/skills/image-inputs/SKILL.md)
explains how a transparency mask affects compositing. Validation can establish
that a mask is connected. Preserving original pixels requires checking the
rendered output against the original.

## Exact editing and sample settings

The [workflow editor](../../loam/docs/contracts/loam-adapter.md#optional-workflow-inspection)
projects supported literal fields from the project's installed node definitions.
It excludes links, frozen inputs, randomness sources, loader bindings and managed
output prefixes. If definitions are unavailable, expert JSON Patch remains
available. Apply changes through the ordinary edit and validation path. An operation that
cannot apply reports its index, the node's class at that point in the sequence
and whether an earlier operation in the batch changed that class.

A sample lock reads the submitted graph with exact integer values. Its
`overrides` record identifies submitted paths, policies and values for each
non-frozen randomness control, including fixed controls. Frozen sources are
resolved from the graph. Earlier submissions may record a fixed override for
a source frozen through a parent path or a linked consumer. Its value must
agree with both the fixed control and the submitted graph. Directly frozen
paths never accept overrides. Loader widgets must agree with the recorded loader values.
Missing or contradictory evidence prevents a complete lock. The caller supplies
the sample's effective input bindings separately. A lock returns new fixed
controls, leaves the original change untouched and provides no guarantee of
pixel-identical rendering.

When every source is fixed, the adapter submits at most one draw. Increment
uses the change's draw sequence across runs. Before an increment would exceed
the unsigned 64-bit range, execution reports the limitation and retains earlier
draws. Random draws can repeat a value.
Pending queue time suspends the active deadline. Each poll uses the deadline
Loam supplies after the last queue transition. Stop interrupts pending history
and queue reads. A pending submission gets the same grace period as cancellation.
If no prompt ID arrives, the attempt remains unconfirmed and is never resubmitted.
Cancellation targets only
the assigned prompt. If cancellation cannot be confirmed, the external job
may finish. Local verification has a bounded grace period. Already verified
paths stay visible as unrecorded files even if a sibling exceeds the limit.
An outstanding decoder thread can finish later without publishing its result.
No scan discovers further late writes.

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
history becomes available. Only history and file validation establish output.
If the socket drops, collection continues over HTTP. The next draw opens a new
connection. Progress callbacks run in-process and must return without blocking.
Unexpected callback or socket processing failures produce one local warning per
draw with the operation and exception type. Ordinary disconnects and connection
failures only reduce available detail.

## Agent equipment

Loam supplies [builder guidance](../src/comfy_opt/builder.md) and, for a new
workflow, [starting instructions](../src/comfy_opt/comfy-opt-plugin/skills/new-workflow/SKILL.md).
Additional skills load on demand. The adapter applies delegated patches together
with changes to randomness, frozen paths and image bindings. Loam uses the
adapter's schema for these changes. A seed row copied from the parent can
change unless frozen. A new or different row in the request is binding.
The builder sees the binding rows and all frozen paths under `Must keep`.
New seeds default to fixed. Exact submissions retain their supplied controls.

Studio and the Optimus proposer share read-only measurement guidance.
The judge receives labelled images without tools. Loam resolves a question's
`parameters.reference` separately from the output being judged.

## Rubric methods

The [catalog](../src/comfy_opt/observe.py) supplies method and output declarations
to discovery. The flat measurements list is a projection of its direct outputs.
Loam validates effective questions and computes summaries. The adapter reads
one image per output, including masks. Dimensions use stored pixels without
orientation correction. Aspect ratio is width divided by height. Luminance
uses Pillow’s 8-bit L conversion scaled to 0–1, ignoring alpha. Standard
deviation uses the population. [Sharpness](../src/comfy_opt/observe_measures.py)
is the population variance of the four-neighbour Laplacian over interior
pixels, or zero if either dimension is under three pixels. Direct measurements
share one decode per subject and run off the event loop. The adapter reports
direct answers in question order and checks Stop between subjects.

The adapter groups eligible visual questions per output. A missing reference
makes only its question unavailable. A failed call can affect the whole
group. A missing or unusable answer affects only its own question. Retain
grouping until a controlled same-protocol comparison is reviewed.

## Historical decisions

The [earlier product requirements](history/mvp-PRD.md) and
[agent-operated rendering decision](adr/0019-agents-operate-comfyui-through-mcp.md)
describe the superseded plugin design. The [current requirements](PRD.md)
govern the adapter.
