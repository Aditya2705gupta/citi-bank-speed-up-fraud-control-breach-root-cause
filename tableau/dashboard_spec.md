# Tableau dashboard spec: control breach incident tracker

Aditya publishes this on Tableau Public from the extracts in this folder (written by `python rca.py`).
Until it is published, the README shows the static chart `report/timeline.png`. All data is synthetic.

## Data source
- `incidents_extract.csv`: one row per incident: cause, breach window, blast radius, remediation.
- `hourly_extract.csv`: one row per feed-hour: control totals, alert rate, job lag, anomaly percentile (`pct`).
- Relationship: `incidents_extract.feed` = `hourly_extract.feed` (a relationship, not a join, so hours are not duplicated).

## Calculated fields
- `In breach window` = `[hour] >= [breach_start] AND [hour] <= [breach_end]`
- `Alert rate %` = `[alert_rate_24h] * 100`
- `Completeness %` = `[completeness_6h] * 100`
- `Fraud not alerted (lakh)` = `[missed_fraud_inr] / 100000`

## Sheets
1. **Incident list** (text table): rows `incident_id`, `feed`, `control`, `cause_change_id`; colour `remediation_status`
   (Closed green, In progress blue, Open amber). Acts as the filter for the whole dashboard.
2. **Timeline** (line): columns `hour` (exact hour), rows `Alert rate %`, `Completeness %` and `lag_min` as three
   synchronised panes; colour `In breach window` (grey / orange). Filter: selected incident's feed, ±3 days.
3. **Blast radius** (text tiles): `records_screened`, `missed_alerts`, `Fraud not alerted (lakh)`, `missing_records`,
   `duplicate_records`, `late_alerts` for the selected incident.
4. **RCA cycle time** (bar): `incident_id` by `manual_rca_hours`, reference line at the median (27.8 h).
5. **Remediation tracker** (text table): `incident_id`, `corrective_action`, `owner_team`, `remediation_status`, sorted Open first.

## Dashboard layout (1200 × 800)
- Top: one number, median manual RCA hours (27.8 h), next to the incident count by status.
- Left column (300 px): Incident list.
- Right: Timeline on top, Blast radius tiles below it, then RCA cycle time and Remediation tracker side by side.

## Click steps
1. Tableau Public → Connect → Text file → `incidents_extract.csv`; add `hourly_extract.csv` and drag a relationship on `feed`.
2. Set `hour`, `detected_at`, `breach_start`, `breach_end` to Date & Time.
3. Create the four calculated fields above.
4. Build sheets 1–5 as listed. On the Timeline, put `Measure Values` on Rows with the three measures, then
   right-click → Dual axis off, use separate panes.
5. New dashboard 1200 × 800, place sheets as in the layout.
6. Dashboard → Actions → Add Filter Action: source Incident list, target all sheets, run on Select, fields `incident_id` and `feed`.
7. Colour remediation status: Closed `#1f7a3d`, In progress `#1d5fa8`, Open `#8a5a00`. Everything else greys.
8. Title the dashboard "Control breach incident tracker (synthetic data)". File → Save to Tableau Public.

## Published link
Paste here after publishing.
