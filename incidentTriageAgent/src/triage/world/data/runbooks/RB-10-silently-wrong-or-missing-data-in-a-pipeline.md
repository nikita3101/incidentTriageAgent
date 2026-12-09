---
id: RB-10
title: Silently wrong or missing data in a pipeline
cause: data_issue
---

# Silently wrong or missing data in a pipeline

## When to use
Outputs look wrong or incomplete but no errors are logged, or consumers report unexpected numbers.

## Symptoms
- Row counts or totals differ sharply from previous days.
- An upstream contract changed (field renamed or added) without notice.
- Empty, late or partial partitions.

## Diagnosis
1. Compare row counts and key distributions with the previous days.
2. Inspect the upstream schema for recent changes.
3. Look for sudden growth in null or default values.

## Mitigation
1. Pause downstream consumers of the affected output.
2. Fix the field mapping and backfill the affected window.
3. Add semantic checks (counts, null rates), not only job success checks.

## Verify
Counts and distributions match the expected range for the backfilled window.

## Escalate
Use get_service_owner for the service where the root cause sits.
