---
id: RB-13
title: Expired TLS certificate
cause: expired_credential
---

# Expired TLS certificate

## When to use
Connections fail at the TLS handshake and a certificate may have passed its expiry time.

## Symptoms
- Certificate has expired or handshake failures.
- 503s at an edge or gateway while the origin is healthy.
- Failures start at an exact time with no recent deploy.

## Diagnosis
1. Compare the certificate's not-after time with the first failure time.
2. Check the renewal job's logs.
3. Check whether a renewed certificate was actually loaded by the terminating service.

## Mitigation
1. Issue or renew the certificate.
2. Reload or restart every terminating service so it picks up the new certificate.
3. Add expiry alerting.

## Verify
Handshakes succeed and the new certificate is served everywhere.

## Escalate
Use get_service_owner for the service where the root cause sits.
