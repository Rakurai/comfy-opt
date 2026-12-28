# Project guidance

comfy-opt is the Optimus domain plugin for ComfyUI image workflows: each iteration that produces a workflow has one editable `workflow.json`, and comfy-opt supplies the ComfyUI expertise for the loop Optimus governs. Read `docs/PRD.md` for the intended product and `CONTEXT.md` for the vocabulary before editing docs or code. The adapter and standalone conversion CLI describe the current implementation. For the intended first change from a UI export, follow V1 in the PRD.

Read `docs/agents/workflow.md` for repository choices and validation sources. Read `docs/CODE_STANDARDS.md` and `docs/TEST_STANDARDS.md` for design, implementation, and review; read `docs/DOC_STANDARDS.md` before prose edits. Use these committed documents as the project's operative standards.

At assignment start, apply published and local-only entries in `docs/agents/overrides/accepted/` for the role, skills and standards in use. Supervisors consult `docs/agents/overrides/proposed/` for their role before dispatch.

## Document owners

- `docs/PRD.md` owns the intended product: purpose, users, requirements, contracts with Optimus. It is a target-state document, outranked by Optimus's product requirements, caller contract and plugin contract.
- `docs/architecture.md` owns the engineering structure of the code as built. Update it when the adapter is replaced.
- `docs/model.md` owns the computational semantics of the code as built (seeds, run evidence, scoring). Update it when the adapter is replaced.
- `docs/primer-comfyui-mcp.md` owns upstream facts about the `comfyui-mcp` server: the tool surface, the facade's tool mapping and verified behavior. It records no comfy-opt decisions.
- `CONTEXT.md` owns the glossary of terms. Use its canonical terms.
- `docs/operator-proof.md` owns the operator walkthrough from an empty directory to a second change.
- `docs/adr/` records consequential decisions and rationale. Operative rules live in their owning documents; superseded decisions are history.
- `plans/roadmap.html` owns the project roadmap: candidate and active features, and open decisions that span features. Its presentation assets live in `plans/roadmap-assets/` and are not rewritten for routine planning changes.
- `docs/stories/<slug>/story.md` owns the feature's outcome, behavior and acceptance criteria. It outlives the feature unless the PRD supersedes it, in which case it is retired with its plan.
- `plans/<feature>/spec.md` owns the feature's approved implementation requirements and changes to established behavior.
- `plans/<feature>/plan.md` owns the feature's route through slices and spikes. Tentative later work is planning context.
- `plans/<feature>/notes.md` and `spike-results/` hold unresolved reasoning and supporting evidence.

The slice issue selects an increment and its acceptance criteria against the feature specification and applicable repository docs. Read those owners before design or implementation. Setup placeholders identify missing decisions, not approved requirements.

## Documentation and execution

Put temporary documents in the checkout's gitignored `.scratch/<scope>/<purpose>/`. Use the feature, issue, PR or sprint as the scope and name files for their contents. Reserve a meaningfully named purpose directory exclusively (`mkdir` without `-p`); add a random suffix when it already exists or concurrent writers are expected.

Approved intent may lead code on development branches; actual implementation and verification establish progress. Completed work merged into the default branch supports its documentation claims.

Feature completion preserves only still-relevant durable meaning and removes that feature's spent `plans/<feature>/` directory; `story.md` stays. Slice completion retains the directory. Keep one home per fact and use Git history for obsolete material.

Outcomes and tests provide evidence, not authority to redefine requirements. The repository primer records branch, tracker and validation command choices. The implementor supplies workers with their assignment and applicable workflow guidance.

## Planning surfaces and authorization

This project does not use Jira, Confluence or Groundwork. The roadmap is repository HTML; feature stories and feature plans are local Markdown files; slices and issues live on GitHub. Sprint planning and review skills need Jira and Confluence and do not apply. Where a poc skill names Jira, Confluence or Groundwork, follow the choices in `docs/agents/workflow.md` instead.

When a capability change alters which coding or testing conventions apply, use `poc:standards-compilation` to reassess the affected guidance. If the skill is unavailable, return the evidence and affected standards to the engineer. Editing the standards requires engineer authorization for that correction.

Ordinary bounded maintenance may proceed under project standards and existing authorization. For active slice work, publish only what your assignment authorizes:

- A feature planner pushes planning and spike branches, including `plans/<feature>/`, but publishes no PR from a planning invocation.
- The project planner publishes agreed planning edits through a PR into `main`, never by pushing to `main`, and merges it under the primer's planning PR delegation.
- A designer publishes the in-scope task breakdown.
- An implementor pushes the slice branch and opens the slice PR into the feature branch.
- A worker pushes its task branch only when the assignment says so.

A slice PR merges into its feature branch under the lead's authorization, or under the primer's slice merge policy when the lead delegates end-to-end feature delivery. A feature PR into the default branch merges under the lead's authorization, or under the primer's feature PR delegation to the project planner.

## Sibling repositories

comfy-opt is developed alongside sibling repositories, including optimus, the `clo` optimizer it plugs into. Do not edit a sibling checkout. When an optimus contract gap or another sibling problem blocks a slice, record it right away in a `For the project planner:` comment on the active slice or spike issue and return it to your caller; the cross-repository coordinator files the sibling issue.
