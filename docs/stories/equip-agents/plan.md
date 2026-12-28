# Equip-agents slice plan

The feature ended after four slices. Criteria 3 to 6 of the story belong to the later feature First change in ComfyUI.

| # | Slice | Outcome | Status |
|---|---|---|---|
| 1 | Observe the run | `observe` answers the `run` questions the description declares from the request, the executor's report and the output files, once per applicable subject, with provenance and reasons for unavailable answers (B1 to B3, B6). | Merged (#253, PR #258) |
| 2 | Declare and equip agent execution | The description declares agent execution, `seeded` sampling and per-role equipment derived from recorded responsibilities, `guidance` gives each role the instructions its equipment leaves a gap for, and the plugin satisfies `DomainPlugin` without `execute` (A1 to A4, B4, D1 to D6). | Merged (#259, PR #264) |
| 3 | Finish against the plugin contract | Registered on `clo.plugins`, Optimus pin `b89afe8`, complete MCP server configuration per connection with per-role allow lists, Artokun's skills read through the server, no `COMFYUI_URL` in `environment`, `row_kinds` for every declared measurement, `sample_count` removed. The allow lists were checked against the pinned server with no ComfyUI (criteria 1, 7, 9). | Merged (#266, PR #271) |
| 4 | Keep credentials out of records | A `COMFYUI_URL` that carries credentials, or cannot be parsed, is refused by `describe` without echoing it (F4). A corrective slice from the whole-feature review. | Merged (#272, PR #274) |

An earlier plan held a live-proof slice blocked on Optimus's runtime. The engineer withdrew it on 28 December 2026 and moved its scenarios to First change in ComfyUI.
