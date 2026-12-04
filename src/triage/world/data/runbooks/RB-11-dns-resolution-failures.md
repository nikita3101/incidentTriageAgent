---
id: RB-11
title: DNS resolution failures
cause: network
---

# DNS resolution failures

## When to use
Calls fail with name resolution errors while the target service is healthy.

## Symptoms
- Could not resolve host or temporary failure in name resolution.
- Intermittent failures across several unrelated callers at the same time.
- The target works when addressed directly.

## Diagnosis
1. Check resolver health and recent resolver restarts.
2. Resolve the target name from several hosts and compare answers.
3. Check TTLs and negative caching.

## Mitigation
1. Restart or fail over the resolver.
2. Clear bad cached entries.
3. Escalate to the networking team.

## Verify
Names resolve consistently from all hosts.

## Escalate
Use get_service_owner for the service where the root cause sits.
