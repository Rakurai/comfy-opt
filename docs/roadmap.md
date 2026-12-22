# Roadmap

As of 22 December 2026. The [product requirements](PRD.md) are merged and describe where comfy-opt is going: the Optimus domain plugin for ComfyUI image workflows. The code still implements the earlier adapter and the documents that describe the code say so. The route below replaces the earlier order of caller needs, which Optimus's operations now cover.

## Route

The port is one coordinated cutover. There is no period of dual support, and no earlier record, layout or adapter format is read. The cutover is a single feature, [the plugin cutover](#the-plugin-cutover), whose slices are planned when it starts.

Optimus's [product requirements](https://github.com/Rakurai/optimus/blob/main/docs/PRD.md), [caller contract](https://github.com/Rakurai/optimus/blob/main/docs/caller-contract.md) and [plugin contract](https://github.com/Rakurai/optimus/blob/main/docs/plugin-contract.md) are merged and outrank the PRD. Optimus's next feature builds the plugin interface and `clo run`. That feature and the comfy-opt port are on the critical path of Optimus's first live comparison of its independent roles against the current baseline (E1). The comparison's baseline arm is the current comfy-opt at the current Optimus pin, and its new arm is the ported comfy-opt.

The Optimus pin stays where it is on `main` until the cutover merges. The pin moves only on the cutover feature's branch, to an Optimus commit that carries the plugin interface. A change on Optimus's `main` that the old adapter does not need is not a reason to bump it.

## The plugin cutover

Outcome: Optimus's `clo change`, `clo optimize` and `clo run` work on a ComfyUI project through a comfy-opt plugin that meets the PRD. The four caller needs of 21 December arrive as part of it: a sample count per request (X3), more samples for a recorded revision (X4, `clo run --at --count`), objectives as rubric summaries and target conditions that Optimus owns, and a machine-readable schema for forms (W3, H1).

Not started. The feature needs a story, which the next planning invocation writes, and it waits on Optimus for one finding before implementation can run end to end: Optimus `main` carries the plugin interface types and `clo run`. Planning does not wait. Until then the work that needs no Optimus code can be specified against the contract and its fixtures.

The smallest capability worth building first is a plugin that describes the domain, validates a candidate and executes one sample against a live ComfyUI, so that `clo run` returns a typed execution result with evidence references. It unlocks everything else: observation, the observer, sampling controls and the guidance all attach to a running plugin, and Optimus's own `clo run` work needs a real plugin to test against.

What the cutover replaces, from the PRD: the rubric replaces `goal.yaml`, the blend and the output checks, Optimus's summaries replace comfy-opt's aggregation and instability reading, and `clo run` replaces `clo evaluate`. `evaluator.py`, the goal and output-check modules and the `has_comparable_output` notion retire. The runner, facade, importer, Check logic and objective measures survive. The tests that track retired behavior go with it.

When the cutover completes it also rewrites `architecture.md`, `model.md`, `operator-proof.md`, the README and the coding and testing standards that name the retired contract, and moves the builder and observer guidance in `src/comfy_opt/skills/` to the PRD's wording.

## Contract handoffs

These are the points where the cutover depends on, or must agree with, Optimus. Each is recorded here so the feature planner raises it on the right issue.

| Handoff | Direction | What is needed | Resolves when |
|---|---|---|---|
| Cancel | comfy-opt, for the facade | `cancel` interrupts the ComfyUI job of an abandoned execution, so the facade's action allowlist needs a queue-interrupt action. The primer lists the `queue` tool's actions as `list`, `status`, `clear` and `edit`, so whether the pinned server offers an interrupt is unverified. | A spike or the first slice that touches the facade confirms the action or finds none, and the PRD's H15 is kept or dropped |
| Default sample count | Optimus | The default count moves out of comfy-opt's policy into Optimus's policy file, as the contract's settings ownership table assigns. comfy-opt stops declaring one. | The cutover removes the plugin-side default after Optimus publishes its own |
| Cancel overlap | comfy-opt | A repair's `execute` can start while an abandoned call is still stopping. The plugin serializes its submissions to ComfyUI itself (X7). | Covered by the cutover's execute slice |
| Project setup | Optimus | The contract has no hook for `clo start` to ask a plugin for a starting project, and Optimus keeps its setup commands open. comfy-opt keeps its scaffold probe and a starting manifest meanwhile (H0). | Optimus decides the setup commands |

## Waiting on a finding

- **Role guidance content.** The proposer, builder and evaluator guidance (D2 to D4), whether `extend_guidance` is used, and which of the role-guidance draft at `52f04ce:docs/agent-design.md` survives (PRD Q3), wait for E1. The draft is the input: only content that advises survives and the vocabularies Optimus's independent roles now own do not. The cutover ships a minimal base guidance so every role has text, and E1 shapes the rest.
- **Product limits.** Optimus sets try, repair and model-turn limits from E1's measured cost and latency. comfy-opt declares only its own execution controls.

## Open decisions

- The PRD's open questions Q1 to Q8 await the owner. The ones that could change the cutover's route are Q2 (whether the builder reads ComfyUI's own error words), Q4 (whether installed models and node classes enter the published schema) and Q6 (incremental delivery of samples and outputs).
- The cost ceiling of a live smoke run (frontier deployments and the observer endpoint).
- Ambiguous timeout diagnostics.

## Not planned

Reopen one when an operator's failure or need names it.

- **Further graph checks.** Unsupported graph constructs on a real import, video when a suitable workflow exists, and more checks as failures warrant.
- **Calibration of observer answers.** Score anchors and performance tuning, after E1 shows what the observer's answers are worth.
