# Equip-agents slice plan

Domain hooks has merged (#254), so slices may start. Slice 1 is designed (#253, children #255 and #256); its red baseline is commit `9e32692` on a local design branch, to be cherry-picked onto the slice branch. Retention destination at completion: `docs/stories/equip-agents/plan.md`.

| # | Slice | Outcome | Status |
|---|---|---|---|
| 1 | Observe the run | `observe` answers the `run` questions the description declares from the request, the executor's report and the files under the output directory, once per applicable subject, with provenance and reasons for unavailable answers (B1 to B3, B6). Offline against Optimus's fixtures and local images (criterion 2). | Designed; ready to implement after re-basing the baseline onto the merged package |
| 2 | Declare and equip agent execution | The description declares agent execution and per-role equipment: skills, the MCP connection with its restriction environment, `COMFYUI_URL` re-attributed and its default carried to the reading code, and short instructions where upstream leaves a gap. The plugin satisfies `DomainPlugin` without `execute` (A1 to A4, D1 to D6, B4; criteria 1, 7 offline, 8). It registers the plugin on the entry point and moves the pin to Optimus's current `main` for the execution and equipment types. | Tentative |
| 3 | Live proof | Criteria 3 to 7 against a live ComfyUI under the smoke policy. | Tentative; blocked on Optimus's agent runtime, no stand-in |

Slices 1 and 2 are independent of Optimus's runtime. Slice 3 and the feature PR wait for it.
