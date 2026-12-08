---
id: RB-07
title: Connection or thread pool exhaustion
cause: resource_exhaustion
---

# Connection or thread pool exhaustion

## When to use
Requests queue or time out waiting for a connection or worker although the dependency behind the pool is healthy.

## Symptoms
- Pool exhausted or timeout waiting for connection messages.
- Latency rising steadily with traffic or retries.
- Dependency health checks pass.

## Diagnosis
1. Look at pool usage over time and find what holds connections (slow queries, leaks).
2. Check for a retry storm or traffic spike that multiplied load.

## Mitigation
1. Shed load and cap retries.
2. Raise the pool size temporarily while the cause is fixed.
3. Restart leaking instances and fix the slow query or leak.

## Verify
Pool usage drops below 70% and latency recovers.

## Escalate
Use get_service_owner for the service where the root cause sits.
