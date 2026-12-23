"""Runnable CLI demo: upload -> claim -> approved export -> consent withdrawal -> ledger verify.

Usage (against a running ConsentMesh API started via Docker Compose or backend/run_dev.py):
    python scripts/demo_lifecycle.py --base-url http://127.0.0.1:8080
"""
from __future__ import annotations

import argparse
import secrets

import httpx


def login(client: httpx.Client, username: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--password", default="synthetic-pass-123")
    args = parser.parse_args()

    rid = f"demo-{secrets.token_hex(3)}"
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=15.0) as c:
        analyst = login(c, "analyst", args.password)
        expert = login(c, "expert", args.password)
        admin = login(c, "admin", args.password)

        print(f"1) Uploading synthetic record {rid}...")
        c.post(
            "/api/records",
            headers=analyst,
            json={
                "id": rid,
                "subject_id": f"sub-{rid}",
                "body": "The evening bus stops before clinic hours end. Contact demo@example.org.",
                "allowed_purposes": ["research"],
                "allowed_roles": ["analyst", "expert", "community_reviewer"],
                "is_synthetic": True,
            },
        ).raise_for_status()

        print("2) Proposing span-grounded claim & accepting as expert...")
        cl = c.post(
            "/api/claims",
            headers=analyst,
            json={
                "record_id": rid,
                "purpose": "research",
                "theme": "access",
                "claim_text": "Evening bus cutoff limits clinic access.",
                "source_start": 0,
                "source_end": 47,
                "source_excerpt": "The evening bus stops before clinic hours end.",
                "agent": "coding",
                "model_version": "ollama:[PENDING]",
                "prompt_version": "coding-v1.0",
            },
        )
        cl.raise_for_status()
        cid = cl.json()["id"]
        c.post(f"/api/claims/{cid}/decide", headers=expert, json={"purpose": "research", "decision": "accept"}).raise_for_status()

        print("3) Requesting export (analyst) & approving (expert)...")
        exp = c.post("/api/exports", headers=analyst, json={"purpose": "research"})
        exp.raise_for_status()
        eid = exp.json()["id"]
        c.post(f"/api/exports/{eid}/approve", headers=expert).raise_for_status()
        before = c.get(f"/api/exports/{eid}/download", headers=analyst).json()
        print(f"   Export before withdrawal: {len(before['items'])} item(s)")

        print("4) Withdrawing consent (admin — crypto-shredding body & DEK)...")
        c.post(f"/api/records/{rid}/revoke", headers=admin, json={"reason": "demo_withdrawal"}).raise_for_status()

        read_after = c.get(f"/api/records/{rid}?purpose=research", headers=analyst)
        after = c.get(f"/api/exports/{eid}/download", headers=analyst).json()
        print(f"   Read after withdrawal HTTP status: {read_after.status_code} (expected 403)")
        print(f"   Export after withdrawal: omitted_due_to_consent={after['omitted_due_to_consent']}")

        lv = c.get("/api/ledger/verify", headers=admin).json()
        print(f"5) Ledger verification: valid={lv['valid']}, entries={lv['entries']}, head_seq={lv['head_seq']}")


if __name__ == "__main__":
    main()
