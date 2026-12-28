# Domain hooks

## Outcome

The first slice completes this feature. Optimus can use comfy-opt’s domain description and settings to describe a ComfyUI project, and the builder can correct a candidate from a single round of local Check objections.

## Behavior

The description identifies the API workflow and editable surface, optional supplied images and UI export, environment, sampling capabilities, settings, controls and available questions. The declarations follow the [Optimus plugin contract](https://github.com/Rakurai/optimus/blob/main/docs/plugin-contract.md) for agent execution. The settings schema supplies types, defaults and bounds and identifies invalid fields.

Check compares frozen inputs with the basis of the change, including a starting API workflow when present. It identifies unreadable workflows and UI exports in place of `workflow.json`. It reports all local objections together with useful values and corrections.

## Acceptance criteria

1. The description exposes the API workflow surface, environment and form declarations through Optimus’s current types. Both inputs are optional. `images` accepts multiple files as an ordered list without a destination. `ui_export` accepts one JSON file with a destination naming the file itself, such as `ui-export/workflow.json`.
2. The settings schema describes frozen inputs and supported bounds. An invalid value or unknown key yields a correction naming the field.
3. A change to two frozen inputs in a starting workflow produces both objections in one round. Each names the file, node, input, value and correction where applicable.
4. An unreadable workflow gives its cause. A UI export in the artifact position prompts the operator to supply it as an input to the first change. A valid first workflow needs no parent workflow.
5. The description and Check work offline using Optimus’s published types. A loader can name an image in ComfyUI without a local copy. ComfyUI reports missing images at submission.
6. The baseline adapter, its dedicated import CLI, conversion code, scaffold probe and their tests are removed, along with the entry point that loads the adapter. The package type-checks and the described tests run at the current Optimus pin.

## Scope boundaries

This feature covers description, settings and local Check. Agent equipment, rendering, integration with the running CLI and observation are separate work. The removed baseline has no replacement here: loading and registering the new plugin belong to the next feature. Later measurement work uses the executor’s report and the output files it names.
