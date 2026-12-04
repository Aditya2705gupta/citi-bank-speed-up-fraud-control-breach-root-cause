# Plan

## Who uses it
A Business Analytics analyst in Mumbai who supports fraud detection and monitoring and owns root-cause
analysis for control breaches, report failures and production incidents (the duties listed in the live
Mumbai Business Analytics Senior Analyst posting:
https://jobs.citi.com/job/mumbai/business-analytics-senior-analyst-assistant-vice-president/287/103370617584).
Their output goes to the risk and control teams who need a documented cause for audit.

## The one question
When a fraud control breaks, **when did the breach really start, which logged change caused it, and how
much slipped through** — answered in minutes instead of a day and a half of pulling logs by hand.

## Data model (synthetic, fixed seed, 60 days, 3 feeds)
| Table | Grain | Key columns |
|---|---|---|
| `transactions` | one screened record | txn_ref, feed, ts, amount_inr, new_beneficiary, risk_score, alerted, alert_ts, confirmed_fraud |
| `feed_manifest` | feed × hour | source_count (what the upstream system says it sent: the control total) |
| `job_runs` | feed × hour | Autosys-style scoring job, scheduled_at, ended_at, lag_min |
| `changes` | one logged change | ts, feed, change_type (rule_config, schema, job_schedule, job_rerun, infra_patch) |
| `incidents` | one control breach | feed, control, detected_at, rca_documented_at (manual baseline), documented_cause_change_id, remediation status |

Feeds: `payments` (domestic corporate payments), `swift` (cross-border), `cards` (commercial cards), matching
Citi India's institutional-only business (RESEARCH.md). Six planted breaches: two fraud-rule config changes,
one feed truncation after a schema change, one feed outage with no logged change, one late scoring job after
a schedule change, one duplicate load after a job rerun. About 25 harmless changes are logged as noise.

## Analysis
- **SQL (Neon):** hourly control timeline with LAG, control-total breaks (manifest vs loaded), job lateness,
  alert-rate shift before vs after each change, candidate changes per incident ranked with RANK(), blast
  radius per incident, RCA cycle time percentiles, remediation tracker.
- **Python (`rca.py`, pandas in a PySpark-style groupBy/agg chain):** hourly features → anomaly detector →
  breach window → broken control → candidate causes tested → blast radius → draft RCA note.
- **ML:** Isolation Forest on hourly feed features (6-hour completeness, 6-hour alert rate, job lag) vs a
  static-threshold rule baseline. Scored on planted breach hours: precision, recall, hours from breach start
  to first flag.
- **AI:** the RCA note is drafted from the computed facts with a fixed template that Claude wrote; the
  analyst edits it before filing.

## Prototype screen
One screen: incident list on the left; on the right the selected incident's timeline (broken metric, breach
window, change markers, detection marker), the cause with its evidence, blast radius, remediation status and
the draft RCA note with a "Copy RCA draft" button. Two inputs recompute everything: detector sensitivity
(share of hours flagged) and how far back to look for changes.

## Three test scenarios (different from the main data)
1. **Breach with no logged change:** pipeline must say "no logged change explains it", not blame the nearest change.
2. **Decoy change:** a harmless change on the same feed lands closer to the breach than the real one, but of a
   type that can't break that control; pipeline must still pick the real cause.
3. **Quiet period:** 30 days with no breach; detector flags at most the configured share of hours and the
   pipeline finds no breach window for a fake detection time.

## Headline number
Median hours from breach detection to a documented root cause: manual baseline from the synthetic incident
log vs the pipeline (run time + an assumed 2-hour analyst review of the draft). Also reported: missed-fraud
value per breach hour and what faster RCA would have avoided.
