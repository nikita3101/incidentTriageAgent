---
id: RB-15
title: Payment provider outage
cause: third_party_outage
---

# Payment provider outage

## When to use
Card payments fail platform-wide and the provider appears degraded while nothing changed internally.

## Symptoms
- All card types fail or declines spike.
- Timeouts or 5xx from the provider's hostname.
- Internal services and other dependencies are healthy.
- Provider status page shows degradation or maintenance.

## Diagnosis
1. Check the provider's external status.
2. Confirm failures occur only on the provider path.
3. Confirm there were no recent internal changes.

## Mitigation
1. Enable a backup provider or queue payments for retry.
2. Communicate the disruption to customers.
3. Do not roll back internal changes that are not implicated.

## Verify
Payments succeed again once the provider recovers or the backup path is active.

## Escalate
Use get_service_owner for the service where the root cause sits.
