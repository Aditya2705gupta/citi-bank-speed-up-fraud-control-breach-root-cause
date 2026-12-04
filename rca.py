"""Root-cause pipeline for fraud-control breaches.

hourly features -> anomaly detector -> breach window -> broken metric -> candidate changes tested
-> blast radius -> draft RCA note. Written as pandas groupBy/agg chains that map one-to-one onto
PySpark (the posting's stack); pandas keeps it runnable on a laptop.

Run: python rca.py  (writes results.json, app/data.js, tableau/*.csv, report/timeline.png)
"""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

ROOT = Path(__file__).parent
RULE_CUTOFF = 0.6        # the fraud rule's standard risk-score cutoff, used to replay missed alerts
SLA_LAG_MIN = 60         # scoring job SLA: alerts out within an hour of the scheduled run
DEFAULT_FLAG_PCT = 10    # detector flags the most unusual 10% of hours per feed
DEFAULT_LOOKBACK_H = 48  # look for changes up to 48 hours before the detector's first flag
REVIEW_H = 2.0           # assumption: analyst time to check and file the drafted note
FIX_H = 3                # same assumption the data uses: fix goes live ~3h after the cause is documented

# Which logged change types can move which metric. A change of another type is ruled out.
SIGNATURES = {
    "alert_rate_drop": ("Fraud rule alert rate fell", ["rule_config"]),
    "records_missing": ("Fewer records loaded than the source sent", ["schema"]),
    "records_duplicated": ("More records loaded than the source sent", ["job_rerun"]),
    "job_late": ("Scoring job finished past its SLA", ["job_schedule"]),
}
FEATURES = ["completeness_6h", "alert_rate_24h", "lag_over_30"]


def load(data: Path = ROOT / "data") -> dict[str, pd.DataFrame]:
    d = {p.stem: pd.read_csv(p) for p in data.glob("*.csv")}
    d["transactions"]["ts"] = pd.to_datetime(d["transactions"]["ts"])
    d["feed_manifest"]["hour"] = pd.to_datetime(d["feed_manifest"]["hour"])
    d["changes"]["ts"] = pd.to_datetime(d["changes"]["ts"])
    for c in ["detected_at", "rca_documented_at", "true_breach_start", "true_breach_end"]:
        d["incidents"][c] = pd.to_datetime(d["incidents"][c])
    return d


def hourly(d: dict) -> pd.DataFrame:
    """One row per feed-hour: control totals, alerts, rule replay, job lag and rolling features."""
    tx = d["transactions"].assign(hour=lambda t: t.ts.dt.floor("h"),
                                  missed=lambda t: (t.risk_score >= RULE_CUTOFF) & ~t.alerted,
                                  missed_fraud_inr=lambda t: np.where(t.confirmed_fraud & ~t.alerted, t.amount_inr, 0.0))
    agg = tx.groupby(["feed", "hour"]).agg(loaded=("row_id", "size"), unique_refs=("txn_ref", "nunique"),
                                           alerts=("alerted", "sum"), missed_alerts=("missed", "sum"),
                                           missed_fraud=("missed_fraud_inr", lambda s: int((s > 0).sum())),
                                           missed_fraud_inr=("missed_fraud_inr", "sum")).reset_index()
    jobs = d["job_runs"].assign(hour=lambda j: pd.to_datetime(j.scheduled_at) - pd.Timedelta(hours=1))[["feed", "hour", "lag_min"]]
    h = (d["feed_manifest"].merge(agg, on=["feed", "hour"], how="left").merge(jobs, on=["feed", "hour"], how="left")
         .fillna({"loaded": 0, "unique_refs": 0, "alerts": 0, "missed_alerts": 0, "missed_fraud": 0, "missed_fraud_inr": 0.0})
         .sort_values(["feed", "hour"]).reset_index(drop=True))
    h["missing_records"] = (h.source_count - h.unique_refs).clip(lower=0)
    h["duplicate_records"] = h.loaded - h.unique_refs
    h["late_alerts"] = np.where(h.lag_min > SLA_LAG_MIN, h.alerts, 0)
    g = h.groupby("feed")
    roll = lambda col, w: g[col].transform(lambda s: s.rolling(w, min_periods=1).sum())  # noqa: E731
    h["completeness_6h"] = roll("loaded", 6) / roll("source_count", 6).replace(0, np.nan)
    h["alert_rate_24h"] = roll("alerts", 24) / roll("loaded", 24).replace(0, np.nan)
    h["lag_over_30"] = (h.lag_min - 30).clip(lower=0)  # normal run-time jitter is noise, not signal
    h[FEATURES] = h[FEATURES].fillna(g[FEATURES].transform("median"))
    return h


def score(h: pd.DataFrame, seed: int = 0) -> pd.DataFrame:
    """Isolation Forest per feed. `pct` = how unusual the hour is within its feed (100 = most unusual)."""
    out = []
    for _, f in h.groupby("feed"):
        f = f.copy()
        model = IsolationForest(n_estimators=200, random_state=seed).fit(f[FEATURES])
        f["anomaly"] = -model.score_samples(f[FEATURES])
        f["pct"] = f.anomaly.rank(pct=True) * 100
        out.append(f)
    return pd.concat(out).sort_index()


def rule_flags(h: pd.DataFrame) -> pd.Series:
    """Baseline: the static thresholds a team would set by hand."""
    med = h.groupby("feed").alert_rate_24h.transform("median")
    return (h.completeness_6h < 0.95) | (h.completeness_6h > 1.05) | (h.lag_min > SLA_LAG_MIN) | (h.alert_rate_24h < 0.4 * med)


def breach_window(f: pd.DataFrame, detected_hour, flag_pct=DEFAULT_FLAG_PCT, gap=6):
    """The flagged run of hours nearest the detection time (within `gap` hours either side), allowing gaps of
    up to `gap` hours inside the run.
    f: one feed's hourly rows in time order. Returns (start, end) timestamps or None."""
    flags = (f.pct >= 100 - flag_pct).to_numpy()
    hours = f.hour.reset_index(drop=True)
    i = int(np.searchsorted(hours.to_numpy(), np.datetime64(detected_hour)))
    near = [j for j in sorted(range(i - gap, i + gap + 1), key=lambda j: abs(j - i)) if 0 <= j < len(flags) and flags[j]]
    if not near:
        return None
    s = e = near[0]
    while (back := [j for j in range(max(0, s - gap), s) if flags[j]]):
        s = back[0]
    while (fwd := [j for j in range(e + 1, min(len(flags), e + gap + 1)) if flags[j]]):
        e = fwd[-1]
    return hours[s], hours[e]


# Raw hourly numerator/denominator of each broken metric, used to pin the breach start.
RAW = {"alert_rate_drop": ("alerts", "loaded"), "records_missing": ("loaded", "source_count"),
       "records_duplicated": ("loaded", "source_count"), "job_late": ("lag_min", None)}


def refine_start(f: pd.DataFrame, start, end, sig: str, back_h=48):
    """The rolling features lag the real start. Pick the hour in [start - 48h, end] that best splits the raw
    metric into a before and an after level (a one-split change-point, weighted by volume)."""
    w = f[(f.hour >= start - pd.Timedelta(hours=back_h)) & (f.hour <= end)]
    num, den = RAW[sig]
    n = w[num].to_numpy(float)
    dd = w[den].to_numpy(float) if den else np.ones(len(w))
    best, best_t = 0.0, start
    for k in range(1, len(w)):
        d1, d2 = dd[:k].sum(), dd[k:].sum()
        if d1 == 0 or d2 == 0:
            continue
        gap = abs(n[:k].sum() / d1 - n[k:].sum() / d2) * np.sqrt(d1 * d2 / (d1 + d2))
        if gap > best:
            best, best_t = gap, w.hour.iloc[k]
    return best_t


def signature(f: pd.DataFrame, start, end) -> str:
    """Which metric broke inside the window, compared with the feed's normal level."""
    w = f[(f.hour >= start) & (f.hour <= end)]
    if w.lag_min.median() > SLA_LAG_MIN:
        return "job_late"
    norm = f.completeness_6h.median()
    if w.completeness_6h.mean() < norm - 0.04:
        return "records_missing"
    if w.completeness_6h.mean() > norm + 0.04:
        return "records_duplicated"
    return "alert_rate_drop"


METRIC_OF = {"alert_rate_drop": "alert_rate_24h", "records_missing": "completeness_6h",
             "records_duplicated": "completeness_6h", "job_late": "lag_min"}


DIRECTION = {"alert_rate_drop": -1, "records_missing": -1, "records_duplicated": 1, "job_late": 1}


def level(f: pd.DataFrame, lo, hi, sig: str) -> float:
    """Raw level of the broken metric over [lo, hi), pooled by volume."""
    num, den = RAW[sig]
    w = f[(f.hour >= lo) & (f.hour < hi)]
    d = w[den].sum() if den else len(w)
    return float(w[num].sum() / d) if d else float("nan")


def candidates(changes: pd.DataFrame, f: pd.DataFrame, feed: str, anchor, sig: str, lookback_h=DEFAULT_LOOKBACK_H) -> pd.DataFrame:
    """Logged changes on the feed in [anchor - lookback, anchor + 1h], each tested: can its type move the
    broken metric, and did the metric move the wrong way by over 10% across it (24 h before vs after)?"""
    c = changes[(changes.feed == feed) & (changes.ts >= anchor - pd.Timedelta(hours=lookback_h))
                & (changes.ts <= anchor + pd.Timedelta(hours=1))].copy()
    day = pd.Timedelta(hours=24)
    c["before"] = [level(f, t.floor("h") - day, t.floor("h"), sig) for t in c.ts]
    c["after"] = [level(f, t.ceil("h"), t.ceil("h") + day, sig) for t in c.ts]
    c["shift"] = (c.after - c.before) * DIRECTION[sig]
    c["type_fits"] = c.change_type.isin(SIGNATURES[sig][1])
    c["explains"] = c.type_fits & (c["shift"] > 0.10 * c.before.abs())
    return c.sort_values(["explains", "shift"], ascending=False).reset_index(drop=True)


def blast(f: pd.DataFrame, start, end) -> dict:
    w = f[(f.hour >= start) & (f.hour <= end)]
    return {"hours": int(len(w)), "records_screened": int(w.unique_refs.sum()), "missed_alerts": int(w.missed_alerts.sum()),
            "missed_fraud": int(w.missed_fraud.sum()), "missed_fraud_inr": float(w.missed_fraud_inr.sum()),
            "missing_records": int(w.missing_records.sum()), "duplicate_records": int(w.duplicate_records.sum()),
            "late_alerts": int(w.late_alerts.sum())}


def draft_note(inc, start, end, sig, cause, b) -> str:
    """The RCA note template (drafted with Claude, filled only with computed facts)."""
    cause_line = (f"Cause: change {cause.change_id} ({cause.description}) at {cause.ts:%d %b %H:%M}. "
                  f"Across it the metric moved from {cause.before:.3g} to {cause.after:.3g}."
                  if cause is not None else
                  "Cause: no logged change on this feed explains it. Treat as upstream until the source team confirms.")
    return (f"{inc.incident_id}: {inc.control} breach on the {inc.feed} feed.\n"
            f"What broke: {SIGNATURES[sig][0].lower()}.\n"
            f"Breach window: {start:%d %b %H:00} to {end:%d %b %H:00} ({b['hours']} h); detected {inc.detected_at:%d %b %H:%M}.\n"
            f"{cause_line}\n"
            f"Blast radius: {b['records_screened']} records screened, {b['missed_alerts']} alerts not raised, "
            f"{b['missed_fraud']} confirmed fraud not alerted (INR {b['missed_fraud_inr']:,.0f}), {b['missing_records']} records never loaded, "
            f"{b['duplicate_records']} duplicates, {b['late_alerts']} alerts past SLA.\n"
            f"Corrective action: {inc.corrective_action}. Owner: {inc.owner_team}. Status: {inc.remediation_status}.")


def investigate(d, h, flag_pct=DEFAULT_FLAG_PCT, lookback_h=DEFAULT_LOOKBACK_H) -> list[dict]:
    out = []
    for inc in d["incidents"].itertuples():
        t0 = time.perf_counter()
        f = h[h.feed == inc.feed].sort_values("hour")
        win = breach_window(f, inc.detected_at.floor("h"), flag_pct)
        if win is None:
            out.append({"incident_id": inc.incident_id, "found": False})
            continue
        start, end = win
        sig = signature(f, start, end)
        c = candidates(d["changes"], f, inc.feed, start, sig, lookback_h)  # anchored on the detector's start
        cause = c.iloc[0] if len(c) and c.explains.iloc[0] else None
        start = refine_start(f, start, end, sig)
        if cause is not None:
            start = max(start, cause.ts.ceil("h"))  # a breach can't start before its cause
        b = blast(f, start, end)
        out.append({"incident_id": inc.incident_id, "found": True, "start": start, "end": end, "signature": sig,
                    "cause_change_id": None if cause is None else cause.change_id, "candidates": c, "blast": b,
                    "note": draft_note(inc, start, end, sig, cause, b), "seconds": time.perf_counter() - t0})
    return out


def evaluate(d, h, results) -> dict:
    truth = pd.Series(False, index=h.index)
    for inc in d["incidents"].itertuples():
        truth |= (h.feed == inc.feed) & (h.hour >= inc.true_breach_start) & (h.hour < inc.true_breach_end)

    def prf(flags):
        tp = int((flags & truth).sum())
        lags = []
        for inc in d["incidents"].itertuples():
            m = (h.feed == inc.feed) & (h.hour >= inc.true_breach_start) & (h.hour < inc.true_breach_end) & flags
            lags.append((h[m].hour.min() - inc.true_breach_start).total_seconds() / 3600 if m.any() else None)
        return {"precision": round(tp / max(int(flags.sum()), 1), 3), "recall": round(tp / int(truth.sum()), 3),
                "flagged_hours": int(flags.sum()), "hours_to_first_flag": lags}

    inc = d["incidents"].set_index("incident_id")
    by_id = {r["incident_id"]: r for r in results}
    documented = inc.documented_cause_change_id.fillna("")
    correct = sum(1 for i, r in by_id.items() if r["found"] and (r["cause_change_id"] or "") == documented[i])
    # Baseline: blame the last change on the feed in the 48 h before detection (what a rushed analyst does).
    ch = d["changes"]
    nearest = {i: ch[(ch.feed == r.feed) & (ch.ts <= r.detected_at) & (ch.ts >= r.detected_at - pd.Timedelta(hours=48))]
               .sort_values("ts").change_id.iloc[-1:].tolist() for i, r in inc.iterrows()}
    nearest_correct = sum(1 for i, c in nearest.items() if (c[0] if c else "") == documented[i])
    start_err = [abs((r["start"] - inc.loc[i, "true_breach_start"]).total_seconds() / 3600) for i, r in by_id.items() if r["found"]]
    manual = (inc.rca_documented_at - inc.detected_at).dt.total_seconds() / 3600
    detect_lag = (inc.detected_at - inc.true_breach_start).dt.total_seconds() / 3600
    pipeline_h = max(r["seconds"] for r in results if r["found"]) / 3600 + REVIEW_H

    # What faster RCA would have avoided: breach hours after (detected + review + fix) that ran on in reality.
    avoid = {"hours": 0, "missed_alerts": 0, "missed_fraud": 0, "missed_fraud_inr": 0.0, "missing_records": 0,
             "duplicate_records": 0, "late_alerts": 0}
    breach = {k: 0 for k in avoid}
    for i, r in inc.iterrows():
        f = h[h.feed == r.feed]
        early_fix = (r.detected_at + pd.Timedelta(hours=REVIEW_H + FIX_H)).ceil("h")
        for target, lo in ((avoid, early_fix), (breach, r.true_breach_start)):
            b = blast(f, lo, r.true_breach_end - pd.Timedelta(hours=1))
            for k in target:
                target[k] += b[k]
    return {
        "incidents": len(inc), "causes_correct": correct, "nearest_change_correct": nearest_correct, "breach_start_error_h_max": round(max(start_err), 1),
        "manual_rca_h_median": round(float(manual.median()), 1), "manual_rca_h_by_incident": manual.round(1).tolist(),
        "pipeline_rca_h": round(pipeline_h, 2), "pipeline_seconds_max": round(max(r["seconds"] for r in results if r["found"]), 3),
        "detection_lag_h_median": round(float(detect_lag.median()), 1),
        "model": prf(h.pct >= 100 - DEFAULT_FLAG_PCT), "rules": prf(rule_flags(h)),
        "breach_totals": breach, "avoidable_with_fast_rca": avoid,
        "missed_fraud_inr_per_breach_hour": round(breach["missed_fraud_inr"] / breach["hours"], 0),
    }


def export(d, h, results, metrics):
    (ROOT / "results.json").write_text(json.dumps(metrics, indent=2, default=str))
    # Prototype data: hourly rows per feed plus incidents and changes; the page recomputes from these.
    cols = ["hour", "source_count", "loaded", "alerts", "unique_refs", "completeness_6h", "alert_rate_24h", "lag_min", "pct", "missed_alerts",
            "missed_fraud", "missed_fraud_inr", "missing_records", "duplicate_records", "late_alerts"]
    hours = {feed: f[cols].assign(hour=f.hour.dt.strftime("%Y-%m-%dT%H:00")).round(3).values.tolist() for feed, f in h.groupby("feed")}
    inc = d["incidents"].drop(columns=["true_kind", "true_breach_start", "true_breach_end"]).copy()
    for c in ["detected_at", "rca_documented_at"]:
        inc[c] = inc[c].dt.strftime("%Y-%m-%dT%H:%M")
    payload = {"columns": cols, "hours": hours, "incidents": inc.fillna("").to_dict("records"),
               "changes": d["changes"].assign(ts=d["changes"].ts.dt.strftime("%Y-%m-%dT%H:%M")).to_dict("records"),
               "signatures": {k: {"label": v[0], "types": v[1], "metric": METRIC_OF[k]} for k, v in SIGNATURES.items()},
               "defaults": {"flagPct": DEFAULT_FLAG_PCT, "lookbackH": DEFAULT_LOOKBACK_H, "slaLagMin": SLA_LAG_MIN},
               "direction": DIRECTION, "raw": RAW,
               "metrics": {k: metrics[k] for k in ["manual_rca_h_median", "pipeline_rca_h", "causes_correct", "incidents"]}}
    (ROOT / "app" / "data.js").write_text("window.DATA = " + json.dumps(payload, separators=(",", ":"), default=str) + ";\n")

    # Tableau extracts: one row per incident, one row per feed-hour.
    tab = ROOT / "tableau"
    by_id = {r["incident_id"]: r for r in results}
    rows = []
    for r in d["incidents"].itertuples():
        x = by_id[r.incident_id]
        rows.append({"incident_id": r.incident_id, "feed": r.feed, "control": r.control, "detected_at": r.detected_at,
                     "manual_rca_hours": round((r.rca_documented_at - r.detected_at).total_seconds() / 3600, 1),
                     "breach_start": x.get("start"), "breach_end": x.get("end"), "what_broke": SIGNATURES[x["signature"]][0] if x["found"] else "",
                     "cause_change_id": x.get("cause_change_id") or "No logged change", **(x.get("blast") or {}),
                     "corrective_action": r.corrective_action, "owner_team": r.owner_team, "remediation_status": r.remediation_status})
    pd.DataFrame(rows).to_csv(tab / "incidents_extract.csv", index=False)
    h.drop(columns=["anomaly"]).to_csv(tab / "hourly_extract.csv", index=False)


def chart(d, h, results):
    """Static chart for README and report: INC-01 timeline."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    r = results[0]
    inc = d["incidents"].iloc[0]
    f = h[(h.feed == inc.feed) & (h.hour >= r["start"] - pd.Timedelta(days=2)) & (h.hour <= r["end"] + pd.Timedelta(days=1))]
    fig, ax = plt.subplots(figsize=(8, 2.8), dpi=150)
    ax.plot(f.hour, f.alert_rate_24h * 100, color="#333", lw=1.2)
    ax.axvspan(r["start"], r["end"], color="#d9822b", alpha=0.18, lw=0)
    ch = d["changes"][d["changes"].change_id == r["cause_change_id"]].ts.iloc[0]
    ax.axvline(ch, color="#c23030", lw=1)
    ax.axvline(inc.detected_at, color="#2b6cb0", lw=1, ls="--")
    ax.text(ch, ax.get_ylim()[1] * 0.92, f" {r['cause_change_id']}", color="#c23030", fontsize=8)
    ax.text(inc.detected_at, ax.get_ylim()[1] * 0.80, " detected", color="#2b6cb0", fontsize=8)
    ax.set_ylabel("Alert rate, 24 h (%)", fontsize=8)
    ax.set_title(f"{inc.incident_id} ({inc.feed}): shaded = breach window found by the detector", fontsize=9, loc="left")
    ax.tick_params(labelsize=7)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(ROOT / "report" / "timeline.png")


def main():
    d = load()
    h = score(hourly(d))
    results = investigate(d, h)
    metrics = evaluate(d, h, results)
    export(d, h, results, metrics)
    chart(d, h, results)
    return d, h, results, metrics


if __name__ == "__main__":
    _, _, results, metrics = main()
    for r in results:
        print(r["incident_id"], r.get("start"), r.get("end"), r.get("signature"), r.get("cause_change_id"), r.get("blast"))
    print(json.dumps(metrics, indent=2, default=str))
