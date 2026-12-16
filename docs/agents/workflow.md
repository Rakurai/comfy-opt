# PoC workflow

This primer owns repository-specific choices. Setup resolves values from repository evidence and the engineer's selections. Unresolved values are not permission to guess. Executable tooling owns command flags and settings.

| Choice | Value |
| --- | --- |
| GitHub repository (`host/owner/repo`) | `github.com/Rakurai/comfy-opt` (private) |
| Default branch for feature integration | `main` |
| Issue relationships | Native. The sub-issue and dependency endpoints respond on this repository (verified read-only). Use native parent and blocker relationships; body links are the fallback only if native writes fail. |
| Feature branch convention | `feature/<slug>/main` |
| Slice branch convention | `feature/<slug>/slice-<issue-number>` |
| Feature planning directory | `plans/<feature>/` |
| Project roadmap surface | Repository Markdown: `docs/roadmap.md`. Edited in place; reviewed through PRs. |
| Feature stories | Repository Markdown: `docs/stories/<slug>/story.md` (headings Outcome, Behavior, Acceptance criteria, Scope boundaries, Open questions). Drafts live under `.scratch/<feature>/story/` until feature intake commits them on the feature branch. |
| Feature slice plan surface | Repository Markdown: `plans/<feature>/plan.md`. |
| Feature plan retention | `plans/<feature>/` is deleted at feature completion; `docs/stories/<slug>/story.md` stays. Git history is the archive; the closing PR description summarizes the final slice plan. |
| Slice merge policy | Unset. Each feature delivery request decides whether reviewed slice PRs merge into the feature branch automatically or stop for the lead. An explicit choice to stop always holds. |
| Jira, Confluence, sprint documents | Not used; the project begins without Jira. Skills and templates that name them do not apply, and sprint planning and review are unavailable. |
| Groundwork | Not used. The repository is not generator-managed. |
| Pause label | `poc:paused` (not yet created) |
| Validation command sources | Configured in `pyproject.toml`: `uv run ruff check .` (lint), `uv run mypy` (types) and `uv run pytest` (tests; the `smoke` marker is excluded by default). |
| Validation environment/cost boundaries | Routine tests run offline against fakes (fake ComfyUI client, mocked LLM endpoints). Tests that need a live ComfyUI, a real VLM or hosted models carry the `smoke` marker and run only on explicit authorization. The engineer runs live tests, against a local ComfyUI with a small image workflow and a capped iteration count; agents run only the offline suite. The engineer launches ComfyUI from the sibling checkout with `make run`; agents do not start it. Environment facts and unresolved items (frontier deployments, smoke-run cost ceiling) are in the roadmap's open decisions. |
| Optimus dependency access | Optimus is canonical on github.com as `Rakurai/optimus` (since 2026-12-16). The clo pin installs from GitHub at a commit SHA; development uses an editable sibling checkout; no hosted CI is configured. |

These branch defaults apply to new features; active work retains its actual branch names. Slice issues identify their actual feature and slice branches and planning directory. Native issue relationships are preferred; body links use the plugin's issue contract. A generic ready label is not proof of an approved breakdown or available dependency.

Credentials remain in existing credential stores and machine paths in personal settings. Personal preferences cannot override shared policy. `AGENTS.md` owns document responsibilities.
