---
id: RB-02
title: Halt a staged rollout and bisect a regression
cause: bad_deploy
---

# Halt a staged rollout and bisect a regression

## When to use
A staged or canary rollout is in progress or just finished, only instances on the new version fail, or several changes shipped together.

## Symptoms
- Errors concentrate on a subset of instances or one version tag.
- Error rate grows as the rollout percentage grows.

## Diagnosis
1. Group errors by version tag and compare with rollout percentage.
2. List every change included in the release and bisect them.
3. Check whether the failing path is exercised only by the new code.

## Mitigation
1. Halt the rollout and shift traffic back to the stable version.
2. Ship a fix forward only after the bisect names the offending change.

## Verify
All instances on the stable version; error rate at baseline.

## Escalate
Use get_service_owner for the service where the root cause sits.
