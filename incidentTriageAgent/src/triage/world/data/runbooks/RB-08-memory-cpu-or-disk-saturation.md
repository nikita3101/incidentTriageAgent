---
id: RB-08
title: Memory, CPU or disk saturation
cause: resource_exhaustion
---

# Memory, CPU or disk saturation

## When to use
Instances are killed, throttled or cannot write because memory, CPU or disk is exhausted.

## Symptoms
- Out-of-memory kills and restart loops.
- CPU throttling and growing latency.
- No space left on device errors.

## Diagnosis
1. Check resource graphs for the affected instances.
2. Find what grew: traffic, a leak, log volume or temporary files.

## Mitigation
1. Scale out or raise limits.
2. Free disk space (rotate or remove old logs and temporary files).
3. Open a follow-up for the leak or growth source.

## Verify
Resource usage is below limits and restarts stop.

## Escalate
Use get_service_owner for the service where the root cause sits.
