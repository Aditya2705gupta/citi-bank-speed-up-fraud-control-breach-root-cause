"""The pipeline on the main data and on three scenarios built to differ from it (see PLAN.md)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import rca  # noqa: E402
from generate_dataset import generate  # noqa: E402


def run(tmp_path, **kw):
    generate(out=tmp_path, **kw)
    d = rca.load(tmp_path)
    h = rca.score(rca.hourly(d))
    return d, h, {r["incident_id"]: r for r in rca.investigate(d, h)}


@pytest.fixture(scope="module")
def main_run():
    generate()
    d, h, results, metrics = rca.main()
    return d, h, {r["incident_id"]: r for r in results}, metrics


def test_main_data_every_cause_found(main_run):
    d, _, results, m = main_run
    assert m["causes_correct"] == len(d["incidents"]) == 6
    assert m["nearest_change_correct"] < m["causes_correct"]  # the naive heuristic is worse
    assert m["breach_start_error_h_max"] <= 12  # within the default 24 h change lookback


def test_main_data_blast_radius_matches_breach_type(main_run):
    _, _, r, m = main_run
    assert r["INC-04"]["signature"] == "records_duplicated" and r["INC-04"]["blast"]["duplicate_records"] > 0
    assert r["INC-01"]["signature"] == "alert_rate_drop" and r["INC-01"]["blast"]["missed_alerts"] > 0
    assert r["INC-03"]["signature"] == "job_late" and r["INC-03"]["blast"]["late_alerts"] > 0
    assert m["manual_rca_h_median"] > m["pipeline_rca_h"]


def test_scenario_breach_with_no_logged_change(tmp_path):
    """A feed outage with only a harmless patch nearby: say 'no logged change', don't blame the patch."""
    inc = dict(feed="payments", kind="feed_outage", start_h=10 * 24 + 11, change_lead_h=None, detect_h=1, rca_h=20, decoy=True)
    _, _, r = run(tmp_path, seed=7, days=20, incidents=[inc], noise_changes=0)
    assert r["INC-01"]["found"] and r["INC-01"]["signature"] == "records_missing"
    assert r["INC-01"]["cause_change_id"] is None
    assert "no logged change" in r["INC-01"]["note"]


def test_scenario_decoy_change_closer_than_cause(tmp_path):
    """A rule change 6 h before the breach, a harmless patch 1 h before, plus noise: pick the rule change.
    On this low-volume feed the alert-rate drop is only visible ~27 h in; detected earlier, the pipeline
    reports 'not found' instead of guessing (README, Limitations)."""
    inc = dict(feed="swift", kind="rule_config", start_h=12 * 24 + 9, change_lead_h=6, detect_h=20, rca_h=30, decoy=True)
    _, _, r = run(tmp_path / "early", seed=11, days=25, incidents=[inc], noise_changes=10)
    assert not r["INC-01"]["found"]
    _, _, r = run(tmp_path / "late", seed=11, days=25, incidents=[{**inc, "detect_h": 30}], noise_changes=10)
    assert r["INC-01"]["signature"] == "alert_rate_drop"
    assert r["INC-01"]["cause_change_id"] == "CHG-01"


def test_scenario_two_feeds_break_at_once(tmp_path):
    """Overlapping breaches on two feeds: each incident keeps its own cause and its own blast radius."""
    incs = [dict(feed="cards", kind="feed_truncation", start_h=8 * 24 + 14, change_lead_h=1, detect_h=2, rca_h=15, decoy=False),
            dict(feed="payments", kind="job_delay", start_h=8 * 24 + 16, change_lead_h=1, detect_h=4, rca_h=10, decoy=False)]
    _, _, r = run(tmp_path, seed=3, days=20, incidents=incs, noise_changes=5)
    assert (r["INC-01"]["cause_change_id"], r["INC-01"]["signature"]) == ("CHG-01", "records_missing")
    assert (r["INC-02"]["cause_change_id"], r["INC-02"]["signature"]) == ("CHG-02", "job_late")
    assert r["INC-01"]["blast"]["late_alerts"] == 0 and r["INC-02"]["blast"]["missing_records"] == 0
