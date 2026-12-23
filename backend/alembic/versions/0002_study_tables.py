"""Add study_sessions and study_events tables with PostgreSQL RLS policies."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0002_study_tables"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "study_sessions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("participant_id", sa.String(64), nullable=False),
        sa.Column("order_code", sa.String(16), nullable=False),
        sa.Column("condition_order", sa.JSON(), nullable=False),
        sa.Column("dataset_order", sa.JSON(), nullable=False),
        sa.Column("base_model", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_study_sessions_participant_id", "study_sessions", ["participant_id"])

    op.create_table(
        "study_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("session_id", sa.String(64), sa.ForeignKey("study_sessions.id"), nullable=False),
        sa.Column("participant_id", sa.String(64), nullable=False),
        sa.Column("condition", sa.String(8), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("dataset_id", sa.String(16), nullable=False),
        sa.Column("item_id", sa.String(32), nullable=True),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("decision", sa.String(32), nullable=True),
        sa.Column("reaction_time_ms", sa.Integer(), nullable=True),
        sa.Column("evidence_expanded", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("challenged", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("seeded_error", sa.Boolean(), nullable=True),
        sa.Column("correct_detection", sa.Boolean(), nullable=True),
        sa.Column("false_alarm", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_study_events_session_id", "study_events", ["session_id"])
    op.create_index("ix_study_events_participant_id", "study_events", ["participant_id"])

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(sa.text("GRANT SELECT, INSERT, UPDATE ON study_sessions, study_events TO consentmesh_app"))
        op.execute(sa.text("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO consentmesh_app"))
        op.execute(sa.text("ALTER TABLE study_sessions ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text("ALTER TABLE study_sessions FORCE ROW LEVEL SECURITY"))
        op.execute(sa.text("ALTER TABLE study_events ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text("ALTER TABLE study_events FORCE ROW LEVEL SECURITY"))
        op.execute(
            sa.text(
                """
                DROP POLICY IF EXISTS study_sessions_role_policy ON study_sessions;
                CREATE POLICY study_sessions_role_policy ON study_sessions
                    USING (coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'community_reviewer', 'admin'))
                    WITH CHECK (coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'community_reviewer', 'admin'));
                DROP POLICY IF EXISTS study_events_select_policy ON study_events;
                CREATE POLICY study_events_select_policy ON study_events
                    FOR SELECT
                    USING (coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'admin'));
                DROP POLICY IF EXISTS study_events_insert_policy ON study_events;
                CREATE POLICY study_events_insert_policy ON study_events
                    FOR INSERT
                    WITH CHECK (coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'community_reviewer', 'admin'));
                """
            )
        )


def downgrade() -> None:
    op.drop_index("ix_study_events_participant_id", table_name="study_events")
    op.drop_index("ix_study_events_session_id", table_name="study_events")
    op.drop_table("study_events")
    op.drop_index("ix_study_sessions_participant_id", table_name="study_sessions")
    op.drop_table("study_sessions")
