# Coding standards

These standards govern engineering choices in comfy-opt, a Python adapter between optimus and ComfyUI. They do not decide product behavior (`docs/intent.md`), the optimus contract or module boundaries (`docs/architecture.md`), or role prompt content (`docs/agent-design.md`). Stack: Python ≥3.12, `uv`, hatchling, `src/comfy_opt/`, Pydantic v2, Typer, ruff (line length 100), mypy strict with the pydantic plugin. Rules marked *provisional* depend on code or tooling the repository does not yet contain.

## Module boundaries

Keep workflow primitives (`core/`) free of optimus imports and of any knowledge of ComfyUI transport; the adapter is thin wiring over them. Treat this as a testability boundary, not a public product surface. Only `comfy_client` may import or name the MCP server's tool and action names, pinned version and output shapes, and only it may own an event loop; everything upstream is synchronous (ADR-0008, ADR-0015). Reaching around the facade to call a tool by raw name defeats the one-file blast radius the facade exists to give.

Prefer deep modules: a caller should not have to reconstruct sequencing or domain rules that the module could hold. Before adding a helper, schema or constant, look for one that already owns the meaning. Remove a superseded path in the same change that replaces it; this repository has no compatibility consumers yet.

## Contracts with optimus

Import optimus’s current SDK adapter wire types directly. Keep rich internal data in adapter types, private evaluation details or retained files. Publish only the fields the protocol exposes to the conversation and Git history. Never redefine or extend framework wire types locally.

`RunnerOutput.artifacts` is `dict[str, str]`: encode every structured value as JSON under a stable key and decode it at the single reading site. Pass native lists or dicts and the model rejects them at runtime.

## Types and validation

Give each closed vocabulary (failure `phase`, objection `rule`, task type, seed-strategy source) one declaration that consumers import, and keep persisted and wire values stable. Validate foreign input where it enters: `goal.yaml`, `goal.trusted.yaml`, `policy.yaml`, `manifest.platform_config`, ComfyUI responses, and model output. Trust the declared shape afterward. Do not invent a missing required field or drop a malformed item to keep going; that turns a contract violation into plausible data.

Use explicit public types and discriminated unions for closed sets (`Goal` on `task_type`, `MediaAnalysisResult` per task). Give absence a contract: `None` and `""` mean different things for captured logs, so do not use sentinels. Prefer immutable values across module seams.

Scope each `type: ignore` or ruff suppression to the line that needs it and say why. Loosening strict mypy for a module, or disabling a rule globally to pass, defeats the guarantee. Third-party modules without stubs may be listed in mypy overrides, as optimus does.

## Failures

Preserve the framework’s typed halt, abort and repair outcomes. Do not catch an error just to log and continue or turn a failed ComfyUI read into an empty result. Translate transport and MCP failures into typed facade errors so the runner can record `comfy_error` with the right phase. VisualAnalyst failures after retries leave missing evidence on affected outputs (ADR-0018).

The Output transform must fail closed. If the scrubber cannot produce valid output, raise and halt rather than pass unscrubbed prose.

## Trust

Trust is structural (ADR-0013). Construct conversation inputs, repair feedback and commit data from trusted-free inputs. Resolve `{{name}}` handles only inside the assembler at submission. When unsure, treat a value as trusted. Keep selection by call identity centralized within the owning component.

## Configuration

Validate process and manifest configuration at startup through the declared Pydantic schemas, and name the missing or malformed setting. Keep operational defaults (seed replicas, timeouts, retry caps) in `platform_config` or `platform_policy`, not in call sites. Do not add placeholder successes or demo paths to ordinary behavior.

## Prompts and model calls

Treat prompts and skill Markdown as product artifacts with their owning module. Render typed inputs and derive requested fields from the response schema. Optimus owns SDK calls through policy `optimizer`. Use the adapter’s own VisualAnalyst client with the configured analyst endpoint, shared audit logging and response schema from its validating view (ADR-0018). Contain SDK types at the runtime boundary.

## Logging

Record an operation's start, failure and completion at its owning boundary, with identifiers, outcome and duration, and avoid repeating the event in several layers. Do not write prompts, model answers, goal text or resolved trusted values to operational logs. The trust audit log records metadata only; debug capture is the sole sink for content and is opt-in.

## Comments

Keep a comment or docstring only when removing it would leave a competent reader with a materially wrong conclusion the code cannot correct, such as an ordering guarantee or a ComfyUI quirk. Omit signature inventories, design history, banners, commented-out code and speculative TODOs. Prompt text and skill markdown are product content, not comments.
