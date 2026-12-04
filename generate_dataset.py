"""Synthetic fraud-monitoring data with planted control breaches. Fixed seed, so it reproduces exactly.

SYNTHETIC. Shaped to public facts in RESEARCH.md:
- Citi India is institutional-only since the 2023 consumer sale, so the feeds are corporate payments,
  cross-border (SWIFT) and commercial cards, not retail.
  https://www.moneycontrol.com/banking/after-selling-retail-business-to-axis-citi-india-builds-rs-1-lakh-crore-institutional-asset-book-article-14011787.html
- The Mumbai Business Analytics posting lists fraud monitoring, root cause of control breaches, report
  failures and production incidents, with PySpark/SQL pipelines scheduled on Autosys. Hence hourly
  Autosys-style scoring jobs, feed control totals and a change log.
  https://jobs.citi.com/job/mumbai/business-analytics-senior-analyst-assistant-vice-president/287/103370617584
Everything else (volumes, amounts, RCA hours) is an assumption, not a Citi figure.
"""
import math
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
DATA = Path(__file__).parent / "data"
START = datetime(2026, 9, 1)

# feed -> (base records per hour, median amount in INR, amount above which a new beneficiary is alerted)
FEEDS = {
    "payments": (15, 500_000, 2_500_000),
    "swift": (8, 2_000_000, 10_000_000),
    "cards": (12, 15_000, 100_000),
}
RULE_CUTOFF = 0.6   # risk score at or above which the fraud rule alerts
BROKEN_CUTOFF = 0.9  # what a bad rule_config change sets it to
JOB = "FRD_{}_SCORE_H"  # Autosys-style job name

# The six planted breaches. start_h = hours after START; change_lead_h = hours between the causal change
# and the breach start (None = no logged change). detect_h = breach start -> control alert noticed.
# rca_h = manual hours from detection to documented root cause (assumed). decoy = a harmless change of a
# non-matching type on the same feed, placed closer to the breach than the real cause.
INCIDENTS = [
    dict(feed="payments", kind="rule_config", start_h=4 * 24 + 10, change_lead_h=1, detect_h=22, rca_h=41, decoy=True),
    dict(feed="cards", kind="feed_truncation", start_h=13 * 24 + 15, change_lead_h=1, detect_h=2, rca_h=19, decoy=False),
    dict(feed="swift", kind="job_delay", start_h=21 * 24 + 8, change_lead_h=1, detect_h=5, rca_h=11, decoy=True),
    dict(feed="payments", kind="duplicate_load", start_h=32 * 24 + 11, change_lead_h=1, detect_h=2, rca_h=16, decoy=False),
    dict(feed="swift", kind="rule_config", start_h=40 * 24 + 9, change_lead_h=2, detect_h=27, rca_h=36, decoy=False),
    dict(feed="cards", kind="feed_outage", start_h=51 * 24 + 13, change_lead_h=None, detect_h=1, rca_h=52, decoy=True),
]
CHANGE_FOR = {"rule_config": "rule_config", "feed_truncation": "schema", "job_delay": "job_schedule",
              "duplicate_load": "job_rerun", "feed_outage": None}
CONTROL_FOR = {"rule_config": "Fraud rule alert rate", "feed_truncation": "Feed control total",
               "feed_outage": "Feed control total", "duplicate_load": "Feed control total",
               "job_delay": "Scoring job SLA"}
CHANGE_TEXT = {
    "rule_config": "Fraud rule parameter file redeployed",
    "schema": "Upstream file layout changed (new optional column)",
    "job_schedule": "Autosys calendar for scoring job edited",
    "job_rerun": "Loader job force-restarted after a timeout",
    "infra_patch": "OS patch on batch server",
}
ACTION_FOR = {
    "rule_config": "Restore rule cutoff; add a parameter-file diff check before deploy",
    "feed_truncation": "Fix parser for new column; block loads when control total is off by more than 1%",
    "feed_outage": "Agree recovery SLA with upstream team; add a zero-volume alert",
    "duplicate_load": "Make loader idempotent on txn_ref; dedupe affected alerts",
    "job_delay": "Restore calendar; add a job-start SLA alert",
}
TEAM_FOR = {"rule_config": "Fraud strategy", "feed_truncation": "Data engineering", "feed_outage": "Upstream payments ops",
            "duplicate_load": "Data engineering", "job_delay": "Production support"}


def _iso(t):
    return t.strftime("%Y-%m-%d %H:%M:%S")


def generate(seed: int = SEED, days: int = 60, incidents=None, noise_changes: int = 25, out: Path = DATA) -> Path:
    incidents = INCIDENTS if incidents is None else incidents
    rng = np.random.default_rng(seed)
    hours = days * 24

    # Per feed-hour breach state from the planted incidents (truth for scoring the pipeline).
    state = {}  # (feed, h) -> kind
    rows_inc, rows_chg = [], []
    for n, inc in enumerate(incidents, 1):
        s = inc["start_h"]
        detected = s + inc["detect_h"]
        documented = detected + inc["rca_h"]
        end = documented + 3  # fix goes live about 3 hours after the cause is documented
        for h in range(s, min(end, hours)):
            state[(inc["feed"], h)] = inc["kind"]
        change_id = None
        if inc["change_lead_h"] is not None:
            change_id = f"CHG-{n:02d}"
            ctype = CHANGE_FOR[inc["kind"]]
            rows_chg.append([change_id, _iso(START + timedelta(hours=s - inc["change_lead_h"], minutes=40)), inc["feed"], ctype, CHANGE_TEXT[ctype]])
        if inc.get("decoy"):
            rows_chg.append([f"CHG-D{n}", _iso(START + timedelta(hours=s - 1, minutes=50)), inc["feed"], "infra_patch", CHANGE_TEXT["infra_patch"]])
        status = "Closed" if n <= len(incidents) - 2 else ("In progress" if n == len(incidents) - 1 else "Open")
        rows_inc.append([f"INC-{n:02d}", inc["feed"], CONTROL_FOR[inc["kind"]], _iso(START + timedelta(hours=detected, minutes=15)),
                         _iso(START + timedelta(hours=documented, minutes=30)), change_id or "", inc["kind"],
                         _iso(START + timedelta(hours=s)), _iso(START + timedelta(hours=end)),
                         ACTION_FOR[inc["kind"]], TEAM_FOR[inc["kind"]], status])

    # Harmless changes spread over the period (the noise an analyst has to rule out).
    types = list(CHANGE_TEXT)
    for i in range(noise_changes):
        h = int(rng.integers(0, hours))
        t = rng.choice(types)
        rows_chg.append([f"CHG-N{i + 1:02d}", _iso(START + timedelta(hours=h, minutes=int(rng.integers(0, 60)))),
                         str(rng.choice(list(FEEDS))), str(t), CHANGE_TEXT[t]])

    tx, manifest, jobs = [], [], []
    ref = 0
    for feed, (base, median_amt, hv_amt) in FEEDS.items():
        for h in range(hours):
            t0 = START + timedelta(hours=h)
            kind = state.get((feed, h))
            busy = 1.6 if 9 <= t0.hour < 19 else 0.4
            n = int(rng.poisson(base * busy))
            manifest.append([feed, _iso(t0), n])
            lag = max(3.0, rng.normal(12, 4)) + (rng.normal(300, 30) if kind == "job_delay" else 0)
            ended = t0 + timedelta(hours=1, minutes=lag)
            jobs.append([JOB.format(feed.upper()), feed, _iso(t0 + timedelta(hours=1)), _iso(ended), round(lag, 1),
                         "SUCCESS"])
            cutoff = BROKEN_CUTOFF if kind == "rule_config" else RULE_CUTOFF
            for _ in range(n):
                ref += 1
                fraud = rng.random() < 0.01
                ts = t0 + timedelta(seconds=int(rng.integers(0, 3600)))
                amount = round(float(median_amt * math.exp(rng.normal(0, 1.0))), 2)
                new_ben = bool(rng.random() < (0.6 if fraud else 0.15))
                risk = float(rng.beta(7, 2) if fraud else rng.beta(2, 5))
                alerted = risk >= cutoff or (new_ben and amount >= hv_amt)
                row = [f"T{ref:07d}", feed, _iso(ts), f"CL{int(rng.integers(1, 400)):04d}", amount, new_ben,
                       round(risk, 4), alerted, _iso(ended) if alerted else "", fraud]
                if kind in ("feed_truncation", "feed_outage") and rng.random() < (0.25 if kind == "feed_truncation" else 0.9):
                    continue  # sent upstream, never loaded, never screened
                tx.append(row)
                if kind == "duplicate_load" and rng.random() < 0.35:
                    tx.append(row)  # same txn_ref loaded twice

    out.mkdir(parents=True, exist_ok=True)
    cols = ["txn_ref", "feed", "ts", "client_id", "amount_inr", "new_beneficiary", "risk_score", "alerted", "alert_ts", "confirmed_fraud"]
    tdf = pd.DataFrame(tx, columns=cols)
    tdf.insert(0, "row_id", range(1, len(tdf) + 1))
    tdf.to_csv(out / "transactions.csv", index=False)
    pd.DataFrame(manifest, columns=["feed", "hour", "source_count"]).to_csv(out / "feed_manifest.csv", index=False)
    pd.DataFrame(jobs, columns=["job_name", "feed", "scheduled_at", "ended_at", "lag_min", "status"]).to_csv(out / "job_runs.csv", index=False)
    pd.DataFrame(rows_chg, columns=["change_id", "ts", "feed", "change_type", "description"]).sort_values("ts").to_csv(out / "changes.csv", index=False)
    pd.DataFrame(rows_inc, columns=["incident_id", "feed", "control", "detected_at", "rca_documented_at", "documented_cause_change_id",
                                    "true_kind", "true_breach_start", "true_breach_end", "corrective_action", "owner_team",
                                    "remediation_status"]).to_csv(out / "incidents.csv", index=False)
    return out / "transactions.csv"


if __name__ == "__main__":
    print(f"wrote {generate()}")
