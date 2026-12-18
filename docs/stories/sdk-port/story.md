# Evaluate and optimize an image workflow with Optimus

## Outcome

An operator can import a ComfyUI workflow once, evaluate it without an optimizer and start a bounded exploration on the same target. Each result can be traced to the workflow and images that produced it.

## Behavior

The operator can retain unjudged images or configure a visual analyst for scoring. Optimization needs a measured baseline. The Claude Agent SDK experimenter receives workflow guidance and feedback on proposed changes. Optimus records measurements and determines which revision to build on. The operator chooses what to keep.

## Acceptance criteria

1. Without model credentials, standalone evaluation retains readable images, status and identity. An execution failure is distinguishable from a successful unjudged run. Adding an analyst allows rescoring without rendering.
2. A finite primary score of zero is a measurement. Missing or unusable primary scores cannot anchor optimization.
3. An edit to a frozen input or an image input supplied by a binding receives actionable feedback before submission. A corrected proposal can proceed in the same conversation.
4. A repair preserves the experiment's seeds. Earlier attempts remain distinguishable and the recorded result resolves to the actual measured images after worktree removal.
5. An explicit failed or unverified constraint can exclude a measured revision from automatic use. The operator can still inspect and select it. Warnings and poor scores alone never exclude it.
6. A fresh clone shows the actual parent, workflow diff and measurements even without local media. The operator can distinguish completion, abort, refusal, interruption and halt.
7. Import identifies every editable seed input, including custom widgets, so an operator can pin a chosen seed without guessing input names.

## Scope boundaries

Image workflows only. Export and video have separate outcomes on the [roadmap](../../roadmap.md).

## Open questions

None outstanding for the approved integration.
