# ComfyUI plugin architecture

Optimus discovers `comfy_opt.plugin:ComfyOptPlugin` through the `clo.plugins` entry point. The plugin describes one editable artifact, `workflow.json` in ComfyUI API format. Optimus owns project history, working copies, role conversations, deadlines, stopping and run records. Trellis displays the state Optimus supplies.

## One change

1. `describe` supplies settings, input declarations, question templates, measurements and role equipment. Optimus stages a supplied UI export separately from the artifact and passes supplied image paths directly.
2. `guidance` gives each role domain instructions. The builder uses Artokun’s MCP tools for node discovery, inline conversion, uploads and graph edits. It saves the API graph as the working artifact.
3. `check` reads the candidate and compares frozen inputs to the given basis. It reports all local objections together. An empty project has no previous values to preserve.
4. The executor submits one graph per sample through the MCP server. It retrieves outputs into the directory Optimus assigns and reports each sample once through Optimus’s reporting tool. Optimus retains reported samples when work stops.
5. `observe` answers requested deterministic questions from the execution record and reported files. A missing measurement carries its own reason. Optimus assigns image judgments to the observer and computes summaries from stored answers.

## Ownership

`core/` holds workflow reading, format and frozen input definitions. `plugin/` contains the public hooks, role equipment, settings and measurement catalog. The MCP server runs via npx with role-specific tool and action lists. Model choice and credentials belong to Optimus. See the [MCP primer](primer-comfyui-mcp.md) for upstream behavior.

## Sampling and source images

Each control names a workflow input by `node_id` and `key`. For example, to vary the seed at node 3 while keeping the restoration seed at node 7 unchanged, send these controls.

```json
{
  "fixed": [{"node_id": "7", "key": "seed"}],
  "vary": [{"node_id": "3", "key": "seed"}]
}
```

`frozen` persists across edits and takes priority. `fixed` holds values across draws. An empty `vary` permits variation in randomness alone. Otherwise only the listed inputs may vary. The executor follows links to their sources and keeps shared sources fixed if a locked input depends on them.

For each supplied image the plugin prefixes its filename with a digest of the absolute source path. Both builder and executor receive the same mapping, even for files with identical names in different folders. The builder uploads each needed image once and uses the returned name in the workflow. If ComfyUI loses an upload, the executor uses the prefix to recover its source and restores the exact loader name through MCP. Source files must remain at their recorded paths.
