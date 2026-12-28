# comfy-opt

The ComfyUI plugin for Optimus equips agents to edit and render an API-format workflow. It checks local edits and measures requested properties of reported outputs.

## Local setup

Use Python 3.12 or 3.13, uv, and Node.js with npx. Place the Optimus checkout beside this repository as `../optimus`. From this directory run

```sh
uv sync
uv run clo --help
```

Start ComfyUI separately. The default URL is `http://localhost:8188`. Set `COMFYUI_URL` to use another instance. Choose `comfy-opt` when creating a project in Trellis or Optimus. The Optimus process must use the environment where the plugin is installed.

Run `make check-fast` for lint and type checks. See the [requirements](docs/PRD.md), [architecture](docs/architecture.md) and [MCP primer](docs/primer-comfyui-mcp.md).
