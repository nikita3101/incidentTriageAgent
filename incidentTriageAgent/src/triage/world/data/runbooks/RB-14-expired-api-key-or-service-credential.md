---
id: RB-14
title: Expired API key or service credential
cause: expired_credential
---

# Expired API key or service credential

## When to use
A caller gets 401 or 403 from a dependency starting at a fixed time and nobody changed the credential.

## Symptoms
- Token expired or invalid credentials responses.
- Starts at a specific time with no deploy or configuration change.
- Other callers with other credentials are fine.

## Diagnosis
1. Check the credential's expiry date against the first failure.
2. Confirm no one rotated or edited the secret (if someone did, see the revert runbook for configuration changes).

## Mitigation
1. Rotate or renew the credential and update the secret store.
2. Restart consumers that cache the credential.
3. Add expiry monitoring.

## Verify
Authenticated calls succeed again.

## Escalate
Use get_service_owner for the service where the root cause sits.
