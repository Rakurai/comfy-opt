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
| Feature plan retention | At feature completion, retain `plans/<feature>/plan.md` beside the story as `docs/stories/<slug>/plan.md`, check its links from there, then remove `plans/<feature>/`. `story.md` stays. |
| Slice merge policy | Under a feature delivery request, reviewed slice PRs merge into the feature branch automatically. An explicit request to stop at slice PRs always holds. |
| Feature PR merge | Delegated to the project planner (engineer, 2026-12-16). The planner merges a feature PR into `main` when the PR records a clean independent whole-feature review of its current base and head, a green full validation result on that head, and no open spec deviations. It routes to the engineer any PR that changes `docs/intent.md`, a cross-repository contract, this primer, an override or the planner's authority. |
| Planning PR merge | Delegated to the project planner (engineer, 2026-12-16). Planning edits never go straight to `main`. The planner opens and merges PRs for agreed planning edits and routine reconciliation of already-approved facts. Authority follows the substance of the diff, not its paths: an edit that changes merge authority or a story's acceptance still needs the engineer. |
| Jira, Confluence, sprint documents | Not used; the project begins without Jira. Skills and templates that name them do not apply, and sprint planning and review are unavailable. |
| Groundwork | Not used. The repository is not generator-managed. |
| Pause label | `poc:paused` |
| Validation command sources | `Makefile`: `make check-fast` runs `ruff check .` and `mypy` (over `src` and `tests`); `make check-full` runs `pytest` (the `smoke` marker is excluded by default); `make check` runs both. `make setup` installs the project and the `.githooks/pre-commit` hook, which runs `check-fast` on every commit. CI (`.github/workflows/ci.yml`) runs `check-fast` on every PR and `check-full` on PRs into `main`. CI is advisory: the GitHub plan cannot require checks on this private repository, so merges read a green result through the API. CI installs clo from private optimus with the repository secret `OPTIMUS_READ_TOKEN`. `ruff format` is not used in this repository. |
| Validation policy | Selected (engineer, 2026-12-16). A task runs lint, types and the tests that could have broken: its own tests and the direct test importers of the modules it changed (`uv run ruff analyze graph --direction dependents`). An integrated slice runs lint, types and the union of its tasks' affected tests, widened for interactions between tasks. A change to a hub module (`errors`, `yaml_mapping`, `catalog`, `policy`) widens to the full suite. The feature PR runs the full offline suite on its head, which is CI's `full` job. At each boundary, rerun what could have broken since the last applicable result and reuse evidence otherwise. There are no fixed retry counts, and reviewers may rerun any check an investigation needs. |
| Validation environment/cost boundaries | Routine tests run offline against fakes (fake ComfyUI client, mocked LLM endpoints). Tests that need a live ComfyUI, a real VLM or hosted models carry the `smoke` marker. Agents may run smoke tests against the engineer's local ComfyUI without per-run approval, up to one run of at most 10 iterations per merge, logged on the PR. Smoke tests that call a real VLM or a hosted model still need the engineer's authorization for each run. The engineer launches ComfyUI from the sibling checkout with `make run`; agents never start it. Environment facts and unresolved items (frontier deployments, smoke-run cost ceiling) are in the roadmap's open decisions. |
| Optimus dependency access | Optimus is canonical on github.com as `Rakurai/optimus` (since 2026-12-16). The clo pin installs from GitHub at a commit SHA; development uses an editable sibling checkout. |

These branch defaults apply to new features; active work retains its actual branch names. Slice issues identify their actual feature and slice branches and planning directory. Native issue relationships are preferred; body links use the plugin's issue contract. A generic ready label is not proof of an approved breakdown or available dependency.

Credentials remain in existing credential stores and machine paths in personal settings. Personal preferences cannot override shared policy. `AGENTS.md` owns document responsibilities.
