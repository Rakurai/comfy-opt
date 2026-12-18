# Coding standards

These standards govern engineering choices in comfy-opt, a Python adapter between optimus and ComfyUI. They do not decide product behavior (`docs/intent.md`), the optimus contract or module boundaries (`docs/architecture.md`). Stack: Python ≥3.12, `uv`, hatchling, `src/comfy_opt/`, Pydantic v2, Typer, ruff (line length 100), mypy strict with the pydantic plugin. Rules marked *provisional* depend on code or tooling the repository does not yet contain.

## Module boundaries

Keep workflow primitives (`core/`) free of optimus imports and of any knowledge of ComfyUI transport; the adapter is thin wiring over them. Treat this as a testability boundary, not a public product surface. Only `comfy_client` may import or name the MCP server's tool and action names, pinned version and output shapes, and only it may own an event loop; everything upstream is synchronous (ADR-0008, ADR-0015). Reaching around the facade to call a tool by raw name defeats the one-file blast radius the facade exists to give.

Prefer deep modules: a caller should not have to reconstruct sequencing or domain rules that the module could hold. Before adding a helper, schema or constant, look for one that already owns the meaning. Remove a superseded path in the same change that replaces it; this repository has no compatibility consumers yet.

## Contracts with optimus

Import optimus's wire types (`RunnerOutput`, `EvaluationResult` and the role schemas); never redefine or subclass them to add fields. Richer structure comfy-opt wants lives off-wire: in `EvaluationResult.details`, in `output_dir`, or in adapter-internal types. A field is a wire field only when optimus routes, scores or commits on it.

`RunnerOutput.artifacts` is `dict[str, str]`: encode every structured value as JSON under a stable key and decode it at the single reading site. Pass native lists or dicts and the model rejects them at runtime.

## Types and validation

Give each closed vocabulary (failure `phase`, import-finding `rule`, task type, seed-strategy source) one declaration that consumers import, and keep persisted and wire values stable. Validate foreign input where it enters: `goal.yaml`, `policy.yaml`, `manifest.platform_config`, ComfyUI responses, and model output. Trust the declared shape afterward. Do not invent a missing required field or drop a malformed item to keep going; that turns a contract violation into plausible data.

Use explicit public types and discriminated unions for closed sets (`Goal` on `task_type`). Give absence a contract: `None` and `""` mean different things for captured logs, so do not use sentinels. Prefer immutable values across module seams.

Scope each `type: ignore` or ruff suppression to the line that needs it and say why. Loosening strict mypy for a module, or disabling a rule globally to pass, defeats the guarantee. Third-party modules without stubs may be listed in mypy overrides, as optimus does.

## Failures

Distinguish two failure classes by what is broken, not by convenience. A broken environment (unreachable ComfyUI, MCP server down) is transient: raise, so the chain halts visibly. A fault in the iteration's own result (graph rejected, runtime error, undecodable output) is evidence: record it with its `phase` and route it to the failure path. Do not catch an error just to log and continue, and do not turn a failed ComfyUI read into an empty result. Translate transport and MCP errors into the facade's typed errors so the runner can record `comfy_error` with the right `phase`. One documented exception holds: a visual analyst that fails after its retries is recorded as missing evidence on the affected outputs instead of halting, where ADR-0018 puts it.

## Configuration

Validate process and manifest configuration at startup through the declared Pydantic schemas, and name the missing or malformed setting. Keep operational defaults (seed replicas, timeouts, retry caps) in `platform_config` or `platform_policy`, not in call sites. Do not add placeholder successes or demo paths to ordinary behavior.

## Prompts and model calls

Treat prompts and skill markdown as product artifacts that live under `comfy_opt/skills/`. Render them with typed inputs and derive requested output fields from the schema that validates the response. The visual analyst calls its endpoint through comfy-opt's own client and derives its response schema from the view that validates it (ADR-0018). Do not add adapter-internal LLM calls through optimus's `typed_call` or role runner; the SDK-native loop retires them. Contain SDK types where the call crosses into the model runtime.

## Logging

Record an operation's start, failure and completion at its owning boundary, with identifiers, outcome and duration, and avoid repeating the event in several layers. Do not write prompts, model answers or goal text to operational logs.

## Comments

Keep a comment or docstring only when removing it would leave a competent reader with a materially wrong conclusion the code cannot correct, such as an ordering guarantee or a ComfyUI quirk. Omit signature inventories, design history, banners, commented-out code and speculative TODOs. Prompt text and skill markdown are product content, not comments.
