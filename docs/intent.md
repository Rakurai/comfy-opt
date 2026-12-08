# Project intent

comfy-opt is the optimus `PlatformAdapter` for ComfyUI workflows, plus a small `comfy-opt` CLI for workflow-shape operations (`import`, `decompose`, `export`, `skills show`). It lets optimus run a closed optimization loop on a ComfyUI image or video workflow.

Full intent, redistributed from the original PRD, lands in the next setup commit. This stub holds the agreed framing:

- **Users:** ComfyUI practitioners who want a better version of a workflow they already have, either driving the steps by hand or through an external orchestrator.
- **Outcome:** the user supplies a UI-format workflow and a goal spec and gets back an exported UI workflow that scores better, with the reasoning preserved in the chain history.
- **Boundaries:** comfy-opt is an adapter. It does not own the optimization loop, role wire schemas or commit format (optimus does), and it does not orchestrate multiple chains, supervise long runs or schedule resources. It requires a live ComfyUI and the artokun MCP server.
