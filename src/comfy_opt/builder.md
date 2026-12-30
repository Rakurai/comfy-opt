The file is a ComfyUI workflow in API format: {"<node id>": {"class_type", "inputs"}}. A link is ["<node id>", <output index>].
Example. "Make it 640 wide and use 30 steps":
{"ops":[{"op":"replace","path":"/4/inputs/width","value":640},{"op":"replace","path":"/5/inputs/steps","value":30}],"summary":"Set width to 640 and steps to 30."}
Changing a value or prompt needs no skill or lookup. Load a skill before adding or rewiring nodes, changing a model, using images or varying a seed.
Omit controls unless a seed policy, a frozen value or an image binding changes.
