# Label guide

Every golden-set incident gets exactly one correct label for severity, cause category and owning
team. These rules exist so that two reasonable people (or an LLM judge) agree on the label.

## Principle
The cause label is **the thing that must be fixed or reverted to resolve the incident**, not the
symptom and not the trigger. Difficulty in hard-tier cases comes from misleading *evidence*
(a decoy deploy, quiet logs), never from a label that could reasonably be argued two ways.

## Cause categories

| Category | Meaning |
|---|---|
| `bad_deploy` | A new code or artifact version is defective |
| `config_change` | A setting changed (env var, flag, limit, routing, secret edit) with no new code |
| `dependency_failure` | One of our own services or infrastructure components is down or unhealthy |
| `resource_exhaustion` | A finite resource ran out (threads, connections, memory, CPU, disk) while dependencies are healthy |
| `data_issue` | Data or schema is wrong, missing or inconsistent |
| `network` | Healthy endpoints cannot reach each other (DNS, packet loss, routing) |
| `expired_credential` | A certificate, key or token expired on its own, with no change |
| `third_party_outage` | An external provider outside our control is failing |

## Tie-break rules (approved)

| Overlap | Rule |
|---|---|
| `bad_deploy` vs `config_change` | New code/artifact at fault = `bad_deploy`. A setting changed with no new code = `config_change` |
| `bad_deploy` vs `data_issue` vs `resource_exhaustion` (migrations) | Wrong/missing/inconsistent data or schema = `data_issue`. Harm is locks, disk or connections running out = `resource_exhaustion`. Defective code released alongside = `bad_deploy` |
| `dependency_failure` vs `third_party_outage` | Target is one of our own services/infrastructure = `dependency_failure`. A provider outside our control = `third_party_outage` |
| `resource_exhaustion` vs `dependency_failure` | Dependency is up but a finite resource ran out = `resource_exhaustion`. The dependency itself is unhealthy = `dependency_failure` |
| `network` vs `dependency_failure` | Healthy endpoints that cannot reach each other = `network`. The target is unhealthy = `dependency_failure` |
| `expired_credential` vs `config_change` | Expiry on its own, no change = `expired_credential`. Someone rotated or edited a secret wrongly = `config_change` |

## Owning team
The owner is the team that owns the **service where the root cause sits**, not the service that
raised the alert. For a third-party outage, the owner is the team owning the integrating service
(payments for `payco-gateway`, identity for `smsflow`). `payments` owns two services on purpose.
Network incidents (healthy endpoints that cannot reach each other) are owned by `networking` and have no root-cause service.

## Severity rubric (starting values; tune after baseline A)

| Level | Meaning |
|---|---|
| P1 | Complete or near-complete outage of a core customer flow, data loss, or security exposure |
| P2 | Major degradation or partial outage of a core flow (roughly 10 to 50% of requests failing or severe latency), limited workaround |
| P3 | Limited degradation: small share of users, a supporting service, or a workaround exists |
| P4 | Minor, internal-only, or no customer impact |

Modifiers: services with criticality `internal` cap at P3 unless wrong data is reaching customers
or finance reporting (then P2). Criticality comes from `get_service_dependencies`.

## Milestones (used from Step 2)
Each golden case lists the facts an agent must establish (e.g. "saw 401s from auth-service",
"saw no deploy near onset"). Each milestone lists alternative tool paths that satisfy it. The
trajectory scorer awards credit for any admissible path; there is no single canonical sequence.
A milestone path is satisfied when a traced tool call matches the path (tool, service or provider) and
the call's *full* result, obtained by replaying the call against the frozen snapshot, contains one of
the path's needles (an id such as a log line or change record). Refused calls never count.
