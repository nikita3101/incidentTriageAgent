---
id: RB-12
title: Packet loss or latency between services
cause: network
---

# Packet loss or latency between services

## When to use
Intermittent timeouts or connection resets between services whose endpoints are both healthy.

## Symptoms
- Timeouts and connection resets between specific pairs or zones.
- Retries sometimes succeed.
- Both endpoints report healthy.

## Diagnosis
1. Test connectivity and round-trip time between the affected pairs.
2. Check whether the failures follow a zone, node or link.
3. Check for network policy changes (a changed policy is a configuration change).

## Mitigation
1. Route traffic around the affected link or zone.
2. Escalate to the networking team.

## Verify
Round-trip times and timeout rates return to baseline.

## Escalate
Use get_service_owner for the service where the root cause sits.
