"""End-to-end API behaviour: ranking, alerts, privacy, validation, security, workflows."""

import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.audit import AuditEvent, AuditLog
from app.config import Settings
from app.main import create_app
from app.repository import MemoryRepository, create_repository
from app.schemas import GrievanceIn
from app.security import RateLimiter, client_key

PII = re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)|@example\.com|Sunita Verma|रमेश कुमार")


def test_health_and_security_headers(seeded_client):
    """Health and security headers."""
    response = seeded_client.get("/healthz")
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_dashboard_is_served(seeded_client):
    """Dashboard is served."""
    response = seeded_client.get("/")
    assert response.status_code == 200 and '<html lang="en">' in response.text
    module = seeded_client.get("/static/js/app.js")
    assert module.status_code == 200 and "javascript" in module.headers["content-type"]
    assert 'type="module" src="/static/js/app.js"' in response.text


def test_planted_root_causes_rank_at_top(seeded_client):
    """Planted root causes rank at top."""
    clusters = seeded_client.get("/api/clusters?limit=5").json()
    top = {(c["block"], c["root_cause"]) for c in clusters}
    assert ("Ashta", "handpump_failure") in top
    assert ("Huzur", "drain_blockage") in top
    assert ("Begumganj", "payment_delay") in top
    assert all(c["drivers"] and 0 <= c["score"] <= 100 for c in clusters)


def test_emerging_alert_detected(seeded_client):
    """Emerging alert detected."""
    alerts = seeded_client.get("/api/alerts").json()
    assert any(a["block"] == "Ganjbasoda" and a["root_cause"] == "pipeline_leak" for a in alerts)
    assert all(a["days_to_detect"] <= 7 for a in alerts)


def test_filters_and_overview(seeded_client):
    """Filters and overview."""
    overview = seeded_client.get("/api/overview?district=Sehore").json()
    assert overview["total"] > 0 and 0 < overview["repeat_rate"] < 1
    assert overview["classification_macro_f1"] >= 0.85
    assert len(overview["weeks"]) == len(overview["weekly_total"])
    clusters = seeded_client.get("/api/clusters?department=Revenue").json()
    assert all(c["department"] == "Revenue" for c in clusters)


def test_no_pii_leaks_in_any_output(seeded_client):
    """No pii leaks in any output."""
    ids = [c["id"] for c in seeded_client.get("/api/clusters?limit=200").json()]
    payload = "".join(seeded_client.get(f"/api/clusters/{cid}").text for cid in ids)
    assert ids and not PII.search(payload)
    assert seeded_client.get("/api/overview").json()["redactions"]["PHONE"] > 0


def test_cluster_detail_and_404(seeded_client):
    """Cluster detail and 404."""
    cid = seeded_client.get("/api/clusters?limit=1").json()[0]["id"]
    detail = seeded_client.get(f"/api/clusters/{cid}").json()
    assert detail["samples"] and len(detail["weekly"]) == len(detail["weeks"])
    assert seeded_client.get("/api/clusters/does-not-exist").status_code == 404
    assert seeded_client.get("/api/clusters/BAD!ID").status_code == 422


def test_summary_template_fallback_is_audited(seeded_client):
    """Summary template fallback is audited."""
    cid = seeded_client.get("/api/clusters?limit=1").json()[0]["id"]
    summary = seeded_client.post(f"/api/clusters/{cid}/summary").json()
    assert summary["source"] == "template" and summary["summary_hi"] and summary["evidence"]
    assert "No automated action" in summary["disclaimer"]
    audit = seeded_client.get("/api/audit").json()
    assert audit["chain_valid"] and any(e["event"] == "summary" for e in audit["entries"])


def test_classify_redacts_and_finds_repeats(seeded_client):
    """Classify redacts and finds repeats."""
    text = "हैंडपंप फिर से खराब है, पानी नहीं मिल रहा। फोन 9876543210"
    body = {"text": text, "district": "Sehore"}
    result = seeded_client.post("/api/classify", json=body).json()
    assert result["category"] == "water_supply" and result["root_cause"] == "handpump_failure"
    assert "9876543210" not in result["redacted_text"] and result["redactions"] == {"PHONE": 1}
    assert result["likely_repeat_of"]


def test_input_validation(seeded_client):
    """Input validation."""
    assert seeded_client.post("/api/classify", json={"text": "x" * 2001}).status_code == 422
    assert (
        seeded_client.post("/api/classify", json={"text": "ok text", "extra": 1}).status_code == 422
    )
    bad = {
        "grievances": [
            {"text": "pipe leak", "district": "Atlantis", "block": "X", "created_at": "2026-11-01"}
        ]
    }
    assert seeded_client.post("/api/grievances", json=bad).status_code == 422


def test_review_feedback_loop_relabels_cluster(client):
    """Review feedback loop relabels cluster."""
    cluster = next(
        c
        for c in client.get("/api/clusters?limit=200").json()
        if c["root_cause"] == "handpump_failure" and c["block"] == "Ashta"
    )
    response = client.post(
        "/api/reviews",
        json={
            "cluster_id": cluster["id"],
            "decision": "reject",
            "corrected_root_cause": "irregular_supply",
            "reviewer_role": "District Nodal Officer",
            "note": "Field visit: supply timing issue. Call 9876543210",
        },
    )
    assert response.status_code == 201
    review = response.json()
    assert review["relabelled_records"] == cluster["count"] and "[PHONE]" in review["note"]
    ids = {c["id"] for c in client.get("/api/clusters?limit=200").json()}
    assert cluster["id"] not in ids and "sehore--ashta--water_supply--irregular_supply" in ids
    assert (
        client.post(
            "/api/reviews",
            json={
                "cluster_id": "sehore--ashta--water_supply--irregular_supply",
                "decision": "accept",
                "reviewer_role": "District Nodal Officer",
            },
        ).status_code
        == 201
    )
    overview = client.get("/api/overview").json()
    assert overview["review_acceptance_rate"] == 0.5


def test_invalid_correction_rejected(client):
    """Invalid correction rejected."""
    cid = client.get("/api/clusters?limit=1").json()[0]["id"]
    response = client.post(
        "/api/reviews",
        json={
            "cluster_id": cid,
            "decision": "reject",
            "corrected_root_cause": "potholes",
            "reviewer_role": "Officer",
        },
    )
    assert response.status_code == 422


def test_intervention_lifecycle_and_impact(client):
    """Intervention lifecycle and impact."""
    cid = client.get("/api/clusters?limit=1").json()[0]["id"]
    created = client.post(
        "/api/interventions",
        json={
            "cluster_id": cid,
            "action": "Monthly preventive maintenance",
            "owner_role": "Executive Engineer, PHED",
            "start_date": "2026-11-01",
            "due_date": "2026-12-15",
        },
    )
    assert created.status_code == 201
    item = created.json()
    assert item["status"] == "planned" and item["impact"]["before_per_week"] is not None
    assert (
        client.patch(f"/api/interventions/{item['id']}", json={"status": "done"}).json()["status"]
        == "done"
    )
    assert client.get("/api/overview").json()["action_closure_rate"] == 1.0
    assert client.patch("/api/interventions/abc123", json={"status": "done"}).status_code == 404
    bad_dates = {
        "cluster_id": cid,
        "action": "Something useful",
        "owner_role": "Officer",
        "start_date": "2026-11-10",
        "due_date": "2026-11-01",
    }
    assert client.post("/api/interventions", json=bad_dates).status_code == 422


INGEST_BODY = {
    "grievances": [
        {
            "text": "Transformer burnt, call 9876543210",
            "district": "Indore",
            "block": "Mhow",
            "created_at": "2026-11-28",
            "citizen_ref": "CMH-123",
            "category": "electricity",
        }
    ]
}


def test_ingest_requires_configured_token(client):
    """Ingest requires configured token."""
    assert (
        client.post("/api/grievances", json=INGEST_BODY).status_code == 403
    )  # no INGEST_TOKEN set


def test_ingest_with_token():
    """Ingest with token."""
    with TestClient(
        create_app(Settings(hash_salt="s", ingest_token="t0ken", rate_limit_per_minute=1000))
    ) as c:
        assert (
            c.post(
                "/api/grievances", json=INGEST_BODY, headers={"Authorization": "Bearer wrong"}
            ).status_code
            == 401
        )
        before = c.get("/api/overview").json()["total"]
        response = c.post(
            "/api/grievances", json=INGEST_BODY, headers={"Authorization": "Bearer t0ken"}
        )
        assert response.status_code == 201 and response.json()["redactions"]["redacted_phone"] == 1
        assert c.get("/api/overview").json()["total"] == before + 1


def test_speech_transcripts_need_consent():
    """Speech transcripts need consent."""
    base = {"text": "pipe leak", "district": "Indore", "block": "Mhow", "created_at": "2026-11-01"}
    assert GrievanceIn(**base).source == "typed"
    assert GrievanceIn(**base, source="speech_transcript", speech_consent=True)
    with pytest.raises(ValueError, match="consent"):
        GrievanceIn(**base, source="speech_transcript")


def test_capacity_limits():
    """Capacity limits."""
    settings = Settings(
        hash_salt="s",
        max_officer_docs=10,
        max_records=1072,
        ingest_token="t",
        rate_limit_per_minute=1000,
    )
    with TestClient(create_app(settings)) as c:
        cid = c.get("/api/clusters?limit=1").json()[0]["id"]
        body = {"cluster_id": cid, "decision": "accept", "reviewer_role": "Officer"}
        codes = [c.post("/api/reviews", json=body).status_code for _ in range(11)]
        assert codes[:10] == [201] * 10 and codes[10] == 507
        # seed data (1,072) fills max_records exactly, so any further ingest is refused
        assert (
            c.post(
                "/api/grievances", json=INGEST_BODY, headers={"Authorization": "Bearer t"}
            ).status_code
            == 507
        )


def test_docs_page_gets_scoped_csp(seeded_client):
    """Docs page gets scoped csp."""
    docs = seeded_client.get("/docs")
    assert docs.status_code == 200 and "cdn.jsdelivr.net" in docs.headers["content-security-policy"]
    assert "jsdelivr" not in seeded_client.get("/").headers["content-security-policy"]


def test_rate_limit_and_body_limit():
    """Rate limit and body limit."""
    app = create_app(
        Settings(
            hash_salt="s", seed_sample_data=False, rate_limit_per_minute=2, max_body_bytes=2048
        )
    )
    with TestClient(app) as c:
        codes = [c.post("/api/classify", json={"text": "pipe leak"}).status_code for _ in range(3)]
        assert codes == [200, 200, 429]
        assert c.get("/api/meta").status_code == 200  # reads are not rate limited
    with TestClient(
        create_app(Settings(hash_salt="s", seed_sample_data=False, max_body_bytes=2048))
    ) as c:
        assert c.post("/api/classify", json={"text": "x" * 3000}).status_code == 413


def test_rate_limiter_window():
    """Rate limiter window."""
    limiter = RateLimiter(limit=1, window_seconds=10)
    assert (
        limiter.allow("a", now=0) and not limiter.allow("a", now=5) and limiter.allow("a", now=11)
    )


def test_audit_chain_detects_tampering():
    """Audit chain detects tampering."""
    log = AuditLog()
    log.record(AuditEvent("x", "s", "system", "t", output_payload={"a": 1}))
    log.record(AuditEvent("y", "s", "system", "t"))
    assert log.verify()
    log._entries[0]["subject"] = "tampered"  # pylint: disable=protected-access  # simulate tampering
    assert not log.verify()


def test_map_is_block_level_with_alerts(seeded_client):
    """Map is block level with alerts."""
    blocks = seeded_client.get("/api/map").json()
    assert len(blocks) == 19 and all(
        set(b) >= {"lat", "lon", "count", "repeat_rate"} for b in blocks
    )
    ganj = next(b for b in blocks if b["block"] == "Ganjbasoda")
    assert ganj["alert"] and ganj["top_cluster_id"]
    filtered = seeded_client.get("/api/map?department=Revenue").json()
    assert sum(b["count"] for b in filtered) < sum(b["count"] for b in blocks)


def test_meta_and_metrics(seeded_client):
    """Meta and metrics."""
    meta = seeded_client.get("/api/meta").json()
    assert meta["shadow_mode"] is True and meta["storage_backend"] == "memory"
    assert "No automated action" in meta["disclaimer"] and len(meta["districts"]) == 5
    metrics = seeded_client.get("/api/metrics/classification").json()
    assert metrics["macro_f1"] >= 0.85 and metrics["samples"] > 1000


def test_memory_repository_update_missing():
    """Memory repository update missing."""
    repo = MemoryRepository()
    assert repo.update("c", "missing", {"a": 1}) is None
    repo.add("c", "1", {"created_at": "2026"})
    assert repo.update("c", "1", {"a": 1}) == {"created_at": "2026", "a": 1}
    assert create_repository(False, None).backend == "memory"


def test_client_key_trusts_vercel_header_only_on_vercel(monkeypatch):
    """Client key trusts vercel header only on vercel."""

    request = SimpleNamespace(
        headers={"x-vercel-forwarded-for": "1.2.3.4"}, client=SimpleNamespace(host="10.0.0.1")
    )
    monkeypatch.delenv("VERCEL", raising=False)
    assert client_key(request) == "10.0.0.1"  # spoofable header ignored off-Vercel
    monkeypatch.setenv("VERCEL", "1")
    assert client_key(request) == "1.2.3.4"


def test_unexpected_errors_return_safe_json(monkeypatch):
    """Unexpected errors return safe json."""
    app = create_app(Settings(hash_salt="s", seed_sample_data=False))

    def boom(*_args, **_kwargs):
        raise KeyError("secret internal detail")

    monkeypatch.setattr(app.state.service, "overview", boom)
    with TestClient(app, raise_server_exceptions=False) as c:
        response = c.get("/api/overview")
    assert response.status_code == 500
    body = response.json()
    assert body["error_type"] == "KeyError" and len(body["error_id"]) == 12
    assert "secret" not in response.text
