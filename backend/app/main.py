"""ConsentMesh FastAPI application factory and routers."""
from __future__ import annotations

import secrets
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.ollama_client import LocalModelError, OllamaClient
from app.agents.privacy_guardian import build_combined_audit_report, inspect_and_redact
from app.agents.state_machine import AgentStateMachine
from app.config import Settings, get_settings
from app.db.models import ExportBatch, LedgerEntry, User
from app.db.session import build_engine, init_schema, make_session_factory, set_rls_context
from app.deps import CurrentUser, get_app_settings, get_current_user, get_db
from app.ledger.chain import append_ledger, verify_ledger
from app.security.auth import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    create_access_token,
    hash_password,
    verify_password,
)
from app.security.rbac import ALL_ROLES, AccessDenied, require_permission
from app.services import claims as claim_svc
from app.services import dashboard as dash_svc
from app.services import exports as export_svc
from app.services import records as record_svc
from app.services import study as study_svc


class LoginRequest(BaseModel):
    username: str
    password: str


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8, max_length=128)
    role: str


class IngestRecordRequest(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    subject_id: str = Field(min_length=1, max_length=64)
    body: str = Field(min_length=1)
    allowed_purposes: list[str]
    allowed_roles: list[str]
    expires_days: int = Field(default=365, ge=-365, le=3650)
    is_synthetic: bool = True


class RevokeRequest(BaseModel):
    reason: str = "consent_withdrawn"


class ProposeClaimRequest(BaseModel):
    record_id: str
    purpose: str
    theme: str
    claim_text: str
    source_start: int
    source_end: int
    source_excerpt: str
    agent: str = "coding"
    model_version: str = "[PENDING]"
    prompt_version: str = "v1.0"
    disagrees_with_claim_id: int | None = None


class DecideClaimRequest(BaseModel):
    purpose: str
    decision: str  # accept | edit | reject
    edited_text: str | None = None
    rationale: str | None = None


class ChallengeClaimRequest(BaseModel):
    purpose: str
    reason: str


class ExportRequestBody(BaseModel):
    purpose: str


class AgentRunRequest(BaseModel):
    purpose: str


class PrivacyAuditRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


class StudyStartRequest(BaseModel):
    participant_id: str = Field(min_length=2, max_length=24)
    order_index: int | None = None


class StudyEventRequest(BaseModel):
    position: int = Field(ge=0, le=2)
    event_type: str
    item_id: str | None = None
    decision: str | None = None
    reaction_time_ms: int | None = Field(default=None, ge=0, le=3600000)
    evidence_expanded: bool = False
    challenged: bool = False


def _handle_denied(exc: AccessDenied) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=exc.reason)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    engine = build_engine(cfg.database_url)
    init_schema(engine)
    session_factory = make_session_factory(engine)

    app = FastAPI(title="ConsentMesh API", version="0.1.0")
    app.state.settings = cfg
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.llm_client = None  # Defaults to local OllamaClient at request time

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "consentmesh-api"}

    # --- Auth ---
    @app.post("/api/auth/login")
    def login(
        body: LoginRequest,
        response: Response,
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        user = db.execute(select(User).where(User.username == body.username)).scalar_one_or_none()
        if user is None or not user.is_active or not verify_password(body.password, user.password_hash):
            append_ledger(
                db,
                actor_id=body.username[:64],
                actor_role="anonymous",
                action="login_denied",
                object_type="user",
                object_id=body.username[:64],
                anchor_path=s.ledger_anchor_path,
            )
            db.commit()
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")

        token, csrf = create_access_token(
            s.jwt_secret, user.id, user.username, user.role, s.jwt_expire_minutes
        )
        response.set_cookie(
            SESSION_COOKIE_NAME,
            token,
            httponly=True,
            samesite="lax",
            secure=s.cookie_secure,
            max_age=s.jwt_expire_minutes * 60,
        )
        response.set_cookie(
            CSRF_COOKIE_NAME,
            csrf,
            httponly=False,
            samesite="lax",
            secure=s.cookie_secure,
            max_age=s.jwt_expire_minutes * 60,
        )
        append_ledger(
            db,
            actor_id=user.id,
            actor_role=user.role,
            action="login",
            object_type="user",
            object_id=user.id,
            anchor_path=s.ledger_anchor_path,
        )
        return {
            "access_token": token,
            "csrf_token": csrf,
            "user": {"id": user.id, "username": user.username, "role": user.role},
        }

    @app.post("/api/auth/logout")
    def logout(response: Response) -> dict[str, bool]:
        response.delete_cookie(SESSION_COOKIE_NAME)
        response.delete_cookie(CSRF_COOKIE_NAME)
        return {"ok": True}

    @app.get("/api/auth/me")
    def me(user: CurrentUser = Depends(get_current_user)) -> dict[str, str]:
        return {"id": user.id, "username": user.username, "role": user.role}

    # --- Admin users ---
    @app.post("/api/admin/users", status_code=status.HTTP_201_CREATED)
    def create_user(
        body: CreateUserRequest,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, str]:
        try:
            require_permission(user.role, "user:manage")
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        if body.role not in ALL_ROLES:
            raise HTTPException(status_code=400, detail=f"Invalid role '{body.role}'.")
        exists = db.execute(select(User).where(User.username == body.username)).scalar_one_or_none()
        if exists:
            raise HTTPException(status_code=409, detail="Username already exists.")
        new_user = User(
            id=f"u-{secrets.token_hex(6)}",
            username=body.username,
            role=body.role,
            password_hash=hash_password(body.password),
            is_active=True,
        )
        db.add(new_user)
        db.flush()
        append_ledger(
            db,
            actor_id=user.id,
            actor_role=user.role,
            action="user_create",
            object_type="user",
            object_id=new_user.id,
            meta={"role": new_user.role},
            anchor_path=s.ledger_anchor_path,
        )
        return {"id": new_user.id, "username": new_user.username, "role": new_user.role}

    @app.get("/api/admin/users")
    def list_users(
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
    ) -> list[dict[str, Any]]:
        try:
            require_permission(user.role, "user:manage")
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        rows = db.execute(select(User).order_by(User.created_at.asc())).scalars().all()
        return [
            {"id": u.id, "username": u.username, "role": u.role, "is_active": u.is_active}
            for u in rows
        ]

    # --- Records ---
    @app.post("/api/records", status_code=status.HTTP_201_CREATED)
    def ingest_record_ep(
        body: IngestRecordRequest,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            rec = record_svc.ingest_record(
                db,
                kek=s.kek_bytes(),
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                record_id=body.id,
                subject_id=body.subject_id,
                body=body.body,
                allowed_purposes=body.allowed_purposes,
                allowed_roles=body.allowed_roles,
                expires_days=body.expires_days,
                is_synthetic=body.is_synthetic,
            )
            return {
                "id": rec.id,
                "subject_id": rec.subject_id,
                "allowed_purposes": rec.allowed_purposes,
                "allowed_roles": rec.allowed_roles,
                "expires_at": rec.expires_at.isoformat(),
                "body_sha256": rec.body_sha256,
            }
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    @app.get("/api/records")
    def list_records_ep(
        purpose: str | None = Query(default=None),
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
    ) -> list[dict[str, Any]]:
        try:
            return record_svc.list_records_metadata(
                db, actor_id=user.id, actor_role=user.role, purpose=purpose
            )
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    @app.get("/api/records/{record_id}")
    def read_record_ep(
        record_id: str,
        purpose: str = Query(...),
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            rec, plaintext = record_svc.read_record_body(
                db,
                kek=s.kek_bytes(),
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                record_id=record_id,
                purpose=purpose,
            )
            return {
                "id": rec.id,
                "subject_id": rec.subject_id,
                "purpose": purpose,
                "body": plaintext,
                "body_sha256": rec.body_sha256,
            }
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    @app.post("/api/records/{record_id}/revoke")
    def revoke_record_ep(
        record_id: str,
        body: RevokeRequest,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            return record_svc.revoke_record(
                db,
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                record_id=record_id,
                reason=body.reason,
            )
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    # --- Claims ---
    @app.get("/api/claims")
    def list_claims_ep(
        purpose: str = Query(...),
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
    ) -> list[dict[str, Any]]:
        try:
            return claim_svc.list_claims(db, actor_id=user.id, actor_role=user.role, purpose=purpose)
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    @app.post("/api/claims", status_code=status.HTTP_201_CREATED)
    def propose_claim_ep(
        body: ProposeClaimRequest,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            cl = claim_svc.create_claim(
                db,
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                record_id=body.record_id,
                purpose=body.purpose,
                theme=body.theme,
                claim_text=body.claim_text,
                source_start=body.source_start,
                source_end=body.source_end,
                source_excerpt=body.source_excerpt,
                agent=body.agent,
                model_version=body.model_version,
                prompt_version=body.prompt_version,
                disagrees_with_claim_id=body.disagrees_with_claim_id,
            )
            return claim_svc._claim_to_dict(cl)
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/claims/{claim_id}/decide")
    def decide_claim_ep(
        claim_id: int,
        body: DecideClaimRequest,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            return claim_svc.decide_claim(
                db,
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                claim_id=claim_id,
                purpose=body.purpose,
                decision=body.decision,
                edited_text=body.edited_text,
                rationale=body.rationale,
            )
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/claims/{claim_id}/challenge")
    def challenge_claim_ep(
        claim_id: int,
        body: ChallengeClaimRequest,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            return claim_svc.challenge_claim(
                db,
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                claim_id=claim_id,
                purpose=body.purpose,
                reason=body.reason,
            )
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/claims/{claim_id}/revisions")
    def claim_revisions_ep(
        claim_id: int,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
    ) -> list[dict[str, Any]]:
        try:
            return claim_svc.get_claim_revisions(db, actor_role=user.role, claim_id=claim_id)
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    # --- Exports ---
    @app.get("/api/exports")
    def list_exports_ep(
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
    ) -> list[dict[str, Any]]:
        try:
            require_permission(user.role, "export:download")
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        set_rls_context(db, user_id=user.id, role=user.role, action="export_list")
        rows = db.execute(select(ExportBatch).order_by(ExportBatch.created_at.desc())).scalars().all()
        return [
            {
                "id": b.id,
                "purpose": b.purpose,
                "requested_by": b.requested_by,
                "status": b.status,
                "approved_by": b.approved_by,
                "claim_count": len(b.claim_ids),
                "created_at": b.created_at.isoformat(),
            }
            for b in rows
        ]

    @app.post("/api/exports", status_code=status.HTTP_201_CREATED)
    def request_export_ep(
        body: ExportRequestBody,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            batch = export_svc.request_export(
                db,
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                purpose=body.purpose,
            )
            return {
                "id": batch.id,
                "purpose": batch.purpose,
                "status": batch.status,
                "claim_count": len(batch.claim_ids),
            }
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    @app.post("/api/exports/{export_id}/approve")
    def approve_export_ep(
        export_id: str,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            batch = export_svc.approve_export(
                db,
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                export_id=export_id,
            )
            return {"id": batch.id, "status": batch.status, "approved_by": batch.approved_by}
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    @app.get("/api/exports/{export_id}/download")
    def download_export_ep(
        export_id: str,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            return export_svc.download_export(
                db,
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                export_id=export_id,
            )
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    # --- Dashboard ---
    @app.get("/api/dashboard/summary")
    def dashboard_ep(
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            return dash_svc.get_dashboard_summary(db, actor_role=user.role, k=s.suppression_k)
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc

    # --- Ledger ---
    @app.get("/api/ledger/verify")
    def verify_ledger_ep(
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            require_permission(user.role, "ledger:verify")
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        return verify_ledger(db, anchor_path=s.ledger_anchor_path)

    @app.get("/api/ledger/anchor")
    def ledger_anchor_ep(
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
    ) -> dict[str, Any]:
        """Return latest head hash checkpoint for independent off-host anchoring."""
        try:
            require_permission(user.role, "ledger:verify")
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        last = db.execute(select(LedgerEntry).order_by(LedgerEntry.seq.desc()).limit(1)).scalar_one_or_none()
        if last is None:
            return {"seq": 0, "entry_hash": "", "ts": ""}
        return {"seq": last.seq, "entry_hash": last.entry_hash, "ts": last.ts}

    @app.get("/api/ledger/events")
    def ledger_events_ep(
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
    ) -> list[dict[str, Any]]:
        try:
            require_permission(user.role, "ledger:view")
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        rows = db.execute(select(LedgerEntry).order_by(LedgerEntry.seq.asc())).scalars().all()
        return [
            {
                "seq": r.seq,
                "ts": r.ts,
                "actor_id": r.actor_id,
                "actor_role": r.actor_role,
                "action": r.action,
                "object_type": r.object_type,
                "object_id": r.object_id,
                "purpose": r.purpose,
                "salt": r.salt,
                "payload_sha256": r.payload_sha256,
                "prev_hash": r.prev_hash,
                "entry_hash": r.entry_hash,
            }
            for r in rows
        ]

    # --- Agents & Privacy Guardian ---
    @app.post("/api/agents/run/{record_id}")
    def run_agents_ep(
        record_id: str,
        body: AgentRunRequest,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            llm = app.state.llm_client or OllamaClient(s.ollama_base_url, s.ollama_model)
            sm = AgentStateMachine(llm, suppression_k=s.suppression_k)
            return sm.run_for_record(
                db,
                kek=s.kek_bytes(),
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                record_id=record_id,
                purpose=body.purpose,
            )
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        except (LocalModelError, ValueError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    @app.post("/api/agents/privacy-audit")
    def privacy_audit_ep(
        body: PrivacyAuditRequest,
        user: CurrentUser = Depends(get_current_user),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            require_permission(user.role, "dashboard:view")
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        res = inspect_and_redact(body.text)
        report = build_combined_audit_report([("submitted_sample", body.text, res)], k_threshold=s.suppression_k)
        return {"sanitized_preview": res.sanitized_text, "audit_report": report}

    # --- Study Mode (Conditions A / B / C, counterbalanced, pseudonymous logging, CSV export) ---
    @app.post("/api/study/sessions", status_code=status.HTTP_201_CREATED)
    def study_start_ep(
        body: StudyStartRequest,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            return study_svc.start_study_session(
                db,
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                participant_id=body.participant_id,
                base_model=s.ollama_model,
                order_index=body.order_index,
            )
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/study/sessions/{session_id}/tasks/{position}")
    def study_task_ep(
        session_id: str,
        position: int,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
    ) -> dict[str, Any]:
        try:
            return study_svc.get_condition_items(
                db, actor_role=user.role, session_id=session_id, position=position
            )
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/study/sessions/{session_id}/events", status_code=status.HTTP_201_CREATED)
    def study_event_ep(
        session_id: str,
        body: StudyEventRequest,
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
        s: Settings = Depends(get_app_settings),
    ) -> dict[str, Any]:
        try:
            return study_svc.log_study_event(
                db,
                anchor_path=s.ledger_anchor_path,
                actor_id=user.id,
                actor_role=user.role,
                session_id=session_id,
                position=body.position,
                event_type=body.event_type,
                item_id=body.item_id,
                decision=body.decision,
                reaction_time_ms=body.reaction_time_ms,
                evidence_expanded=body.evidence_expanded,
                challenged=body.challenged,
            )
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/study/export.csv")
    def study_export_csv_ep(
        user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db, scope="function"),
    ) -> PlainTextResponse:
        try:
            csv_text = study_svc.export_study_csv(db, actor_role=user.role)
        except AccessDenied as exc:
            raise _handle_denied(exc) from exc
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="consentmesh_study_events.csv"'},
        )

    return app


app = create_app()
