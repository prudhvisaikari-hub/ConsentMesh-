from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.services.dashboard import suppress_counts


def test_suppress_counts_primary_and_complementary():
    # Two small cells -> both suppressed
    res = suppress_counts({"access": 2, "cost": 3, "trust": 10}, k=5)
    assert res == {"access": "<5", "cost": "<5", "trust": 10}

    # Single small cell -> complementary suppression hides smallest >= 5 cell too
    res2 = suppress_counts({"access": 2, "cost": 6, "trust": 10}, k=5)
    assert res2 == {"access": "<5", "cost": "<5", "trust": 10}

    # All >= 5 -> nothing suppressed
    res3 = suppress_counts({"access": 5, "cost": 7, "trust": 9}, k=5)
    assert res3 == {"access": 5, "cost": 7, "trust": 9}


def test_suppression_k_cannot_be_lowered():
    with pytest.raises(ValidationError):
        Settings(suppression_k=4)


def test_dashboard_endpoint_suppresses_small_counts(test_env):
    c = test_env["client"]
    analyst = test_env["login"]("analyst")
    c.post(
        "/api/records",
        headers=analyst,
        json={
            "id": "r-d1",
            "subject_id": "s1",
            "body": "synthetic",
            "allowed_purposes": ["research"],
            "allowed_roles": ["analyst"],
        },
    )
    dash = c.get("/api/dashboard/summary", headers=analyst)
    assert dash.status_code == 200
    assert dash.json()["records"]["total"] == "<5"
    assert dash.json()["records"]["active"] == "<5"
