---
name: vary-seeds
description: Change how repeated samples differ. Use when the instruction mentions seeds, variation or repeatability.
---
Seed policies live in the controls, not in the workflow. Name the seed by its path in the workflow:

{"controls":{"randomness":[{"path":"/5/inputs/seed","policy":"random"}]},"summary":"Set the seed to vary randomly."}

| Policy | Each sample |
| --- | --- |
| fixed | same seed. ComfyUI may reuse the cached image |
| increment | start, start + 1, start + 2 |
| random | a new seed each time |

- Send only the entries that change. The others keep their policy and start.
- Change a policy only when the instruction asks for it. Never change anything listed under "Must keep".
- If a seed input is a link, use the path of the node that supplies it.
- If the instruction doesn't say which of two samplers to vary, change neither and say so in the summary.
