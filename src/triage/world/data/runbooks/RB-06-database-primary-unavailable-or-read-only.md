---
id: RB-06
title: Database primary unavailable or read-only
cause: dependency_failure
---

# Database primary unavailable or read-only

## When to use
Writes fail while reads may still work, or connections to the primary database are refused.

## Symptoms
- Errors such as read-only transaction or connection refused to the primary.
- Replication lag or a recent failover event.
- Several services using the same database fail together.

## Diagnosis
1. Check database health, replication state and failover events.
2. Confirm the failure is at the database and not in the caller's pool.

## Mitigation
1. Promote a replica or complete the failover.
2. Stop retry storms from writers while the primary is down.
3. Escalate to the database owner.

## Verify
Writes succeed and replication is healthy.

## Escalate
Use get_service_owner for the service where the root cause sits.
