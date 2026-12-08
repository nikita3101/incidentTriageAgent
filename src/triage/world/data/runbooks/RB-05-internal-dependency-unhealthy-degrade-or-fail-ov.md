---
id: RB-05
title: Internal dependency unhealthy: degrade or fail over
cause: dependency_failure
---

# Internal dependency unhealthy: degrade or fail over

## When to use
A service we own that others call is down or unhealthy and its callers are failing.

## Symptoms
- Callers log timeouts or 5xx to one internal host.
- The dependency's own logs show crashes, restarts or failing health checks.
- No recent change explains it.

## Diagnosis
1. Use the dependency map to find what the failing service calls.
2. Check the dependency's logs and health status.
3. Confirm other callers of the dependency fail the same way.

## Mitigation
1. Restart or fail over the dependency through its owning team.
2. Enable degraded mode or a circuit breaker in callers.
3. Page the owner of the dependency.

## Verify
Callers succeed again and the dependency's health checks pass.

## Escalate
Use get_service_owner for the service where the root cause sits.
