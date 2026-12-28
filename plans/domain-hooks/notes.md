# Domain hooks notes

Unresolved reasoning. Approved behavior lives in `spec.md`.

## Not satisfying `DomainPlugin`

`ComfyOptPlugin` implements `describe` and `check` only. It deliberately lacks `guidance` and `observe`, which Optimus's `DomainPlugin` Protocol requires in both execution modes, so it does not satisfy the Protocol and is not registered on `clo.platforms`. Equip-agents adds the hooks and decides registration when Optimus can load the plugin in agent execution.

## For the project planner

- **Environment attribution.** `COMFYUI_URL` is declared by name in Optimus's `environment` list. Its default `http://localhost:8188` and its non-secret status belong to the code that reads it, which equip-agents writes.

## Dropped from the cutover code

Derived image metrics, `sample_seed`, the cutover Check's catalog queries (K1: no live query), the project-image existence check (W2: ComfyUI reports a missing image at submission), and the `comfy-opt import` hint in the UI-export objection (V1 supersedes it). The evidence reader and `run` answers move to equip-agents, which reads the executor's report and the files it names.
