# SDK port implementation agreement

Approved scope from [roadmap P](../../docs/roadmap.md) and the [story](../../docs/stories/sdk-port/story.md). Branch `feature/sdk-port/main` starts at `main` commit `52f04ceb695eaed1db81a948b824e61341737dbc`. The [slice plan](plan.md) stays here until completion and then moves to `docs/stories/sdk-port/plan.md`.

## Supported installation

Pin clo to [f7dcb8c76754a15cf2e920c0ed8e7ee23804b328](https://github.com/Rakurai/optimus/blob/f7dcb8c76754a15cf2e920c0ed8e7ee23804b328/docs/architecture.md#adapters). Exercise the installed `clo.platforms` entry named `comfy-opt` in an isolated engine environment on Python 3.12 or 3.13. Check hook behavior through the actual loader. Remove retired role interfaces, fixtures, configuration and current instructions. No compatibility branch, shim or previous pin. Preserve historical records. Design for the Claude Agent SDK as the sole optimizer. Each retained behavior, test and active instruction must serve a current ComfyUI requirement or SDK call. Remove translators, compatibility wrappers and renamed recreations of retired mechanisms. Keep platform integration direct. Coordinate any replacement pin with the upstream cleanup before integration.

## Standalone evaluation

Exercise import, scaffold check and `clo evaluate -d <target> -o json` with the installed commands. Honor `COMFYUI_URL` and `COMFY_OPT_RUN_ID`. With just absolute `platform_config.output_root`, retain four replicas for an unpinned seed and one effective replica when all conventional seeds are pinned and nothing else draws without SDK or VisualAnalyst credentials. Also cover one explicit replica. Keep `<output_root>/evaluations/<provided-id>/status.json`, `manifest.json`, the supplied run identity, relative images and matching digests. Preserve existing scored, unjudged, failure, collision and retained-output rescore behavior. Consumers read files. Optimize exit classifications do not govern this command.

## Configuration and trust

Optimus owns the SDK conversation, its credential checks and its turn audit through policy `optimizer`. `platform_config.analyst` supplies the adapter-owned VisualAnalyst endpoint, model and credential variable in one place for scoring and rescoring. Reject obsolete role maps. Require a scored baseline for optimization. Explain the configuration change and diagnose missing scoring prerequisites before starting a judged chain. Keep standalone scoring optional. Preserve content-free adapter call audits with identity, endpoint, tier and outcome.

Exercise partitioning, ignored sidecar lookup from linked worktrees and substitution only at submission. Keep resolved values out of arguments, conversation inputs, failure descriptions, commits, logs and retained reports. Use only nonconfidential inputs. Verify safe repair feedback since the framework releases the description verbatim.

## Optimization

Verify the real SDK loop with a scripted conversation and fake ComfyUI and VisualAnalyst. Cover a clean imported Git target, the measured baseline, one changed surface configuration and the resulting Git history. Preserve the framework's policy snapshot and dirty-surface protections. Support linked worktrees, ignored output and repeated execution after a repair without losing evidence or accepting unrelated collisions.

Retain reports under `clo/output/<run>/<leaf>/` in the original project after worktree teardown. Each manifest identifies its own leaf (`baseline` or `exp-NNN`) and relative images with digests. Compare committed metrics, native constraints and evidence reference with retained evidence. Preserve the distinction between failed, unverified and satisfied required checks. Remove numeric check-count substitutes. Keep private details outside the conversation and commits. Optimus decides feasibility, repair and continuation.

Exercise missing credentials, non-comparable output and an unscored baseline. Document [optimize outcomes](https://github.com/Rakurai/optimus/blob/f7dcb8c76754a15cf2e920c0ed8e7ee23804b328/docs/architecture.md#cli-run-outcomes) including completed versus aborted at exit zero, refusal, typed halt and interrupt. Never report an abort as success.

## Evidence for acceptance

Use offline fakes and the repository's focused checks during delivery, then the full offline suite and applicable CI on the integrated head. Before integration repeat the live standalone and scaffold checks from #46 and #55 and demonstrate one live optimize iteration on the port. Live evidence requires separate engineer authorization and an engineer-started ComfyUI. Record the exact revision and distinguish live results from rehearsals.
