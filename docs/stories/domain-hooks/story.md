# Domain hooks

## Outcome

The first slice completes this feature. Optimus can use comfy-opt’s domain description and settings to describe a ComfyUI project, and the builder can correct a candidate from a single round of local Check objections.

## Behavior

The description identifies the API workflow and editable surface, optional project images and UI export, environment, sampling capabilities, settings, controls and available questions. The declarations follow the [Optimus plugin contract](https://github.com/Rakurai/optimus/blob/main/docs/plugin-contract.md) for agent execution. The settings schema supplies types, defaults and bounds and identifies invalid fields.

Check compares frozen inputs with the parent workflow, checks referenced project images under `input/` and identifies unreadable workflows and UI exports in place of `workflow.json`. It reports all local objections together with useful values and corrections.

## Acceptance criteria

1. Exercising the description directly with Optimus’s current interface types shows the workflow surface, both optional inputs, environment and applicable form declarations. A project can start from a description alone.
2. The settings schema describes frozen inputs and supported bounds. An invalid value or unknown key yields a correction naming the field.
3. A changed frozen input and a missing project image produce both objections in one round. The builder can identify the file, node, key and correction where applicable.
4. An unreadable workflow gives its cause. A UI export in the artifact position prompts the operator to supply it as an input to a change. A valid first workflow needs no parent workflow.
5. The description and Check work offline against local project examples using Optimus’s published types.

## Scope boundaries

This feature covers description, settings and local Check. Agent equipment, rendering, integration with the running CLI and observation are separate work. Later measurement work uses the executor’s report and the output files it names.
