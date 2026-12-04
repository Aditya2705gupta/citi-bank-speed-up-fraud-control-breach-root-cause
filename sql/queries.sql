-- Every query starts with "-- name: <query_name>". helpers.py runs them by name.
-- Postgres (Neon). helpers.py sets the search_path to this project's schema, so use bare table names.
-- Timestamps are loaded from CSV as text, so they are cast with ::timestamp.

-- name: hourly_control_timeline
-- Purpose: rebuild each feed's hour-by-hour control picture (control total, alert rate, change vs the
-- previous hour, running count of alerts the standard rule would have raised but did not).
WITH loaded AS (
  SELECT feed, date_trunc('hour', ts::timestamp) AS hour,
         COUNT(*) AS loaded, COUNT(DISTINCT txn_ref) AS unique_refs,
         SUM(alerted::int) AS alerts,
         SUM((risk_score >= 0.6 AND NOT alerted)::int) AS missed_alerts
  FROM transactions GROUP BY 1, 2
), t AS (
  SELECT m.feed, m.hour::timestamp AS hour, m.source_count,
         COALESCE(l.loaded, 0) AS loaded, COALESCE(l.unique_refs, 0) AS unique_refs,
         COALESCE(l.alerts, 0) AS alerts, COALESCE(l.missed_alerts, 0) AS missed_alerts
  FROM feed_manifest m LEFT JOIN loaded l ON l.feed = m.feed AND l.hour = m.hour::timestamp
)
SELECT feed, hour, source_count, loaded, alerts,
       ROUND(alerts::numeric / NULLIF(loaded, 0), 3) AS alert_rate,
       alerts - LAG(alerts) OVER w AS alerts_vs_prev_hour,
       SUM(missed_alerts) OVER (PARTITION BY feed ORDER BY hour) AS running_missed_alerts
FROM t
WINDOW w AS (PARTITION BY feed ORDER BY hour)
ORDER BY feed, hour;

-- name: control_total_breaks
-- Purpose: hours where records loaded differ from what the source sent, worst gaps ranked per feed.
WITH t AS (
  SELECT m.feed, m.hour::timestamp AS hour, m.source_count, COUNT(x.row_id) AS loaded
  FROM feed_manifest m
  LEFT JOIN transactions x ON x.feed = m.feed AND date_trunc('hour', x.ts::timestamp) = m.hour::timestamp
  GROUP BY 1, 2, 3
)
SELECT feed, hour, source_count, loaded, loaded - source_count AS gap,
       RANK() OVER (PARTITION BY feed ORDER BY ABS(loaded - source_count) DESC) AS gap_rank
FROM t
WHERE loaded <> source_count
ORDER BY feed, gap_rank, hour;

-- name: job_sla_breach_streaks
-- Purpose: group consecutive late Autosys scoring runs (over 60 min) into streaks (gaps and islands).
WITH late AS (
  SELECT job_name, feed, scheduled_at::timestamp AS run_at, lag_min,
         scheduled_at::timestamp - (ROW_NUMBER() OVER (PARTITION BY job_name ORDER BY scheduled_at) * INTERVAL '1 hour') AS island
  FROM job_runs WHERE lag_min > 60
)
SELECT job_name, feed, MIN(run_at) AS first_late_run, MAX(run_at) AS last_late_run,
       COUNT(*) AS late_runs, ROUND(AVG(lag_min)::numeric, 0) AS avg_lag_min
FROM late GROUP BY job_name, feed, island
ORDER BY first_late_run;

-- name: alert_rate_shift_by_change
-- Purpose: for every logged change, the feed's alert rate in the 24 h before vs the 24 h after.
SELECT c.change_id, c.feed, c.change_type, c.ts::timestamp AS change_at,
       ROUND(AVG(x.alerted::int) FILTER (WHERE x.ts::timestamp <  c.ts::timestamp)::numeric, 3) AS alert_rate_before,
       ROUND(AVG(x.alerted::int) FILTER (WHERE x.ts::timestamp >= c.ts::timestamp)::numeric, 3) AS alert_rate_after
FROM changes c
JOIN transactions x ON x.feed = c.feed
 AND x.ts::timestamp BETWEEN c.ts::timestamp - INTERVAL '24 hours' AND c.ts::timestamp + INTERVAL '24 hours'
GROUP BY 1, 2, 3, 4
ORDER BY change_at;

-- name: candidate_changes
-- Purpose: changes on the same feed in the 48 h before each detection, ranked nearest first, with
-- whether the change type can move the control that broke.
SELECT i.incident_id, i.feed, i.control, c.change_id, c.change_type, c.ts::timestamp AS change_at,
       ROUND(EXTRACT(EPOCH FROM i.detected_at::timestamp - c.ts::timestamp) / 3600, 1) AS hours_before_detection,
       CASE WHEN i.control = 'Fraud rule alert rate' THEN c.change_type = 'rule_config'
            WHEN i.control = 'Feed control total'   THEN c.change_type IN ('schema', 'job_rerun')
            WHEN i.control = 'Scoring job SLA'      THEN c.change_type = 'job_schedule' END AS type_fits,
       RANK() OVER (PARTITION BY i.incident_id ORDER BY c.ts::timestamp DESC) AS nearest_rank
FROM incidents i
JOIN changes c ON c.feed = i.feed
 AND c.ts::timestamp BETWEEN i.detected_at::timestamp - INTERVAL '48 hours' AND i.detected_at::timestamp
ORDER BY i.incident_id, nearest_rank;

-- name: cost_of_manual_rca
-- Purpose: what slipped through between detection and the documented root cause, per incident.
SELECT i.incident_id, i.feed, i.control,
       ROUND(EXTRACT(EPOCH FROM i.rca_documented_at::timestamp - i.detected_at::timestamp) / 3600, 1) AS rca_hours,
       COUNT(DISTINCT x.txn_ref) AS records_screened,
       COUNT(x.row_id) - COUNT(DISTINCT x.txn_ref) AS duplicate_records,
       SUM((x.risk_score >= 0.6 AND NOT x.alerted)::int) AS alerts_not_raised,
       ROUND(COALESCE(SUM(x.amount_inr) FILTER (WHERE x.confirmed_fraud AND NOT x.alerted), 0)::numeric, 0) AS fraud_not_alerted_inr
FROM incidents i
LEFT JOIN transactions x ON x.feed = i.feed
 AND x.ts::timestamp BETWEEN i.detected_at::timestamp AND i.rca_documented_at::timestamp
GROUP BY 1, 2, 3, 4
ORDER BY i.incident_id;

-- name: rca_cycle_time
-- Purpose: hours from detection to documented root cause, by control and overall (median and worst).
SELECT COALESCE(control, 'All controls') AS control, COUNT(*) AS incidents,
       ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM rca_documented_at::timestamp - detected_at::timestamp) / 3600)::numeric, 1) AS median_rca_hours,
       ROUND(MAX(EXTRACT(EPOCH FROM rca_documented_at::timestamp - detected_at::timestamp) / 3600)::numeric, 1) AS worst_rca_hours
FROM incidents
GROUP BY ROLLUP (control)
ORDER BY control NULLS LAST;

-- name: remediation_tracker
-- Purpose: corrective actions with owner, status and days since detection (as of the last data hour).
SELECT incident_id, feed, control, corrective_action, owner_team, remediation_status,
       (SELECT MAX(hour::timestamp) FROM feed_manifest)::date - detected_at::timestamp::date AS days_since_detection
FROM incidents
ORDER BY CASE remediation_status WHEN 'Open' THEN 0 WHEN 'In progress' THEN 1 ELSE 2 END, detected_at;
