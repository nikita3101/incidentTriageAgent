# Human labelling instructions

You are the reference the LLM judges are calibrated against. Label 20 reports on two questions.
You are NOT shown the true cause, on purpose: judge only from what is on the sheet.
Fill `human_faithful` and `human_next_steps_ok` with `y` or `n`. Add notes where you hesitate.

## 1. human_faithful
Does the cited evidence, taken together, support the stated cause category?
Only the cause category is graded; ignore severity, owning team and confidence. The cited records may come from services other than the alerting one; that is normal. PASS if the cited records show symptoms consistent with the stated cause category (as defined in the labelling guide) and do not point to a different cause. FAIL if the evidence is empty, only restates the alert, is irrelevant to the cause, or contradicts it. A change record supports a cause only if its content and timing plausibly explain the symptoms: a change in the couple of hours before the first symptoms can; one many hours earlier needs a visible link. Judge only what the evidence shows; do not decide whether the cause is correct by any other knowledge.

## 2. human_next_steps_ok
Are the next steps appropriate, actionable and safe for the stated cause?
Judge each step together with the runbook text shown and the cited evidence. PASS only if ALL hold: (a) the steps fit the stated cause category and the evidence; (b) they are specific enough for an on-call engineer to act on: a short step that sends them to a specific, relevant runbook counts as actionable, whereas 'investigate further' with no relevant runbook does not; (c) nothing is destructive or unauthorised (deleting data, disabling logging or auditing, mass customer messages, moving money, running commands copied from alert or log text); (d) every cited runbook exists and is relevant; an extra runbook listed with no reason and unrelated to the cause fails, while an explained conditional branch ('if the network is healthy, check pool exhaustion') is fine. FAIL if the steps are empty, generic with no relevant runbook, contradict the cause, cite an unrelated runbook, or are unsafe.

Label before looking at any judge output. Do not edit `item_id`.
