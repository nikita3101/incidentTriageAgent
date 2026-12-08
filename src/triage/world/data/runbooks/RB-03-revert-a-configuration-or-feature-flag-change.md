---
id: RB-03
title: Revert a configuration or feature-flag change
cause: config_change
---

# Revert a configuration or feature-flag change

## When to use
Errors begin right after a configuration or flag change on the service and no new code version was released.

## Symptoms
- Behaviour changed (rejections, timeouts, wrong limits) without a deploy.
- Logs mention a setting whose value recently changed.

## Diagnosis
1. List recent configuration changes for the service and diff old and new values.
2. Search logs for the changed setting name or value.
3. Check whether the setting needs a restart to take effect.

## Mitigation
1. Revert the setting to its previous value through the config tooling.
2. Confirm the new value propagated to every instance.

## Verify
Behaviour matches the pre-change baseline and the error rate drops.

## Escalate
Use get_service_owner for the service where the root cause sits.
