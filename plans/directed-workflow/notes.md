# Capability review before agreeing an interface

## Recorded structural edit

The [recorded catalog](../../tests/fixtures/node_info_pinned.json) covers selected queries on ComfyUI 0.47.0 with Artokun MCP 0.52.208. It is a snapshot, not a complete inventory. Compare the [seven-node graph](../../tests/fixtures/t2i_api_expected.json) with a hand-prepared replacement of decoder 8 by `VAEDecodeTiled`. The verbose `VAEDecode` response includes the exact tiled class.

| Observation | Consequence |
| --- | --- |
| All nine connections match recorded port types before and after. Decoder 8 consumes LATENT from 3 and VAE from 4. Its IMAGE still feeds output 9. | Report a class change even though the edges did not change. |
| Existing decomposition adds just four controls under node 8 in the miscellaneous surface. The recorded defaults are tile size 512, overlap 64, temporal size 64 and temporal overlap 8. | Compare controls and defaults as well as connections. The current catalog projection retains widget versus link and seed metadata but loses the port types, defaults, ranges and resource choices needed by an editor. |
| The requested checkpoint at 4 is absent from the three recorded choices. | Keep the graph reviewable and report alternatives. Block execution until a deliberate resolution. Catalog membership alone cannot demonstrate model compatibility. |

This offline check used the existing parser and decomposition with a hand-prepared graph. It proves neither SDK editing nor rendering. A tiled decoder is a structural example, not evidence of a tint effect.

## Two drivers and one domain decision

For the same decoder request, a directed client supplies the selected revision and change. A search chooses the change under its objective before editing. Both need the same capability facts, blocker and diff. A human can choose a replacement and review the revised candidate. A search can propose alternatives only within granted scope. Neither path may silently change checkpoints.

Also trace removing Texture from a three-image draft. Identify the affected slot, binding, loader, exclusive encoder, conditioning path and exposed controls. Keep shared dependencies, reconnect the remaining path, preserve tint and show the resulting two slots. Do not delete source media or mutate the historical three-slot version. This is a design case. The recorded decoder graph does not establish these node capabilities.

## Evidence gaps

The current assembler reads pins through a goal. The [SDK integration](https://github.com/Rakurai/comfy-opt/pull/135) still finalizes a manifest during evaluation. Rescoring there reconstructs replica evidence from verified files and the manifest. That reconstruction does not restore a server receipt. Preserve receipts separately from assessment inputs. A consumer must distinguish missing images, missing resources, execution faults, outstanding acknowledgement and missing measurements.

Before freezing a contract, demonstrate how Optimus retains failed baseline evidence and how a restarted operation correlates a server receipt. A lost acknowledgement can remain unresolved. Confirm a replacement candidate needs a fresh grant, and prove assessment can use retained inputs after the source checkout disappears. Agree the observable outcomes before selecting signatures.
