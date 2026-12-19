# Root cause for a fraud-control breach in minutes, not 28 hours

An independent project on **Citi Bank**, built with public information by Aditya Gupta, B.Tech, NSUT.
It is not affiliated with or endorsed by Citi Bank.

**Live prototype:** https://citi-bank-speed-up-fraud-control-br.vercel.app  |  **Report:** [report/report.pdf](report/report.pdf)

> Synthetic data, generated to match public facts. Findings are illustrative, not the company's real numbers.

![INC-01 timeline: alert rate falls right after rule change CHG-01; shaded breach window found by the pipeline](report/timeline.png)

## Problem

Citi's live Mumbai **Business Analytics Senior Analyst** posting gives the team fraud detection and monitoring
support, root-cause analysis for control breaches, report failures and production incidents, and corrective-action
and audit remediation work. The stack it names is PySpark, Python, SQL, Spark and Autosys, with Tableau or Power BI
for reporting ([job posting](https://jobs.citi.com/job/mumbai/business-analytics-senior-analyst-assistant-vice-president/287/103370617584)).

Root-cause work like this is usually manual. Someone pulls the transactions, the job logs and the change log,
lines them up by hand, guesses which change did it, and writes it up for audit. Meanwhile the broken control keeps
letting things through. This project makes that process repeatable: one pipeline and one screen.

## The customer

**Who:** the Business Analytics analyst in Mumbai who gets the breach ticket, and the risk and control team that
needs a documented cause it can file.

**Their journey today (assumed from the posting's duties):**
1. A control alerts: a feed's control total is off, a scoring job missed its SLA, or the daily MIS shows the fraud
   rule's alert rate has dropped.
2. The analyst works out when it really started. The alert time is not the start time: in this data, rule-config
   breaches were noticed 22 and 27 hours after they began.
3. They pull every change logged on that system and pick a suspect. **This is where it hurts.** The obvious guess,
   the most recent change, was wrong in 3 of 6 incidents here.
4. They count what slipped through (alerts not raised, records never screened, duplicates) for the audit note.
5. They write the note and track the corrective action to closure.

Public reviews don't describe this internal team's work (RESEARCH.md's review quotes are about client apps), so I
don't quote them here. The duties and tools come from the posting itself.

## Product thinking

- **Why this problem first:** a breach keeps leaking until its cause is known and fixed, so RCA speed limits
  everything after it. In this data, the hours between detection and a documented cause are 62% of all breach
  hours (157 of 252).
- **Success metric:** hours from detection to a documented root cause (median 27.8 h today in the synthetic log).
- **Guardrail metric:** the cause has to be right. The pipeline is scored on whether its cause matches the filed RCA
  (6 of 6). A fast wrong answer is worse than a slow right one, so when no logged change fits, it says so.
- **Smallest version worth shipping:** one screen per incident showing the breach window, the tested candidate
  changes, the blast radius and a draft note the analyst edits. No auto-filing, no ticket integration.
- **Trade-off:** a change only counts as a cause if its type can move the metric that broke (a rule change can
  drop the alert rate; an OS patch can't). That mapping is hand-written and could miss an unusual cause, but every
  verdict can be explained to an auditor in one line. I chose explainable over clever.
- **What to test next:** run it in shadow mode on the next quarter's real incidents and compare its cause and
  breach start with the filed RCA before anyone relies on it.

## Business questions

1. When did each breach really start, and how long after that was it detected?
2. Which logged change caused it, and would "blame the latest change" have got it right?
3. What slipped through while the control was broken: alerts not raised, fraud not alerted, records never
   screened, duplicates, late alerts?
4. How much of that happened while the root cause was still being worked out by hand?

## Findings

1. **The right cause for all 6 incidents; the nearest-change heuristic got 3.** For INC-01 the latest payments change
   before detection was a scheduler edit (CHG-N18). The real cause was the rule redeploy (CHG-01) four hours earlier.
   Across it, the alert rate fell from 0.078 to 0.012. For INC-06 (feed outage) it correctly reports that no logged
   change explains it, instead of blaming the OS patch logged 10 minutes before the breach began.
2. **Breach start within 1 hour of the truth for every incident.** Detection lagged the real start by a median of
   3.8 h, and by 22 h and 27 h for the two fraud-rule breaches.
3. **Detection to documented cause: median 27.8 h manually (range 11.2–52.2 h).** With the pipeline, the
   analysis itself takes under a second per incident (0.004 s). The 2.0 h figure is that run time plus an assumed
   2 h for the analyst to check and file the draft.
4. **What leaked across the 6 breaches (252 breach hours):** 72 alerts not raised, 15 confirmed fraud cases not
   alerted worth ₹1.72 crore, 657 records never loaded, 124 duplicate records, 4 alerts past SLA.
   That is about ₹68,307 of un-alerted fraud per breach hour.
5. **The anomaly detector catches more breach hours; the hand-set thresholds are more precise.** Isolation Forest
   (top 10% of hours per feed) flagged 93% of planted breach hours at 54% precision. Static thresholds flagged 87%
   at 79% precision. Both flagged 4 of 6 breaches in their first hour. The detector is used to place the breach
   window, and it does that without per-control thresholds, which matters as controls are added.

## Recommendations

1. **Run the RCA pipeline automatically when a control alerts, and attach its draft to the ticket.**
   Owner: Business Analytics team lead (Mumbai). Expected impact on this data: if the fix lands 3 h after a 2 h
   review instead of after the manual RCA, 157 breach hours would have been avoided, with 36 alerts not raised,
   11 fraud cases (₹1.01 crore) not alerted and 520 records never loaded. How to test: shadow mode for one quarter.
   Analysts keep doing manual RCA while the pipeline runs alongside, and we compare cause, start time and hours.
2. **Require a change type on every change record for a monitored feed.** Owner: production support / change
   management. The cause test depends on it. Test: count incidents where the pipeline says "no logged change" and
   the filed RCA later finds an unlogged one.
3. **Watch the fraud rule's 24-hour alert rate on every feed, not only in the daily MIS.** Owner: fraud strategy.
   Both rule-config breaches ran about a day before anyone noticed. Test: replay the last 60 days and count how many
   hours earlier each rule breach would have been flagged.

## SQL queries

All run on Neon Postgres by `python helpers.py` (row counts from that run).

| Query | Purpose | Rows |
|---|---|---|
| `hourly_control_timeline` | Hour-by-hour control picture per feed: control total, alert rate, LAG vs the previous hour, running count of alerts the standard rule would have raised | 4,320 |
| `control_total_breaks` | Hours where loaded records differ from the source count, worst gaps ranked per feed (RANK) | 92 |
| `job_sla_breach_streaks` | Consecutive late Autosys scoring runs grouped into streaks (gaps and islands with ROW_NUMBER) | 1 |
| `alert_rate_shift_by_change` | Alert rate 24 h before vs 24 h after every logged change (FILTER aggregates) | 33 |
| `candidate_changes` | Changes on the feed in the 48 h before each detection, nearest first, with whether the type can move the broken control | 10 |
| `cost_of_manual_rca` | What slipped through between detection and documented cause, per incident | 6 |
| `rca_cycle_time` | Median and worst detection-to-cause hours by control and overall (PERCENTILE_CONT, ROLLUP) | 4 |
| `remediation_tracker` | Corrective actions with owner, status and days since detection, open first | 6 |

## Walkthrough

Open `app/index.html` (or press **Guide me** for a step-by-step tour). The flowchart at the top compares today's
manual RCA with the fix. A switch below it moves between the analyst view (the default) and the Citi risk team view.

**Analyst view** (the analyst who gets the INC-01 alert, in a phone mock styled like Citi's app):
1. Tap **Run root-cause check**. The breach started 09-05 10:00, 22 h before the alert, and the chart shows the
   payments alert rate falling right after CHG-01.
2. Tap **Test logged changes**. CHG-01 (rule redeploy) is the cause; CHG-D1 and CHG-N18, the latest change before the
   alert, are ruled out because their type can't move the alert rate.
3. Tap **Size the blast radius**, then **Draft RCA note**, then **Send RCA for review**: about 2 h from alert to a
   documented cause, against 41 h by hand for this incident.
4. Switch to **Today: by hand** and tap through: the latest change (CHG-N18) gets blamed first, and the cause is
   documented 41 h after the alert.

**Citi risk team view** (all six incidents):
1. The top row shows 27.8 h manual vs 2.0 h, how many causes match the filed RCA at the current settings (6 of 6),
   and how many "blame the latest change" gets right (3 of 6).
2. Drag **"Look for changes up to"** down to 6 h. The match count drops to 4 of 6, because the real causes of INC-01
   and INC-05 now fall outside the look-back window. Move it back to 48 h.
3. Set **"Detector flags the most unusual"** to 5%. Breach windows shrink and the blast radius tiles update.
4. Open **INC-06**. No logged change explains it, and the note says to treat it as upstream. **Copy RCA draft**
   copies the note.
5. **Check the numbers** links to the SQL queries and CSV files behind each number.

## Tested with

`python -m pytest -q`: 8 tests pass (data reproduces, every query returns rows on Neon, pipeline checks). The three
scenarios from PLAN.md use data generated with different seeds and settings from the main run:

| Scenario | Result |
|---|---|
| Feed outage with no logged change, only a harmless patch nearby | Breach found, signature "records missing", cause reported as none; the patch is not blamed |
| Decoy: rule change 6 h before the breach, OS patch 1 h before, 10 noise changes, low-volume SWIFT feed | Detected 30 h in: cause = the rule change. Detected 20 h in: the detector hasn't flagged yet, so the pipeline reports "not found" instead of guessing |
| Two feeds break at once (cards truncation, payments job delay) | Each incident gets its own cause and its own blast radius; neither leaks into the other |

The page's JavaScript reimplements the pipeline so the inputs can recompute it. I checked it against `rca.py` in
headless Chrome: same window, cause and blast radius for all 6 incidents at 4 different settings. I also
clicked every incident and control and took screenshots at 1280 px and 360 px.

## How I used AI

Claude (Claude Code) wrote the data generator, the pipeline, the SQL, the page and the RCA note template. The note
is filled only with computed facts; there is no live model call. What I checked by hand:
the `candidate_changes` output against `changes.csv` (that is where the nearest-change finding came from), the
breach starts against the planted truth, and the JS against the Python results at four settings.

One correction: Claude's first version pinned the breach start with a change-point search and then looked for
changes before that start. In quiet night hours with no alerts, the start drifted 4–16 h too early, before the real
change, so INC-01 and INC-05 lost their causes. I changed it to anchor the look-back on the detector's first flag
and to test each change's own before/after shift. A breach also can't start before its cause. Earlier, a 12-hour
alert-rate feature was too noisy to show the rule breaks at all, so I moved to 24 hours.

## Decisions

- **Hour-level anomaly detection, not transaction-level.** A control breach shows up as a change in a stream
  (alert rate, completeness, job lag), not as one odd transaction. The "transactions that started each breach" are
  the ones in the first hour of the window.
- **pandas, not PySpark.** I can't install packages here. The pipeline is written as groupBy/agg chains that map
  one-to-one onto PySpark.
- **The AI-drafted summary is a template.** There is no API access in this build and audit notes should be
  reproducible. Claude wrote the template; the facts come from the code.
- **The 2 h review time and the 3 h fix time are assumptions,** stated wherever they are used.
- **A static page instead of Tableau for the prototype,** so it can be deployed and clicked. Tableau extracts and
  a click-by-click spec are in `tableau/`.
- **The filed RCA in the synthetic incident log is treated as the truth** when scoring causes.

## Limitations

- Synthetic data: volumes, amounts, fraud rates and RCA hours are my assumptions, not Citi's figures.
- The change-type-to-metric mapping is hand-written. A cause outside it (e.g. an OS patch that slows a job) would be
  reported as "no logged change explains it".
- On a low-volume feed, a fraud-rule breach only becomes visible about a day in (test scenario 2). Before that the
  pipeline returns "not found".
- "Confirmed fraud not alerted" counts every confirmed fraud case in the window that raised no alert, including any
  the standard rule would also have missed.
- Six planted incidents is a small test. The 6-of-6 result shows the method works on clean patterns, not that it
  would be right 100% of the time on real data.

## Reproduce

Needs a Postgres connection string in `.env` as `DATABASE_URL` (a free Neon database works).

```bash
pip install -r requirements.txt
python generate_dataset.py && python rca.py   # data/*.csv, then results.json, app/data.js, tableau/*.csv, report/timeline.png
python helpers.py                              # loads the CSVs into Postgres and runs every query in sql/queries.sql
python -m pytest -q
```
