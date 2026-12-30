# comfy-opt · ComfyUI support

**Agreed PRD · Revised adapter responsibilities**

An operator can move between visual editing and automated experimentation with confidence that the intended workflow ran. Repeating a render should require no language model. Understanding an unfamiliar node may require judgment. Reproducing an already specified graph does not.

## Requirements

**C1 · Supply domain expertise independently.** Prefer Artokun tools and skills. Own as little custom code as possible. Installing and configuring an adapter authorizes its declared tools. Enable Loam to support ComfyUI image workflows without installing Optimus. Describe the editable artifact, inputs, configuration, available controls, sampling capabilities, measurements and question templates. Explain bounds, defaults and incompatible choices. Make installed models and node definitions discoverable with useful reasons when unavailable.

Provide focused authoring tools and domain guidance. Trellis may use Studio guidance independently. Optimus may use advice on interventions, model dependencies, sources of variation and interpretation. Neither integration should be necessary for ordinary execution. Keep project history, user navigation and search policy with their owners.

**C2 · Preserve the reviewed candidate.** Accept ordinary ComfyUI saves through reviewed conversion as well as executable workflows, workflows built from scratch and editable ComfyUI copies. Allow publication from a saved workflow or a preview containing sufficient evidence of the graph used to create it. Preserve the preview's actual seed values as a starting point. Distinguish what the image establishes from controls that need operator confirmation. Surface conversion warnings, unresolved links and unsupported nodes before confirmation. Never silently substitute the current canvas for an earlier preview.

Preserve the connections, inputs and settings that affect execution. Retain useful layout information for reopening when available. An editable copy remains usable across saves without changing the completed source. Keep workspace renders and managed results separate.

**C3 · Help builders edit efficiently.** Let a builder inspect the relevant nodes and connections, use templates, apply focused changes and validate the working workflow without regenerating its complete representation. Support exact parameter edits without inference. Resolve installed resources and referenced images. Keep distinct images distinguishable even with identical filenames. Recover required uploads from stable supplied inputs when possible and identify missing paths.

Check readability, graph structure, frozen values and other mechanically testable constraints. Return actionable objections together when possible. Distinguish what can be checked locally from checks requiring installed resources or a real render. Report the affected node, setting and cause. An invalid exact submission fails without creative substitution. Preserve the failure details for inspection even when the operator later submits a revised candidate. For delegated work, give Loam enough information to distinguish a correctable artifact error from an unavailable service or exhausted machine capacity.

**C4 · Describe the workflow’s execution controls.** Keep a structured description alongside the workflow identifying controllable inputs, their roles, allowed settings and variation policies. Establish it at creation, import or publication. The builder updates it when edits add, remove or rewire nodes. Freeze it with the completed change. Repeated execution follows this description without rediscovering intent.

Supply editable randomness controls and explain their settings and constraints to callers. For delegated construction the builder chooses variation within the submitted instructions and preserves explicit operator choices. A workflow with several sources may vary just one. Respect frozen inputs, shared links and fixed, randomized or incrementing controls. A name or widget alone is insufficient evidence. Explain unresolved choices during review. Record the values submitted for each sample. Auditing ComfyUI's internal execution is outside scope.

Changing the prompt, sampler, model, resolution, steps, CFG or variation policy creates another change. Output routing may vary without changing the experiment. Retain supplied image associations. General rebinding of arbitrary loader inputs between runs is deferred.

**C5 · Render mechanically.** Execute the recorded candidate on the project's own ComfyUI instance. Every project requires its own instance, with its user, input and output directories inside the project. ComfyUI lists only the workflows in its user directory, so this is what lets the operator inspect the project's workflows. Models and custom nodes stay shared. Never rely on a shared active canvas. Preserve configuration except for declared inputs, permitted stochastic variation and operational file routing. Record what was submitted, including any adapter transformations.

Return results as they become available. An image sample needs a usable assigned output. A successful submission alone does not establish a completed sample. Retain usable files and report rejected output branches or failed siblings. Distinguish a cached repeat with no new realization from a newly produced sample. Report requested and actual counts, errors, known substitutions and limitations. A scoring failure leaves the render outcome intact. Stop only the requested work. Allow a late file to remain visible without automatically counting or scoring it.

Report available progress for each assigned draw, including submission, confirmed acceptance, queueing, execution, cache use, observed node starts, node-local progress and result retrieval. Keep unrelated prompts and manual renders out of this activity. Report actual observations only. A node’s progress describes that node. Preserve normal execution, result collection and stopping when detailed progress is unavailable.

**C6 · Measure and judge.** Declare one small catalog through [Contract 2](../../loam/docs/contracts/loam-adapter.md) for the operator, Studio and the Optimus proposer. Supply concise read-only guidance for both agents. Each method states its evidence, scope, typed parameters and defaults, and maps each output to a flat question. Offer image properties (decodability, dimensions and aspect ratio), image statistics (mean luminance, luminance standard deviation and sharpness), run statistics (completed samples) and visual predicates, classifications, anchored ratings and short descriptions with optional reference images.

Return one independent typed answer or specific unavailable reason for each requested question and applicable subject. Record the actual model or measurement revision. Apply output questions to every output, including masks. Keep references separate. A missing reference affects only its question. Preserve false, zero, empty text and explicit ratings for absence. An empty rubric requires no observer. The adapter decides which computations to share and which judgments to group. Supply the relevant image, references, bounds, choices and anchors. One unreadable image must not erase valid answers about another.

The same capabilities apply to retained subjects selected later. The adapter neither chooses experimental objectives nor determines which change the operator should keep. Keep credentials out of records, reports and logs.

## Acceptance examples

- Import a saved workflow with bypassed nodes, reroutes and primitives. Preserve the intended connections and values or identify the unresolved node and input before publication.
- Make an exact one-value edit and render with no inference. Establish that the submitted graph differs from its source only as intended, including permitted draw and output settings.
- Publish an earlier preview after another generation advanced the canvas seed. Retain the selected preview as a separate reference. Lock its seed for one candidate and choose varying draws for another.
- Keep a restoration seed fixed while varying a composition seed. With a shared source that prevents this, identify the conflict and preserve the locked setting.
- Run work for two configured projects. Each uses its own resources and output location. A rejected output in one project does not conceal another successful file.
- Render a workflow with a loader and a sampler. When the target reports both, expose both starts and the sampler’s step count. Ignore an unrelated prompt. Losing node updates must not lose the assigned result or change its outcome.
- Ask a predicate alongside a comparison with a missing reference. Preserve a false answer to the predicate. Only the comparison is unavailable.
- Measure a readable image and a corrupt sibling. Preserve the first answer and explain the second. A failed visual judgment leaves both the image and the mechanical measurement available.

## Revision priorities

| [Current requirements](history/mvp-PRD.md) | Preserve | Revise |
| --- | --- | --- |
| A1–A4, H1, H9, D1–D6 | Upstream tooling, focused skills and unfamiliar-node discovery | Separate domain resources by consumer. Keep model judgment where useful and remove model-mediated rendering. |
| W1–W3, V1, K1, F3 | Executable fidelity, supplied inputs, local checks and useful diagnostics | Add workspace and preview publication. Validate the artifact being edited. Restrict automatic repair to delegated construction. |
| X1–X7, H12, F1–F2 | Requested versus realized counts, partial results and limits | Fix the variation policy at construction. Report mechanical execution evidence. Remove branch selection and iteration assumptions. |
| B1–B6, F4 | Typed answers, provenance and credential hygiene | Support new observation requests on retained subjects. Loam supplies aggregation and consumers interpret the answers. |

This revision supersedes the agent-only rendering rule in [ADR 0019](adr/0019-agents-operate-comfyui-through-mcp.md). Use the native ComfyUI API for submission, job tracking, output retrieval and targeted cancellation. This gives mechanical execution structured results and explicit job identity. Prefer Artokun for node discovery, conversion, validation and guidance.

The operator installs and maintains ComfyUI. Trellis starts and stops each project's instance. Managing models across instances, downloading models, training, video workflows and arbitrary custom-node coverage are outside this revision.
