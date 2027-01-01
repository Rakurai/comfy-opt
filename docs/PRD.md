# comfy-opt · ComfyUI support

An operator can move between visual editing and automated experimentation with confidence that the intended workflow ran. Repeating a render requires no language model.

The [architecture](architecture.md) describes how the adapter meets these requirements. [Contract 2](../../loam/docs/contracts/loam-adapter.md) controls the calls, records and outcomes the adapter shares with Loam.

## Requirements

**C1 · Supply domain expertise independently.** Installing and configuring an adapter authorizes its declared tools. Enable Loam to support ComfyUI image and short movie workflows without installing Optimus. Describe the editable artifact, inputs, configuration, available controls, sampling capabilities, measurements and question templates. Explain bounds, defaults and incompatible choices. Make current installed models and node definitions discoverable with useful reasons when unavailable. Compact node answers carry numeric bounds, literal choices and dynamic type rules where the installation supplies them. A lookup that finds nothing states what it covered and which terms were unmatched, and names the right source when one exists. It never invites a blind retry. A configured starting checkpoint can guide a compatible new text-to-image request. Confirm availability on the project server and respect requested and inherited choices.

Provide focused authoring tools and domain guidance. Studio may use node discovery and Optimus may use advice on interventions, model dependencies, sources of variation and interpretation. Ordinary execution needs neither. Loam records evidence, Trellis manages navigation and Optimus owns experimental decisions.

**C2 · Preserve the reviewed candidate.** Accept ordinary ComfyUI saves through reviewed conversion as well as executable workflows, workflows built from scratch and editable ComfyUI copies. Allow publication from a saved workflow or a preview containing sufficient evidence of the graph used to create it. Missing graph evidence blocks publication of a preview.

A preview is captured once. Its recorded graph, available layout and actual seed values come from that retained reference and remain the starting point for the candidate. Later canvas changes and workspace edits have no bearing on it. Distinguish what the image establishes from controls that need operator confirmation. Surface conversion warnings, unresolved links and unsupported nodes before confirmation. Never substitute the current canvas for an earlier preview.

Preserve the connections, inputs and settings that affect execution. Retain useful layout information for reopening when available. When asked to reopen a retained artifact, produce a fresh editable copy without overwriting the completed source or an existing copy. The copy refers to each bound original in the shared project directories. Explain conversion losses and conflicts between effective bindings and frozen values. The copy remains usable across saves. Keep workspace renders and managed results separate.

**C3 · Help builders edit efficiently.** Let a builder inspect the relevant nodes and connections, use templates, apply focused changes and validate the working workflow without regenerating its complete representation. Support exact parameter edits without inference. Resolve installed resources and referenced images. Keep distinct images distinguishable even with identical filenames. Use stable paths inside the project’s shared input and output roots. Direct callers to import outside files explicitly before binding. Identify each missing input by its binding, loader and original filename so a differently named file can fill it.

When inspecting an existing workflow, show which supplied files the loaders use and where their outputs feed the graph. Distinguish execution overrides from construction material. Report what the project catalog establishes about referenced resources and flag unknown availability. Keep the original artifact and control choices intact.

Expose editable scalar fields with their current values and applicable constraints from installed node definitions. Links, frozen inputs, randomness sources, loader bindings and managed output prefixes are excluded. When definitions are unavailable it explains why and leaves JSON Patch available. Exact edits still pass normal validation.

Check readability, graph structure, frozen values and other mechanically testable constraints. Return actionable objections together when possible. Distinguish what can be checked locally from checks requiring installed resources or a real render. Resolve dynamic match types against the connected input and propagate them to outputs. Report the affected node, setting and cause. A patch operation that cannot apply names the node's class at that point in the sequence. An invalid exact submission fails without creative substitution. Preserve the failure details for inspection even when the operator later submits a revised candidate. For delegated work, give Loam enough information to distinguish a correctable artifact error from an unavailable service or exhausted machine capacity.

**C4 · Describe the workflow's execution controls.** Keep a structured description alongside the workflow identifying controllable inputs, their roles, allowed settings and variation policies. Establish it at creation, import or publication. Reconcile it with builder edits that add, remove or rewire nodes. Freeze it with the completed change. Repeated execution follows this description without rediscovering intent.

Supply editable randomness controls and explain their settings and constraints to callers. For delegated construction the builder chooses variation within the submitted instructions and preserves explicit operator choices. A workflow with several sources may vary just one. Respect frozen inputs, shared links and fixed, randomized or incrementing controls. A name or widget alone is insufficient evidence. Explain unresolved choices during review. Record the values submitted for each sample. Auditing ComfyUI's internal execution is outside scope.

Support locking a selected sample. From the graph submitted for that sample, the workflow's effective controls and the values recorded with the sample, produce complete controls that fix every randomness source to the submitted value. Frozen paths stay frozen, and exact integer values survive. Each recorded override must agree with its control and the submitted graph, and loader widgets must agree with the recorded submitted filenames. Refuse the lock and explain any missing or contradictory evidence. The lock leaves the original change untouched and does not promise pixel-identical rendering. Callers resolve the sample's effective inputs by applying the run's overrides to the change's inputs.

Changing the prompt, sampler, model, resolution, steps, CFG or variation policy creates another change. Output routing may vary without changing the experiment. Retain supplied image associations. General rebinding of arbitrary loader inputs between runs is deferred.

**C5 · Render mechanically.** Execute the recorded candidate on the project’s own ComfyUI instance. Keep workflows, inputs and outputs isolated by project. Models and custom nodes stay shared. Never rely on a shared active canvas. Preserve configuration except for declared inputs, permitted stochastic variation and operational file routing. Record what was submitted, including any adapter transformations.

Require shared, additive storage. Route native SaveImage nodes by change and saver. Reject writers without stable managed routing. Match each fresh file to prompt history and validate it in place. Keep previews, late files and managed evidence distinct even when a later workflow reuses the same original.

Return results as they become available. An image sample needs at least one assigned image with decodable pixels. A successful submission alone does not establish a completed sample. Retain usable files and report rejected output branches or failed siblings. Distinguish a cached repeat with no new realization from a newly produced sample. Report requested and actual counts, errors, known substitutions and limitations. A scoring failure leaves the render outcome intact. Stop only the requested work. Report known late paths during bounded settlement separately, without allocating samples or scoring them.

Report available progress for each assigned draw, including submission, confirmed acceptance, queueing, execution, cache use, observed node starts, node-local progress and result retrieval. Keep unrelated prompts and manual renders out of this activity. Report actual observations only. A node's progress describes that node. Preserve normal execution, result collection and stopping when detailed progress is unavailable.

**C6 · Measure and judge.** Declare one small catalog through Contract 2 for the operator, Studio and the Optimus proposer. Supply concise read-only guidance for both agents. Each method states its evidence, scope, typed parameters and defaults, and maps each output to a flat question. Offer image properties (decodability, dimensions and aspect ratio), image statistics (mean luminance, luminance standard deviation and sharpness), run statistics (completed samples) and visual predicates, classifications, anchored ratings and short descriptions with optional reference images.

Return one independent typed answer or specific unavailable reason for each requested question and applicable subject. Record the actual model or measurement revision. Apply output questions to every output, including masks. Keep references separate. A missing reference affects only its question. Preserve false, zero, empty text and explicit ratings for absence. An empty rubric requires no observer. The adapter decides which computations to share and which judgments to group. Supply the relevant image, references, bounds, choices and anchors. One unreadable image must not erase valid answers about another.

The same capabilities apply to retained subjects selected later. The adapter neither chooses experimental objectives nor determines which change the operator should keep. Keep credentials out of records, reports and logs.

## Native movie editing

Allow a saved workflow with native LoadVideo, Video Slice and SaveVideo, exact scalar edits and original reuse. Preserve loaded file identity, seconds, strict duration and explicit MP4/H.264 choices through review, editable copy and submission. Accept short silent constant-rate H.264 MP4 up to 64 MiB, 30 seconds, 1080p and 30 fps. Constant rate tolerates only timestamp quantization of about a millisecond, never more than a small share of a frame period. Dropped or repeated frames, drift and variable rates are still refused. Native trimming may re-encode. Report unavailable decoding and unsupported profiles before execution. A soundtrack remains part of its original and blocks managed processing until preservation is supported.

For movie workflows require a fresh validated result per managed saver. Each SaveVideo needs one unambiguous movie. Keep genuine still siblings on failure, including batches. An ancillary poster never counts. Still-only completion remains unchanged. Allow bounded inspection of authorized files and one requested timestamped frame. Preserve actual presentation timestamps and keep derivatives outside managed evidence. Return explicit unavailable reasons for still methods on movies.

## Acceptance examples

- Import a saved workflow with bypassed nodes, reroutes and primitives. Preserve the intended connections and values or identify the unresolved node and input before publication.
- Make an exact one-value edit and render with no inference. Establish that the submitted graph differs from its source only as intended, including permitted draw and output settings.
- List the editable scalar fields of a workflow. Each reliable literal appears with its bounds or choices. Seeds, links, frozen inputs, loader bindings and output prefixes are absent. With no installed definitions available, the list is empty and states how to proceed.
- Publish an earlier preview after another generation advanced the canvas seed. Retain the selected preview as a separate reference. Reopen the published graph in a fresh copy and verify that later edits to the original workspace have no effect.
- Keep a restoration seed fixed while varying a composition seed. With a shared source that prevents this, identify the conflict and preserve the locked setting.
- Lock a sample from a run that varied one source and froze another. The result fixes the varied source at its submitted value, keeps the frozen path, and leaves the original change as it was. A sample whose recorded override disagrees with its graph is refused with the reason.
- Open an ended change that binds a photo. The editable copy appears at a new destination with the same original bound. A second request for the same destination is refused and the first copy is untouched.
- Run work for two configured projects. Each uses its own resources and output location. A rejected output in one project does not conceal another successful file.
- Render a workflow with a loader and a sampler. When the target reports both, expose both starts and the sampler's step count. Ignore an unrelated prompt. Losing node updates must not lose the assigned result or change its outcome.
- Ask a predicate alongside a comparison with a missing reference. Preserve a false answer to the predicate. Only the comparison is unavailable.
- Measure a readable image and a corrupt sibling. Preserve the first answer and explain the second. A failed visual judgment leaves both the image and the mechanical measurement available.

## Scope

The operator installs and maintains ComfyUI, and each project's instance runs from that installation. Managing models across instances, downloading models, training, standalone audio, temporal scoring, movie metadata publication and arbitrary custom-node coverage are outside this PRD.
