# Run an imported image workflow

## Outcome

A user or external driver can evaluate a project and locate the resulting images without starting an optimization.

## Behavior

Optimus discovers the installed platform and checks the project. comfy-opt uploads the project images the workflow names and submits the workflow through the ComfyUI MCP server. The driver can follow status and read the completed manifest without parsing console text.

## Acceptance criteria

- A representative workflow passes the scaffold check and produces a viewable image through `clo evaluate`.
- Replica 1 submits the workflow's seed unchanged. Each uploaded project image is identifiable by its node.
- The caller can locate each output and verify its bytes. A missing output retains its slot and status. A failed execution reports its cause.
- Separate requests cannot overwrite each other's evidence. Reusing an existing run directory fails without changing its contents.
- An unreachable ComfyUI stops execution with a clear diagnostic. Standalone evaluation leaves Git history untouched.

## Scope boundaries

[Image evaluation](../evaluator-pipeline/story.md) defines replica and scoring behavior. The [roadmap](../../roadmap.md) tracks verification of optimization against a live ComfyUI.

## Open questions

None.
