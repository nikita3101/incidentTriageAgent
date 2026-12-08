---
id: RB-16
title: Third-party degradation: retries and circuit breaker
cause: third_party_outage
---

# Third-party degradation: retries and circuit breaker

## When to use
An external provider (SMS, email) is slow or partially failing and retries are piling up.

## Symptoms
- Elevated latency or partial failures on outbound calls to one provider.
- Retry queues growing.
- Provider status shows degraded or maintenance.

## Diagnosis
1. Check the provider's external status.
2. Measure retry volume and queue growth.
3. Confirm the rest of the service is healthy.

## Mitigation
1. Tune timeouts and backoff, open the circuit breaker.
2. Queue work or fall back to an alternate channel.

## Verify
Queues drain and latency to the provider returns to baseline.

## Escalate
Use get_service_owner for the service where the root cause sits.
