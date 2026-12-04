---
id: RB-09
title: Schema mismatch after a migration
cause: data_issue
---

# Schema mismatch after a migration

## When to use
Errors started after a database migration and mention missing or unexpected columns, tables or fields.

## Symptoms
- Unknown column, relation does not exist or unexpected field errors.
- Specific writes or queries fail while others work.
- A restart sometimes clears the errors because a schema cache is stale.

## Diagnosis
1. Find the migration time and compare it with the first error.
2. Compare the schema the application expects with the actual schema.
3. Check whether instances cache the schema.

## Mitigation
1. Complete or revert the migration.
2. Restart or reload instances to refresh cached schema.
3. Verify with a test write.

## Verify
Writes succeed and error logs stop.

## Escalate
Use get_service_owner for the service where the root cause sits.
