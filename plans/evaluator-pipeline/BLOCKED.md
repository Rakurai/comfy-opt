# Slice 3 awaits a consumer migration decision

[PR #96](https://github.com/Rakurai/comfy-opt/pull/96) passed review and fast CI at `ae3ea28`. All five child tasks are complete. Standards approval landed in `f0193d5`. [Live evaluation #95 passed](https://github.com/Rakurai/comfy-opt/pull/96#issuecomment-7793844445) on 2026-12-17 UTC. Its one authorization is consumed. Do not run it again.

The [compatibility finding on #90](https://github.com/Rakurai/comfy-opt/issues/90#issuecomment-7793802886) supersedes the assumption that current callers are unchanged. A reader that accepts only the stub evaluator rejects the pipeline result, including the no-endpoint path. Keep the acknowledged contract change with the lead. Recommend a reader-first migration that preserves historical results and explicitly distinguishes unjudged output from real scores. No consumer-specific logic belongs here.

Resume after agreement on the transition and merge order. Verify PR head, actual feature tip, combined result and checks. No changes to the earlier acceptance criteria are authorized. Then continue the approved delivery plan. The primer's private setup wording still needs separate owner review.
