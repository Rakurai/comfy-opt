# Run an imported image workflow

## Outcome

A user or external driver can evaluate an imported target and locate the resulting images without starting an optimization.

## Behavior

Optimus discovers the installed platform and checks the target. comfy-opt assembles the template and surface values, applies pins, uploads bound images and submits the workflow through the ComfyUI MCP server. The driver can follow status and read the completed manifest without parsing console text.

## Acceptance criteria

- A representative imported workflow passes scaffold validation and produces a viewable image through `clo evaluate`.
- Replaying a recorded seed submits that value unchanged. Each uploaded reference is identifiable by its slot.
- The caller can locate each output and verify its bytes. A missing output retains its slot and status. A failed execution reports its cause.
- Separate requests cannot overwrite each other's evidence. Reusing an existing run directory fails without changing its contents.
- An unreachable ComfyUI stops execution with a clear diagnostic. Standalone evaluation leaves Git history untouched.

## Scope boundaries

[Image evaluation](../evaluator-pipeline/story.md) defines replica and scoring behavior. The [roadmap](../../roadmap.md) tracks verification of optimization against a live ComfyUI.

## Open questions

Should a proposed edit to a bound image input be rejected or should the binding determine the submitted value? Resolve when implementing workflow checks.
