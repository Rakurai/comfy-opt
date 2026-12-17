# Run ComfyUI experiments on the SDK loop

## Outcome

An engineer can measure a ComfyUI workflow on its own and optimize it with the same installed adapter on the SDK-native optimus release.

## Behavior

The engineer imports a workflow, checks its scaffold and evaluates it without configuring an optimizer. Missing visual scoring leaves inspectable, unjudged output. A configured VisualAnalyst can score new and retained output. For optimization, one SDK conversation works on the tunable surface. The adapter runs ComfyUI and returns measurements, required checks and an evidence reference. Optimus owns the experiment history and run outcome.

## Acceptance criteria

1. The installed adapter supports scaffold checks and standalone evaluation, including existing file-based readers, without SDK credentials.
2. The engineer can inspect the measured baseline and one recorded experiment, with each result traceable to its own retained images.
3. Required checks reach optimus with their distinct states. An unjudged result remains unjudged.
4. The goal partition, sidecar and submission-time substitution still work. Audit records carry metadata only.
5. The current SDK interface is the sole supported path. A new installation needs no former role configuration.

## Scope boundaries

Roadmap P covers one trust tier and nonconfidential inputs. Mixed trust, export, video, new critic and skill designs, broader failure handling and changes to scoring are separate work.

## Open questions

None about the operator outcome.
