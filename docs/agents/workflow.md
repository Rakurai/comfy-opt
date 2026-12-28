# PoC workflow

This primer owns repository-specific choices. Setup resolves values from repository evidence and the engineer's selections. Unresolved values are not permission to guess. Executable tooling owns command flags and settings.

| Choice | Value |
| --- | --- |
| GitHub repository (`host/owner/repo`) | `github.com/Rakurai/comfy-opt` (public) |
| Default branch for feature integration | `main` |
| Issue relationships | Native. The sub-issue and dependency endpoints respond on this repository (verified read-only). Use native parent and blocker relationships; body links are the fallback only if native writes fail. |
| Feature branch convention | `feature/<slug>/main` |
| Slice branch convention | `feature/<slug>/slice-<issue-number>` |
| Feature planning directory | `plans/<feature>/` |
| Project roadmap surface | Repository HTML: `plans/roadmap.html`, assets in `plans/roadmap-assets/` (engineer, 2026-12-28; replaces `docs/roadmap.md`). |
| Project roadmap editable source and published view | `plans/roadmap.html` is the one editable source. There is no separate hosted view. Edits reach `main` through planning PRs. |
| Feature stories | Repository Markdown: `docs/stories/<slug>/story.md` (headings Outcome, Behavior, Acceptance criteria, Scope boundaries, Open questions). Drafts live under `.scratch/<feature>/story/` until feature intake commits them on the feature branch. |
| Feature slice plan surface | Repository Markdown: `plans/<feature>/plan.md`. |
| Feature plan retention | At feature completion, retain `plans/<feature>/plan.md` beside the story as `docs/stories/<slug>/plan.md`, check its links from there, then remove `plans/<feature>/`. `story.md` stays. |
| Slice merge policy | Under a feature delivery request, reviewed slice PRs merge into the feature branch automatically. An explicit request to stop at slice PRs always holds. |
| Feature PR merge | Delegated to the project planner (engineer, 2026-12-16). The planner merges a feature PR into `main` when the PR records a clean independent whole-feature review of its current base and head, green CI and the results of the named tests on that head, and no open spec deviations. It routes to the engineer any PR that changes `docs/PRD.md`, a cross-repository contract, this primer, an override or the planner's authority. |
| Planning PR merge | Delegated to the project planner (engineer, 2026-12-16). Planning edits never go straight to `main`. The planner opens and merges PRs for agreed planning edits and routine reconciliation of already-approved facts. Authority follows the substance of the diff, not its paths: an edit that changes merge authority or a story's acceptance still needs the engineer. |
| Jira, Confluence, sprint documents | Not used; the project begins without Jira. Skills and templates that name them do not apply, and sprint planning and review are unavailable. |
| Groundwork | Not used. The repository is not generator-managed. |
| Pause label | `poc:paused` |
| Validation command sources | `Makefile`: `make check-fast` runs `ruff check .` and `mypy` (over `src` and `tests`). `make setup` installs the project and the `.githooks/pre-commit` hook, which runs it on every commit, and CI (`.github/workflows/ci.yml`) runs it on every PR. CI is advisory, so merges read a green result through the API. Tests run by name with `uv run pytest <path>::<test>` (the `smoke` marker is excluded by default). CI installs clo from optimus with the repository secret `OPTIMUS_READ_TOKEN`. `ruff format` is not used in this repository. |
| Validation policy | Selected (engineer, 2026-12-19). No full test run happens anywhere, locally or in CI, and only the engineer can ask for one. CI runs `make check-fast` and no tests, and no full run precedes a slice PR. A task runs `make check-fast` and only the tests its assignment names. A reviewer reads the code and the existing results, and runs a single test only to confirm a suspected defect. After a failure, rerun only what failed. Documentation-only changes run no tests. |
| Validation environment/cost boundaries | Routine tests run offline against fakes (fake ComfyUI client, mocked LLM endpoints). Tests that need a live ComfyUI, a real VLM or hosted models carry the `smoke` marker. Agents may run smoke tests against the engineer's local ComfyUI without per-run approval, up to one run of at most 10 iterations per merge, logged on the PR. Smoke tests that call a real VLM or a hosted model still need the engineer's authorization for each run. The engineer launches ComfyUI from the sibling checkout with `make run`; agents never start it. Reach ComfyUI at `localhost`, not `127.0.0.1`: `curl` ignores the `127.0.0.*` wildcard in the no-proxy list and fails through the proxy, while the HTTP libraries the code uses do not. Local renders fall under the standing cap above. A paid endpoint is authorized per run by the engineer. |
| Optimus dependency access | Optimus is canonical on github.com as `Rakurai/optimus` (since 2026-12-16). The clo pin installs from GitHub at a commit SHA; development uses an editable sibling checkout. Bump the pin when Optimus main carries a change comfy-opt needs, such as a fix a fresh install must have; do not track main otherwise (engineer, 2026-12-19). |

These branch defaults apply to new features; active work retains its actual branch names. Slice issues identify their actual feature and slice branches and planning directory. Native issue relationships are preferred; body links use the plugin's issue contract. A generic ready label is not proof of an approved breakdown or available dependency.

Credentials remain in existing credential stores and machine paths in personal settings. Personal preferences cannot override shared policy. `AGENTS.md` owns document responsibilities.
