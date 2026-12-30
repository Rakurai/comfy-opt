# comfy-opt

This is the ComfyUI adapter for Loam.
Read the [PRD](docs/PRD.md), [architecture](docs/architecture.md) and
[adapter contract](../loam/docs/contracts/loam-adapter.md).
Loam owns contracts 1–3 and all public evidence. Trellis owns workspaces.
Artokun provides UI conversion and read-only lookups. Reuse local validation
and installed node definitions for mechanical checks.
Use native ComfyUI for rendering, tracking, retrieval and targeted cancellation.
No model for rendering, exact edits, preparation or validation.
Trellis starts one ComfyUI per project from the operator's installation. Never download models.
Preserve immutable sources. Work only in assigned locations.
Keep credentials and private inputs out of records and commits.
Use synthetic examples and tests.
Follow [setup and checks](README.md) before local merges.
Trust sibling applications. No migrations, pushes or pull requests.

Apply the shared [code](../trellis-program/docs/CODE_STANDARDS.md),
[documentation](../trellis-program/docs/DOC_STANDARDS.md) and
[test](../trellis-program/docs/TEST_STANDARDS.md) standards.
Isolated workers use the absolute standards directory in their assignment.
