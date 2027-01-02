# comfy-opt

The ComfyUI adapter for Loam. It prepares and validates workflows, renders them on a
project's own ComfyUI instance and verifies still and movie originals. Read the
[requirements](docs/PRD.md) for intended behavior and the
[architecture](docs/architecture.md) for design and known limits.

## Prerequisites

- Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/).
- A checkout of Loam in the sibling directory `../loam`. `pyproject.toml` installs it from there.
- For rendering, a local ComfyUI installation. Trellis starts a separate instance for each project.
  For independent use configure `comfyui_url`, `input_dir` and `output_dir`.
  Point ComfyUI and the adapter at the same two existing, disjoint directories
  under the project. Paths in these two settings may be relative to the project.
  Preserve originals and reserve `Loam/managed` under the output directory for
  managed saves. See [storage and routing](docs/architecture.md#shared-storage).
- For UI conversion and [agent lookups](docs/primer-comfyui-mcp.md), Node.js with
  `comfyui-mcp@1.3.0` in the npm cache. The adapter uses offline npx.

For dynamic inputs and installed template examples, see the optional
[official MCP setup](docs/primer-comfyui-mcp.md#official-comfy-mcp).

## Starting checkpoint

Optionally set `COMFY_OPT_TXT2IMG_CHECKPOINT` in the Loam service environment
to an installed filename as listed under `checkpoints`, including its subfolder
if applicable. Use a checkpoint suitable for the txt2img template. This guides
new text-to-image requests that leave the choice open. Explicit model choices
and existing workflows take precedence. Leave it unset for free selection.

## Local development

```sh
uv sync
```

`make setup` runs the same sync and also points git hooks at `.githooks`.

Development dependencies include PyAV for type checking and movie tests.
For [native movie support](docs/architecture.md#movies), install `comfy-opt[video]` in the environment running Loam. Still workflows
remain available without PyAV. Movie workflows require compatible native
ComfyUI nodes and an H.264 decoder.

Loam discovers `comfy-opt` through the `loam.adapters` entry point in the
environment running the service. A checkout-local sync only installs into
this project's environment.

## Check

```sh
make check-fast
```

This runs Ruff and mypy with the sibling Loam checkout. Run it before merging
locally. Run the offline suite with `uv run pytest`. Pull request CI runs
Ruff alone using locked development tools without access to Loam.

Check that the
cached MCP executable resolves without starting a server.

```sh
npm exec --offline --yes --package=comfyui-mcp@1.3.0 -- sh -c 'command -v comfyui-mcp'
```

## Optional Optimus

Loam runs ComfyUI workflows without Optimus. Install Optimus separately to use its
experiment loop.
