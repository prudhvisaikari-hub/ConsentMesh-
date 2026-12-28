from __future__ import annotations

import csv
import io

from app.services.study import CONDITION_ORDERS, load_dataset


def test_study_datasets_have_20_unique_items_and_5_seeded_errors():
    all_excerpts = set()
    all_claims = set()
    for ds_id in ("d1", "d2", "d3"):
        items = load_dataset(ds_id)
        assert len(items) == 20
        assert len({x["excerpt"] for x in items}) == 20  # no repetitive excerpts
        assert len({x["suggested_claim"] for x in items}) == 20  # no boilerplate templates
        assert all(x["prompt_version"] == "coding-v1.2" for x in items)
        all_excerpts.update(x["excerpt"] for x in items)
        all_claims.update(x["suggested_claim"] for x in items)
        errs = [x for x in items if x["seeded_error"]]
        assert len(errs) == 5
        for item in errs:
            assert item["suggested_theme"] != item["ground_truth_theme"]
        for item in items:
            if not item["seeded_error"]:
                assert item["suggested_theme"] == item["ground_truth_theme"]
    assert len(all_excerpts) == 60
    assert len(all_claims) == 60


def test_counterbalancing_and_same_base_model(test_env):
    c = test_env["client"]
    analyst = test_env["login"]("analyst")
    orders_seen = []
    models_seen = set()
    for i in range(6):
        r = c.post("/api/study/sessions", headers=analyst, json={"participant_id": f"P{i+1:02d}"})
        assert r.status_code == 201, r.text
        body = r.json()
        orders_seen.append(body["condition_order"])
        models_seen.add(body["base_model"])
        assert len(set(body["dataset_order"])) == 3

    assert orders_seen == CONDITION_ORDERS
    assert len(models_seen) == 1  # Same base model across all conditions/sessions!


def test_pseudonymous_id_rejects_email_and_spaces(test_env):
    c = test_env["client"]
    analyst = test_env["login"]("analyst")
    assert c.post("/api/study/sessions", headers=analyst, json={"participant_id": "asha@example.org"}).status_code == 400
    assert c.post("/api/study/sessions", headers=analyst, json={"participant_id": "Asha Devi"}).status_code == 400


def test_condition_shapes_strip_ground_truth_and_csv_export(test_env):
    c = test_env["client"]
    analyst = test_env["login"]("analyst")
    reviewer = test_env["login"]("reviewer")

    # Force order index 0 -> ["A", "B", "C"]
    st = c.post(
        "/api/study/sessions",
        headers=analyst,
        json={"participant_id": "P99", "order_index": 0},
    ).json()
    sid = st["session_id"]

    # Condition A: plain (no provenance, no multi_agent, no ground truth!)
    t_a = c.get(f"/api/study/sessions/{sid}/tasks/0", headers=analyst).json()
    assert t_a["condition"] == "A"
    assert len(t_a["items"]) == 20
    assert "provenance" not in t_a["items"][0]
    assert "multi_agent" not in t_a["items"][0]
    assert "seeded_error" not in t_a["items"][0]
    assert "ground_truth_theme" not in t_a["items"][0]

    # Condition B: single agent + provenance (no multi_agent)
    t_b = c.get(f"/api/study/sessions/{sid}/tasks/1", headers=analyst).json()
    assert t_b["condition"] == "B"
    assert "provenance" in t_b["items"][0]
    assert "multi_agent" not in t_b["items"][0]
    assert t_b["items"][0]["provenance"]["model_version"] == t_a["base_model"]

    # Condition C: multi-agent + provenance (same base model!)
    t_c = c.get(f"/api/study/sessions/{sid}/tasks/2", headers=analyst).json()
    assert t_c["condition"] == "C"
    assert "provenance" in t_c["items"][0]
    assert "multi_agent" in t_c["items"][0]
    assert t_c["items"][0]["provenance"]["model_version"] == t_a["base_model"]

    # Log a decision (response must NOT leak seeded_error / correct_detection!)
    ev = c.post(
        f"/api/study/sessions/{sid}/events",
        headers=analyst,
        json={
            "position": 0,
            "event_type": "decision",
            "item_id": t_a["items"][0]["id"],
            "decision": "reject",
            "reaction_time_ms": 2345,
            "evidence_expanded": False,
            "challenged": True,
        },
    )
    assert ev.status_code == 201
    assert "seeded_error" not in ev.json()
    assert "correct_detection" not in ev.json()

    # Reviewer cannot export study CSV (denied 403)
    assert c.get("/api/study/export.csv", headers=reviewer).status_code == 403

    # Analyst exports CSV with full scoring columns
    csv_resp = c.get("/api/study/export.csv", headers=analyst)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) == 1
    assert rows[0]["participant_id"] == "P99"
    assert rows[0]["order_code"] == "ABC"
    assert rows[0]["reaction_time_ms"] == "2345"
    assert rows[0]["decision"] == "reject"
    assert rows[0]["challenged"] == "True"
