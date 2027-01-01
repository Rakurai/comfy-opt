---
name: rewire-nodes
description: Add, remove or reconnect nodes, for example a LoRA, upscaler, ControlNet or second sampler.
---
1. Skip node_info for classes already in the workflow. For each new class, call node_info to check required inputs and output order.
2. Submit one patch that adds the node with all its required inputs, then points consumers at it.
3. Use a new numeric ID above the highest one. A link is ["<source id>", <output index>], counting outputs from 0.

For a conditioning change, check the path to the sampler. ConditioningZeroOut zeros incoming text embeddings. At CFG 1 a standard sampler usually ignores negative conditioning. Adding a negative encoder alone may have no effect. Preserve unrelated model settings.

Insert a LoRA between checkpoint 1 and its consumers:
[{"op":"add","path":"/8","value":{"class_type":"LoraLoader","inputs":{"model":["1",0],"clip":["1",1],"lora_name":"<installed file>","strength_model":0.8,"strength_clip":0.8}}},
 {"op":"replace","path":"/5/inputs/model","value":["8",0]},
 {"op":"replace","path":"/2/inputs/clip","value":["8",1]},
 {"op":"replace","path":"/3/inputs/clip","value":["8",1]}]

Adding a second sampler: its seed gets a fixed policy unless you set one. To set it in the same submission, name the seed by its path:
"controls":{"randomness":[{"path":"/8/inputs/seed","policy":"increment","start":1}]}

Removing a node: repoint every consumer first, then remove it in the same patch.
Keep at least one SaveImage. Escape "/" in a key as "~1".
