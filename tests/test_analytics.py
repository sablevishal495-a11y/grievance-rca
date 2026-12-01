"""Repeat detection, clustering, scoring and spike alerts."""

from datetime import date, timedelta

from app.analytics import analyze, detect_spikes, mark_repeats, week_start
from app.records import RawGrievance, build_record


def make(i, text, created, **overrides):
    """Build an enriched record; ``overrides`` may set block, citizen, closed or category."""
    opts = {"block": "Ashta", "citizen": None, "closed": None, "category": "water_supply"}
    opts.update(overrides)
    status = "closed" if opts["closed"] else "open"
    raw = RawGrievance(
        text,
        "Sehore",
        opts["block"],
        created,
        opts["closed"],
        status,
        False,
        opts["citizen"],
        None,
        opts["category"],
    )
    record, _ = build_record(f"T{i}", raw, "s")
    return record


D0 = date(2026, 9, 1)


def test_same_complainant_within_window_is_repeat():
    """Same complainant within window is repeat."""
    first = make(1, "Handpump broken in Rampur", D0, citizen="c1", closed=D0 + timedelta(days=2))
    second = make(2, "Water problem again please fix", D0 + timedelta(days=10), citizen="c1")
    mark_repeats([second, first], window_days=30, threshold=0.5)
    assert (
        second.is_repeat and second.repeat_of == "T1" and second.repeat_reason == "same_complainant"
    )
    assert first.repeated_after_closure  # closed, then the problem came back
    assert not first.is_repeat


def test_near_duplicate_text_is_repeat_even_from_new_complainant():
    """Near duplicate text is repeat even from new complainant."""
    a = make(1, "हैंडपंप फिर से खराब है रामपुर में", D0, citizen="x")
    b = make(2, "हैंडपंप फिर से खराब है रामपुर", D0 + timedelta(days=3), citizen="y")
    mark_repeats([a, b], 30, 0.5)
    assert b.repeat_reason == "near_duplicate_text"


def test_outside_window_or_other_block_is_not_repeat():
    """Outside window or other block is not repeat."""
    a = make(1, "Handpump broken in Rampur", D0, citizen="c1")
    late = make(2, "Handpump broken in Rampur", D0 + timedelta(days=45), citizen="c1")
    other = make(
        3, "Handpump broken in Rampur", D0 + timedelta(days=2), citizen="c1", block="Budhni"
    )
    mark_repeats([a, late, other], 30, 0.5)
    assert not late.is_repeat and not other.is_repeat


def test_detect_spikes_flags_only_real_spikes():
    """Detect spikes flags only real spikes."""
    assert detect_spikes([0, 1, 0, 1, 0, 1, 0, 0, 10])[0]["week"] == 8
    assert not detect_spikes([5, 6, 5, 6, 5, 6, 5, 6, 6])
    assert not detect_spikes([0, 0, 0, 0, 1])  # variance floor: no alert on a single complaint
    assert not detect_spikes([0, 0, 0, 0, 3])  # below minimum count


def test_cluster_score_is_explainable_and_bounded():
    """Cluster score is explainable and bounded."""
    records = [
        make(
            i,
            "Handpump broken in Rampur",
            D0 + timedelta(days=i),
            citizen="same",
            closed=D0 + timedelta(days=i),
        )
        for i in range(8)
    ]
    analysis = analyze(records, window_days=30, threshold=0.5, min_cluster_size=5)
    (cluster,) = analysis.clusters.values()
    assert cluster.root_cause == "handpump_failure"
    assert cluster.repeat_count == 7
    assert 0 <= cluster.score <= 100
    assert abs(sum(d["contribution"] for d in cluster.drivers) - cluster.score) < 0.5
    assert cluster.drivers[0]["factor"] == "repeat_rate"


def test_week_start_is_monday():
    """Week start is monday."""
    assert week_start(date(2026, 11, 29)).weekday() == 0


def test_empty_analysis():
    """Empty analysis."""
    analysis = analyze([], window_days=30, threshold=0.5, min_cluster_size=5)
    assert not analysis.clusters and not analysis.alerts
