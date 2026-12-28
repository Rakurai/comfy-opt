# Equip-agents slice plan

Domain hooks has merged (#254), so slices may start. Slice 1 is designed (#253, children #255 and #256); its red baseline is commit `9e32692` on a local design branch, to be cherry-picked onto the slice branch. Retention destination at completion: `docs/stories/equip-agents/plan.md`.

| # | Slice | Outcome | Status |
|---|---|---|---|
| 1 | Observe the run | `observe` answers the `run` questions the description declares from the request, the executor's report and the files under the output directory, once per applicable subject, with provenance and reasons for unavailable answers (B1 to B3, B6). Offline against Optimus's fixtures and local images (criterion 2). | Merged (#253, PR #258) |
| 2 | Declare and equip agent execution | The description declares agent execution and per-role equipment: skills, the MCP connection with its restriction environment, `COMFYUI_URL` re-attributed and its default carried to the reading code, and short instructions where upstream leaves a gap. The plugin satisfies `DomainPlugin` without `execute` (A1 to A4, D1 to D6, B4; criteria 1, 7 offline, 8). It registers the plugin on the entry point and moves the pin to Optimus's current `main` for the execution and equipment types. | Merged (#259, PR #264) |
| 3 | Finish against the plugin contract | Registered on `clo.plugins`; complete MCP server configuration per connection; no `COMFYUI_URL` in `environment`; Artokun's skills read through the server; per-role allow lists checked against the pinned server; `row_kinds` for every declared measurement; `sample_count` removed; Optimus pin at `b89afe8` (criteria 1, 7, 9). | See the slice issue |

The feature no longer waits for Optimus's runtime (engineer, 28 December 2026). The live scenarios (story criteria 3 to 6) belong to First change in ComfyUI. Slice 3 is the last slice; the feature PR follows its merge and a whole-feature review.
