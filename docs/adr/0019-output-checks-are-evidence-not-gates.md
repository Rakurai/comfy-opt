# Output checks are evidence, not gates

Status: superseded in part. The second paragraph of Decision is replaced: checks travel as the evaluation result's constraints, and the evidence reference is its own field.

## Context

ADR-0006 rejects quality-threshold hard gates and treats forbidden-element and required-element presence as signals inside the evaluation. An operator who needs to know whether a batch showed every required element and none of the forbidden ones had no direct answer. Optimus's SDK-native loop publishes an evaluation result with named constraints that read `passed`, `failed` or `unverified`, so the question can be answered in a shape the loop understands.

## Decision

Each required and forbidden element yields an output check, per output and in aggregate over the batch. A check comes from the analyst's categorical detection of the element, so no numeric threshold is introduced. A failed check changes no score, comparability or run state, and an `unverified` check is a first-class status: it says the evidence to decide is missing, with a reason, rather than passing or failing by default. An aggregate is `failed` when any output failed, else `unverified` when any was unverified, else `passed`, so a partial batch never reads `passed`.

On the pinned optimus contract, which has no constraint or evidence-reference fields, the counts of failed and unverified checks travel as numbers in the aggregate metrics and the constraints travel in the result's details. The SDK-loop port moves them onto the result's own fields.

## Rationale

- A categorical verdict on a named element is not a quality threshold, so the objections in ADR-0006 do not apply: nothing drifts between runs, and no gradient is discarded since the scores are unchanged.
- Reporting `unverified` separately keeps an unjudged output from being mistaken for a clean one.

## Consequences

- ADR-0006's consequences gain output checks as the sanctioned way to expose forbidden-element and required-element outcomes. Its rejection of hard gates and its comparability rule stand.
- `docs/model.md` owns the check names, statuses, reasons, aggregation and the mapping into the result.
