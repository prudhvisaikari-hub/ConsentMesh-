"""Allow admin to scrub prior claim_revisions text when app.action='revoke' under PostgreSQL RLS."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0004_rls_revisions_revoke"
down_revision = "0003_rls_admin_revoke"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            sa.text(
                """
                DROP POLICY IF EXISTS revisions_update_revoke_policy ON claim_revisions;
                CREATE POLICY revisions_update_revoke_policy ON claim_revisions
                    FOR UPDATE
                    USING (
                        coalesce(current_setting('app.role', true), '') = 'admin'
                        AND coalesce(current_setting('app.action', true), '') = 'revoke'
                    )
                    WITH CHECK (
                        coalesce(current_setting('app.role', true), '') = 'admin'
                        AND previous_text IS NULL
                        AND new_text IS NULL
                    );
                """
            )
        )


def downgrade() -> None:
    pass
