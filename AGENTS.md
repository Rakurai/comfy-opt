# comfy-opt

This is the ComfyUI domain plugin for Optimus. Read docs/PRD.md and docs/architecture.md.
Use ../optimus/docs/plugin-contract.md and ../optimus/docs/caller-contract.md for interfaces.
The types in ../optimus/src/clo/models/ define the shared shapes.
Read docs/primer-comfyui-mcp.md for Artokun’s tool surface.
Run uv sync with the Optimus checkout beside this repository.
Use uv run clo --help to see the operations. Select comfy-opt when starting a project.
Run make check-fast before merging locally. Exercise the real path once in Trellis.
Optimus owns projects, assignments, limits, run records and summaries.
Agents operate ComfyUI only through Artokun’s MCP server. The operator starts ComfyUI.
The builder edits workflow.json. The executor reports each sample to Optimus once.
Check local workflow constraints and measure only what was requested.
Trust sibling applications. Keep errors useful and credentials out of records.
Use the SDK and upstream tools. Avoid migrations and compatibility layers.
