# ComfyUI adapter

Loam supplies [project evidence](../../loam/docs/contracts/loam-project-and-inspection.md),
[adapter interfaces](../../loam/docs/contracts/loam-adapter.md) and the
[service](../../loam/docs/contracts/loam-service.md).
The adapter prepares formatted API graphs, captures layout and preview companions,
applies JSON Patch, validates candidates and renders fixed graphs via native ComfyUI.
Each job has its own prompt ID. Rendering never needs an agent.
The [Artokun primer](primer-comfyui-mcp.md) documents domain tools.
Trellis owns editable workspace paths and previews. A real workspace file
Trellis/ID.json uses the SaveImage prefix Trellis/ID/preview.
Managed outputs are retrieved separately into Loam's assigned run directory.
