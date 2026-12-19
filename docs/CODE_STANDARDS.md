# Coding standards

These standards govern engineering choices in comfy-opt, a Python adapter between optimus and ComfyUI. They do not decide product behavior, the optimus contract or module boundaries.

## Module boundaries

Calling a server tool by raw name from outside the `comfy_client` facade defeats the one-file blast radius the facade exists to give.

Prefer deep modules: a caller should not have to reconstruct sequencing or domain rules that the module could hold. Before adding a helper, schema or constant, look for one that already owns the meaning. Remove a superseded path in the same change that replaces it; no consumer needs a compatibility path.

## Contracts with optimus

Import optimus's wire types; never redefine or subclass them to add fields. Richer structure lives off-wire: in `EvaluationResult.details`, in the run directory, or in adapter-internal types. A field is a wire field only when optimus routes, scores or commits on it.

`RunnerOutput.artifacts` is `dict[str, str]`: encode every structured value as JSON under a stable key and decode it at the single reading site. Pass native lists or dicts and the model rejects them at runtime.

## Types and validation

Give each closed vocabulary (failure `phase`, scaffold-finding `rule`, task type) one declaration that consumers import, and keep persisted and wire values stable. Validate foreign input where it enters: `goal.yaml`, `policy.yaml`, `manifest.platform_config`, ComfyUI responses, and model output. Trust the declared shape afterward. Do not invent a missing required field or drop a malformed item to keep going; that turns a contract violation into plausible data.

Use explicit public types, and discriminated unions for closed sets. Give absence a contract: `None` and `""` mean different things for captured logs, so do not use sentinels. Prefer immutable values across module seams.

Scope each `type: ignore` or ruff suppression to the line that needs it and say why. Loosening strict mypy for a module, or disabling a rule globally to pass, defeats the guarantee.

## Failures

Distinguish two failure classes by what is broken, not by convenience. A broken environment (unreachable ComfyUI, MCP server down) is transient: raise, so the chain halts visibly. A fault in the iteration's own result (graph rejected, runtime error, undecodable output) is evidence: record it with its `phase` and route it to the failure path. Do not catch an error just to log and continue, and do not turn a failed ComfyUI read into an empty result. Translate transport and MCP errors into the facade's typed errors so the runner can record `comfy_error` with the right `phase`. One exception holds: a visual analyst that fails after its retries is recorded as missing evidence on the affected outputs instead of halting.

## Configuration

Validate process and manifest configuration at startup through the declared Pydantic schemas, and name the missing or malformed setting. Keep operator-tunable defaults (seed replicas, timeouts) in `platform_config` or `platform_policy`, and name any other constant once at module level, not in call sites. Do not add placeholder successes or demo paths to ordinary behavior.

## Prompts and model calls

Treat prompts and skill markdown as product artifacts that live under `comfy_opt/skills/`. Render them with typed inputs and derive requested output fields from the schema that validates the response. The visual analyst calls its endpoint through comfy-opt's own client and derives its response schema from the view that validates it. Optimus owns the builder conversation; use the adapter hooks for guidance and objections.

## Logging

Record an operation's start, failure and completion at its owning boundary, with identifiers, outcome and duration, and avoid repeating the event in several layers. Do not write prompts, model answers or goal text to operational logs.

## Comments

Keep a comment or docstring only when removing it would leave a competent reader with a materially wrong conclusion the code cannot correct, such as an ordering guarantee or a ComfyUI quirk. Omit signature inventories, design history, banners, commented-out code and speculative TODOs. Prompt text and skill markdown are product content, not comments.
