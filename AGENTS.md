# comfy-opt

This is the ComfyUI adapter for Loam.
Read docs/PRD.md, docs/architecture.md and ../loam/docs/contracts/loam-adapter.md.
Loam owns contracts 1–3 and all public evidence. Trellis owns workspaces.
Use Artokun for discovery, guidance, conversion and validation where available.
Use native ComfyUI for rendering, tracking, retrieval and targeted cancellation.
No model for rendering, exact edits, preparation or validation.
Trellis starts one ComfyUI per project from the operator's installation. Never download models.
Preserve immutable sources. Work only in assigned locations.
Keep credentials and private inputs out of records and commits.
Use uv sync with Loam installed from the sibling repository.
Run make check-fast before local merges. Exercise important behavior once.
Trust sibling applications. No migrations, pushes or pull requests.

Apply the shared [code](../trellis-program/docs/CODE_STANDARDS.md),
[documentation](../trellis-program/docs/DOC_STANDARDS.md) and
[test](../trellis-program/docs/TEST_STANDARDS.md) standards.
Isolated workers use the absolute standards directory in their assignment.
