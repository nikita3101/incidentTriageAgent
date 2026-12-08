---
id: RB-01
title: Roll back a bad service release
cause: bad_deploy
---

# Roll back a bad service release

## When to use
Error rate or latency rose within minutes of a deploy of the affected service, and the previous version was healthy.

## Symptoms
- Spike in 5xx or new exception types starting at the deploy timestamp.
- Only the deployed service is failing at first; callers show errors later.
- Rollback candidate exists (previous build ran cleanly).

## Diagnosis
1. Compare the deploy time in the change log with the first error time.
2. Look for new exception types or stack frames that the previous build never logged.
3. Confirm the previous version had no such errors.

## Mitigation
1. Roll back to the last known-good build.
2. Freeze further deploys to the service until the cause is understood.
3. Keep the failing build and its logs for analysis.

## Verify
Error rate returns to baseline within 10 minutes of the rollback.

## Escalate
Use get_service_owner for the service where the root cause sits.
