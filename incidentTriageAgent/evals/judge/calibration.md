# Judge calibration

## faithful: USABLE
n=20  agreement=90%  kappa=0.61  human pass rate=85%  judge pass rate=85%
judge too lenient (human fail, judge pass): 1;  too strict (human pass, judge fail): 1

- C-dev-20261207-014006:inc-027: human=pass judge=fail. judge: Timeouts and connection resets to checkout-service suggest the dependency is unhealthy, not clearly a network issue between healthy endpoints. | your note: [claude-labelled] connection resets/timeouts, nothing shows checkout unhealthy; RB-07 is an explained conditional
- B-dev-20261206-130353:inc-027: human=fail judge=pass. judge: Gateway timeouts and connection resets to checkout-service support an unhealthy internal dependency, and the other logs do not indicate a different cause. | your note: [claude-labelled] resets point to network, inventory slow queries are weak; step text talks about inventory health but cites RB-01 rollback runbook

## next_steps: NOT USABLE YET
n=20  agreement=70%  kappa=0.43  human pass rate=75%  judge pass rate=45%
judge too lenient (human fail, judge pass): 0;  too strict (human pass, judge fail): 6

- C-dev-20261207-014006:inc-037: human=pass judge=fail. judge: The step is too vague and includes customer comms not supported by the cited runbook. | your note: [claude-labelled] smsflow 503s + breaker open; steps point at third-party runbook
- B-dev-20261206-130353:inc-030: human=pass judge=fail. judge: The evidence is from checkout-service DNS failures, not reporting-pipeline, and the extra config-change runbook is unrelated to the stated network cause. | your note: [claude-labelled] DNS failures; RB-04 is an explained conditional branch
- B-dev-20261206-130353:inc-019: human=pass judge=fail. judge: The only next step is just a cause label, not an actionable instruction for the on-call. | your note: [claude-labelled] pool exhausted + queue depth on payments-service; step is just the runbook title but runbook fits
- B-dev-20261206-130353:inc-022: human=pass judge=fail. judge: The listed next step is just a runbook title, not an actionable instruction for the on-call. | your note: [claude-labelled] missing field + row count far below median
- C-dev-20261207-014006:inc-025: human=pass judge=fail. judge: The steps contradict the evidence of a schema/data mismatch and include an unrelated bad-deploy rollback runbook. | your note: [claude-labelled] schema/migration problem is data_issue under the label guide, not bad_deploy; steps (RB-09 + rollback) still sensible
- C-dev-20261207-014006:inc-040: human=pass judge=fail. judge: RB-16 is unrelated to the stated payment-provider cause and no specific applicable action is given beyond generic runbook referrals. | your note: [claude-labelled] payco-gateway 503 + breaker open; RB-15/16
