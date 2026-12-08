---
id: RB-04
title: Fix a wrong endpoint, port or routing setting
cause: config_change
---

# Fix a wrong endpoint, port or routing setting

## When to use
A service cannot reach a dependency that is healthy for other callers because an address, port, selector or route was changed.

## Symptoms
- Connection refused, 404 or no route to host from one caller only.
- The dependency itself is healthy and serving other callers.
- A recent change touched routing, environment variables or service addresses.

## Diagnosis
1. Compare the address the caller uses with the dependency's actual address.
2. Check the change log for edits to routing or environment settings.
3. Test the dependency from another caller to confirm it is healthy.

## Mitigation
1. Correct the address, port or route and reload the caller.
2. Add a validation check for the setting.

## Verify
The caller connects successfully and error logs stop.

## Escalate
Use get_service_owner for the service where the root cause sits.
