"""Local synthetic demo server launcher for Phase 4 browser inspection."""
from __future__ import annotations

import base64
import os
import secrets
from pathlib import Path

import uvicorn

from app.config import Settings
from app.db.seed import seed_synthetic_users
from app.main import create_app
from app.services import claims as claim_svc
from app.services import records as record_svc


def build_demo_app():
    data_dir = Path(__file__).resolve().parent / ".dev_data"
    data_dir.mkdir(exist_ok=True)
    db_path = data_dir / "consentmesh_demo.db"
    anchor_path = data_dir / "ledger_anchor.json"
    kek = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    if db_path.exists():
        db_path.unlink()
    if anchor_path.exists():
        anchor_path.unlink()

    settings = Settings(
        env="development",
        database_url=f"sqlite:///{db_path.as_posix()}",
        jwt_secret=os.environ.get("CONSENTMESH_JWT_SECRET", secrets.token_urlsafe(32)),
        kek_b64=os.environ.get("CONSENTMESH_KEK_B64", kek),
        ledger_anchor_path=str(anchor_path),
        cookie_secure=False,
        cors_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    )
    app = create_app(settings)
    with app.state.session_factory() as s:
        seed_synthetic_users(s, password="synthetic-pass-123")
        s.flush()
        samples = [
            (
                "r-01",
                "sub-01",
                "The clinic is two buses away from our lane. Distance makes regular checkups hard to keep.",
                ["analyst", "expert", "community_reviewer"],
                "access",
                "Clinic requires two buses to reach.",
                "The clinic is two buses away from our lane.",
            ),
            (
                "r-02",
                "sub-02",
                "The consultation fee is more than our household can manage this month.",
                ["analyst", "expert", "community_reviewer"],
                "cost",
                "Consultation fee exceeds monthly household budget.",
                "The consultation fee is more than our household can manage",
            ),
            (
                "r-03",
                "sub-03",
                "The staff do not listen to our questions when the clinic is crowded.",
                ["analyst", "expert", "community_reviewer"],
                "trust",
                "Residents report staff not listening during crowded hours.",
                "The staff do not listen to our questions",
            ),
            (
                "r-04",
                "sub-04",
                "I trust the community health worker who visits our street every Tuesday.",
                ["analyst", "expert", "community_reviewer"],
                "trust",
                "Strong trust expressed in visiting community health worker.",
                "I trust the community health worker",
            ),
            (
                "r-05",
                "sub-05",
                "I cannot afford the prescribed medicines after paying for travel.",
                ["analyst", "expert", "community_reviewer"],
                "cost",
                "Medicine costs create a barrier after travel expenses.",
                "I cannot afford the prescribed medicines",
            ),
            (
                "r-06",
                "sub-06",
                "The clinic is close enough to walk when the morning heat is low.",
                ["analyst", "expert", "community_reviewer"],
                "access",
                "Walkable distance reported under cooler morning conditions.",
                "The clinic is close enough to walk",
            ),
            (
                "r-07",
                "sub-07",
                "Medicine fee waivers were not explained clearly during intake.",
                ["analyst", "expert", "community_reviewer"],
                "cost",
                "Fee waiver process unclear at intake.",
                "Medicine fee waivers were not explained clearly",
            ),
            (
                "r-08",
                "sub-08",
                "Transport cost and bus wait times both add up for caregivers.",
                ["analyst", "expert", "community_reviewer"],
                "cost",
                "Caregivers face combined transport cost and wait times.",
                "Transport cost and bus wait times both add up",
            ),
            (
                "r-09",
                "sub-09",
                "The evening bus service stops early, limiting clinic access for shift workers.",
                ["analyst", "expert", "community_reviewer"],
                "cost",
                "Early bus cutoff impacts shift-worker visit costs and access.",
                "The evening bus service stops early",
            ),
        ]
        created_ids: dict[str, int] = {}
        for rid, sid, body, roles, theme, ctext, excerpt in samples:
            record_svc.ingest_record(
                s,
                kek=settings.kek_bytes(),
                anchor_path=settings.ledger_anchor_path,
                actor_id="seed-analyst",
                actor_role="analyst",
                record_id=rid,
                subject_id=sid,
                body=body,
                allowed_purposes=["research"],
                allowed_roles=roles,
                is_synthetic=True,
            )
            start = body.index(excerpt)
            disagrees = created_ids.get("r-03") if rid == "r-04" else None
            cl = claim_svc.create_claim(
                s,
                anchor_path=settings.ledger_anchor_path,
                actor_id="seed-analyst",
                actor_role="analyst",
                record_id=rid,
                purpose="research",
                theme=theme,
                claim_text=ctext,
                source_start=start,
                source_end=start + len(excerpt),
                source_excerpt=excerpt,
                agent="coding",
                model_version="ollama:qwen2.5:3b",
                prompt_version="coding-v1.2",
                disagrees_with_claim_id=disagrees,
            )
            created_ids[rid] = cl.id
        s.commit()
    return app


if __name__ == "__main__":
    uvicorn.run(build_demo_app(), host="127.0.0.1", port=8000)
