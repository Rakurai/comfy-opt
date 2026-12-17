# Current handoff after #96

The feature planner owns delivery through #97 and retained-output rescoring. Use plan.md and BLOCKED.md for the current scope and release gate. The original session and its slice 3 assignments below are historical.

# Supervisor handoff: evaluator-pipeline (comfy-opt feature 5)

Written 2026-12-17 ~02:20Z by the claude.ai feature planner, handing supervision to a Bedrock session because the lead (Jason) is near his account limit. You are the feature planner and supervisor. Deliver the feature end to end under `/poc:deliver-feature` and the repository primer (`docs/agents/workflow.md`). Read `CLAUDE.md`, the primer, `plans/evaluator-pipeline/spec.md`, `plan.md` and this file first. Delete this file and `BLOCKED.md` at feature completion.

## Human gates: stop rule

At any step that needs Jason (an approval, a live run, a standards edit, a cross-repo contract change, a decision that changes approved behavior), stop. Write the question, its context and your recommendation to `plans/evaluator-pipeline/BLOCKED.md` in the feature worktree, commit and push it on the feature branch, and exit. Do not wait or poll. Continue independent work first if any exists, then exit.

## Where things stand

- Worktrees, under `/Users/QTE2333/repos/comfy-opt/.claude/worktrees/`:
  - `feature-evaluator-pipeline` holds the feature branch `feature/evaluator-pipeline/main`.
  - `slice-90` holds slice 3 (`feature/evaluator-pipeline/slice-90`).
  - `task-91` holds the worker branch `feature/evaluator-pipeline/task-91`.
- Spec approved by the lead on 2026-12-16. Decisions are in `spec.md`; the slice route is in `plan.md`.
- **Slice 1** (seed replicas): merged, #76, PR #84.
- **Slice 2** (objective metrics, evaluator identity, missing evidence): merged, #85, PR #89 (`970b654`).
- **Slice 3** (vision analyst): issue #90, design revision 1 ready (handoff https://github.com/Rakurai/comfy-opt/issues/90#issuecomment-7792597744). Children:
  - #91 to #94 were dispatched at about 02:05Z to one external worker (Bedrock launcher, per `~/.claude/CLAUDE.md`), base `d952719`, worktree `task-91`. Its stdout is `task-91/.scratch/worker-brief/out.txt`; parse only the last line.
    - First check the child comments: `Submitted:` or `Blocked:` on #91 to #94.
    - If the worker exited without submitting, or is no longer running (`ps aux | grep claude-bedrock`), reconcile its branch and relaunch with the same brief, `task-91/.scratch/worker-brief/brief.md`.
    - Then integrate into `slice-90`, run the checks, and get an independent `poc:slice-reviewer`.
  - #95 is the live run and belongs to the supervisor: a `smoke` test running `clo evaluate` against Jason's ComfyUI and the LM Studio analyst. Jason authorized exactly one live run. **Human gate:** Jason must start ComfyUI (`make run` in `../ComfyUI`); agents never start it. Write `BLOCKED.md` asking him to start it and confirm.
    - The other slice 3 work can be reviewed and its PR opened before the live run. Merge the slice PR only after the live run passes, or after Jason decides otherwise.
- **Slice 4** (output checks, E13/E14) and **slice 5** (re-scoring, E19) are not yet published. Publish each from the spec under the delivery delegation, after the previous slice merges.
- Then `poc:feature-completion`: whole-feature review and the feature PR into `main`. The project planner merges it under the primer's delegation.

## Pending human gates

1. **Standards edit: approved by Jason 2026-12-17 and done** (commit on the feature branch after `54dd780`; the worker and reviewer of slice 3 should now cite the standards directly). Was:
   - `docs/CODE_STANDARDS.md`, "Prompts and model calls": the visual analyst calls its endpoint through comfy-opt's own client, not optimus's `typed_call`.
   - `docs/CODE_STANDARDS.md`, "Failures": the analyst joins the proposer critic as an exception whose failure is recorded as missing evidence, not a halt.
   - `docs/TEST_STANDARDS.md`: the seam is renamed `ChatVisionAnalyst`, faked with httpx's mock transport.
   - Proposed wording is in the #90 handoff. Until Jason answers, spec E8/E10 and ADR-0018 govern; don't edit the standards. If no answer has arrived, list it in `BLOCKED.md` and in the feature PR.
2. **Live run (#95).** Needs ComfyUI started, as above.

## Other facts

- **CI:** the repositories are now public (Jason, 2026-12-17). In the next slice, drop the token requirement from `.github/actions/setup/action.yml`, the "Require optimus read access" step and the `optimus-token` input, and its caller in `.github/workflows/ci.yml`. Then CI's `fast` and `full` jobs can go green. Slices 1 and 2 merged on locally run checks because CI failed at setup. Once CI works, merge on green.
- **Optimus contract:** optimus published its SDK evaluation result on `feature/sdk-native-loop/main`, in `src/clo/models/evaluation.py`. It has constraints `{name: passed|failed|unverified}`, `evidence_ref` and `evaluator_version`. Spec E13/E14 already map onto it. The clo pin stays `3e068cc`, so constraints and evidence go into `details` until feature P. Never edit the optimus checkout. Cross-repo questions go to the coordinator through a `For the project planner:` comment on the active issue.
- **Workers:** launch through the Bedrock launcher exactly as `~/.claude/CLAUDE.md` describes. Designers and reviewers run as subagents inside your session.
- **Validation:** offline only (`uv run ruff check .`, `uv run mypy`, `uv run pytest`). A live ComfyUI or real model call needs Jason's authorization per run, except the one already authorized for #95.
- **Reporting:** put project-level findings in the feature PR, not the roadmap.
