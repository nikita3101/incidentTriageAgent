# Realism notes: lessons from public RCA benchmarks

Status: **second pass, DRAFT for review.** Sources: the Cloud-OpsBench paper (arXiv 2603.00468), the dataset's public case index on Hugging Face, and public postmortems for the three gap categories.
Not yet done: reading raw log/tool-response text from the dataset (3.84 GB; see `scripts/sample_cloudopsbench.py` and "Next").

## Source

- Cloud-OpsBench (CUHK). Kubernetes microservice faults (OnlineBoutique, TrainTicket).
- Dataset on Hugging Face as `LLM4Ops/Cloud-OpsBench`, listed with an MIT license. Re-check the license before copying any data into this repo.
- Paper versions differ: v1 describes 452 cases / 40 fault types; the latest version describes 754 cases / 57 fault types. Always cite the version you used.

## What we borrow (design lessons)

1. **The alert describes the symptom only.** Their task prompt is built from the observed failure and deliberately leaves out the faulty component and mechanism.
   -> Our alert titles and descriptions must never name the cause. Logs should show symptoms (timeouts, 401s, resets), not conclusions.

2. **Frozen per-incident snapshots, replayed deterministically.** Tool responses are captured once per incident; requests are validated and argument-normalised so equivalent calls hit the same stored response; unsupported queries return an error or empty result.
   -> Our tools should read from a per-incident snapshot generated from a seed, not generate fresh random logs on every call. A, B and C then face exactly the same evidence, which keeps the comparison fair.

3. **Process scoring beats outcome-only scoring.** They found correct diagnoses reached without collecting the evidence that proves them, in roughly a third of cases for one strong model.
   -> This validates our trajectory eval. Upgrade "right tools called" to **milestones**: each case lists the facts that must be established (e.g. "saw 401s from auth-service", "saw the credential-rotation change"), each with alternative tool paths that satisfy it. Report evidence closure rate, redundant-call rate and steps.

4. **No single canonical trajectory.** Alternative evidence paths get equal credit, and independent facts can be gathered in any order.
   -> Do not hard-code one expected tool sequence per case.

5. **Verify the incident really manifests before admitting it.** They rejected 46 of 800 candidate faults that did not produce a stable, diagnosable symptom.
   -> Our generator needs a validation pass: assert that every milestone's evidence is actually observable through the tools, and drop or fix incidents where it is not.

6. **Independent annotation review.** Two auditors plus an adjudicator revised about 9.4% of annotations.
   -> Expect a similar rate of label problems in our golden set. Plan a real review pass (you, plus an LLM as a second reviewer), not a quick skim.

7. **Run settings.** Temperature 0 and a cap of 20 steps per investigation.
   -> Adopt a 20-step cap for B and C so cost and latency are bounded and comparable.

8. **Difficulty comes from how directly symptoms expose the fault.** Performance and code-defect faults were hardest; routing and scheduling were easier.
   -> Supports our tiering by "distance between symptom and cause".

## Tool mapping (their tools vs ours)

| Cloud-OpsBench tool | Our equivalent | Note |
|---|---|---|
| GetRecentLogs / GetErrorLogs | `query_logs` | Their error-log tool returns a summary of lines matching error patterns. Consider the same for our short-preview rule. |
| GetServiceDependencies | **missing** | Add `get_service_dependencies`. Without it, "symptom in a downstream service" incidents are close to unsolvable by tools. |
| GetAlerts (metric threshold alerts) | missing | Optional `get_alerts`. Gives a metrics-like signal without building a metrics store. |
| CheckServiceConnectivity | missing | Optional. Useful for network cases. |
| GetAppYAML / DescribeResource | `get_recent_changes` (partly) | Config state vs change history are different evidence. Keep ours change-based. |
| (none) | `search_runbooks`, `get_service_owner` | Unique to our task; no public benchmark covers them. |

## Cause mapping (their fault types vs our 8 categories)

| Our category | Closest real fault patterns | Real-data coverage |
|---|---|---|
| bad_deploy | application code defects (wrong return, missing parameter, busy loop, memory leak) | good |
| config_change | probe misconfig, wrong env var address, service selector/port mismatch | good |
| resource_exhaustion | OOM kills, CPU overload, DB connection exhaustion, quota exceeded | good |
| network | pod/node network delay, packet loss, DNS resolution failure | good |
| dependency_failure | database read-only, control-plane/component unavailable, zero replicas | partial |
| expired_credential | invalid database credentials, missing secret | weak (no expiry or rotation story) |
| data_issue | none directly | gap |
| third_party_outage | none (everything is inside the cluster) | gap |

Gaps (data_issue, third_party_outage, credential expiry) must be written from public postmortems and our own scenarios.

## Proposed changes to our design

1. Add `get_service_dependencies` (and optionally `get_alerts`) to the tool set.
2. Generate one JSON snapshot per incident; tools are pure lookups into it.
3. Golden case gets a `milestones` field (facts + alternative evidence bundles) instead of a flat `expected_tools` list.
4. Generator self-check: every milestone must be reachable via at least one tool call.
5. Scorecard adds evidence closure rate, redundant-call rate and step count.
6. 20-step cap for B and C.

## Findings from the Cloud-OpsBench case index (real structure)

Observed from the public viewer (754 cases, 2 systems: `boutique`, `trainticket`; 3.84 GB total):

- **Alert text is tiny and generic.** The `query` field has only 6 distinct values across all 754 cases; the ones seen are symptom phrases such as "Partial Service Unreachability", "Service Availability Disruption" and "Service Performance Degradation".
  -> Real alerts carry almost no diagnostic detail. Our alert titles should draw from a small pool of vague symptom phrases (plus some service/metric detail), not descriptive sentences.
- **Case layout per incident:** a metadata file, a `tool_cache.json` (the frozen tool responses), a `milestone.json` (process labels) and two golden trajectories (`path1`, `path2`).
  -> Confirms the snapshot + milestones + multiple-valid-paths design. We should ship two reference paths per hard case too.
- **Heavy repetition inside a category.** Many consecutive cases are the same root cause on a different target (e.g. dozens of namespace-quota cases differing only by which quota or service).
  -> When sampling an external validation slice, sample by distinct `root_cause`, never by sequential case id.
- **Difficulty is assigned per category** (admission faults were labelled medium, code defects hard), not per case. Our per-case tiers are finer-grained.
- **Fault targets** look like `app/<service>` or `namespace/<name>`. Root cause names are specific (`missing_service_account`, `code_wrong_argument_order`, `namespace_cpu_quota_exceeded`).

## Postmortem patterns for the gap categories

Trust note: some write-ups surfaced by search look like templates or generated samples (a wiki of numbered sample postmortems, and several dev.to articles with implausibly polished numbers). I did not use those as evidence. Patterns below come from real-looking incident reports (GoCardless, IPinfo, MIT xPRO, LogDNA, Mews status page, Pulumi, GitLab incident issues, Netlify, Open Build Service, an InMarket data-pipeline case study). Verify any you plan to cite.

### expired_credential (expired certificate / credential)
- **Onset is a step function at an exact timestamp**, with no deploy or config change anywhere near it. This separates it from bad_deploy.
- **Symptoms:** TLS handshake failures, 503s at an edge/gateway that cannot reach an origin, "certificate expired" errors in client output. In one case plain HTTP kept working while all HTTPS failed. Failures happen before any application logic runs, so app logs behind the gateway look healthy.
- **Failure of renewal automation is the real cause:** DNS challenge failing, or a renewed certificate that the service never reloaded. Two separate reports describe a wrong first hypothesis ("certificate not renewed" when it was renewed but not loaded; "renewal failure" being true but incomplete).
- **Detection:** usually no expiry monitoring; customers reported it first.
- **Generator ideas:** alert says "Service Availability Disruption" on the edge service; logs show handshake/expired-certificate errors from the dependent call, upstream service logs quiet; change log empty near onset, with an old unrelated deploy as a red herring.

### third_party_outage
- **Everything on the provider path fails together:** all card types fail, declines spike, checkout fails broadly (provider-level), versus only some cards or regions failing (network/issuer-level).
- **No internal change correlates.** One report traced a payment disruption to the provider's planned maintenance window that the company was not told about; flows depending on payments also failed.
- **Confirmation comes from outside:** the provider's status page or contact with the provider.
- **Design implication:** with only logs and the change log, an agent can infer a third-party cause from timeouts or provider error responses on one outbound host plus no internal changes, but cannot confirm it. Decision needed: add an optional `get_external_status` tool (snapshot of the provider status page), or require the agent to answer with lower confidence and say what it could not verify.
- **Generator ideas:** outbound call timeouts/5xx to one provider hostname, error rate on payments rises sharply, every other dependency healthy, no recent changes on payments or checkout.

### data_issue
- **Often no error logs at all.** One pipeline ran with zero errors for 11 days while producing about 40% wrong output after an upstream field was silently renamed. Detection needed semantic checks, not error alerts.
- **Schema/migration mismatches** show up as 500s after a migration (application cached an old schema; a restart fixed it). That looks like bad_deploy but the cause is data/schema state.
- **Partial impact** is typical: a bad migration overwrote metadata for about 5% of records.
- **Red herring example:** one report says the migration looked like the cause and was not; the real cause was bad application code shipped with it.
- **Boundary problem (needs a rule):** migrations can also cause resource problems (a table-copy lock starving the database of connections; a disk filling during a large migration). Proposed labeling rule: `data_issue` = wrong, missing or inconsistent data or schema; a migration whose harm is lock/disk/connection exhaustion is `resource_exhaustion`; defective code shipped in a release is `bad_deploy`. Write this tie-break into the label guide and reuse it in the judge prompts.
- **Generator ideas:** alert from `reporting-pipeline` such as "Service Performance Degradation" or a consumer complaint, with clean logs; or 500s on writes right after a schema change with a mismatch error.

### Patterns common to all three (use for the hard tier)
- The first hypothesis is often wrong or incomplete, and a nearby recent change is a decoy.
- Detection frequently came from customers or external checks, so alerts are late and vague.
- Impact is often partial (one region, one card type, 5% of records), not total.

## Next

- [ ] Run `scripts/sample_cloudopsbench.py` on your machine (downloads a few files only, not the 3.84 GB dataset) and paste its output; then fill a "real log formats and noise ratios" section per fault category here.
- [ ] Decide: add `get_external_status` for third_party_outage cases, or accept lower-confidence answers for them?
- [ ] Decide the data_issue / bad_deploy / resource_exhaustion tie-break rule above.
- [ ] Review this file and correct anything that does not match what the raw data shows.
