"""Allow admin to locate target record and claims when app.action='revoke' under PostgreSQL RLS."""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0003_rls_admin_revoke"
down_revision = "0002_study_tables"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            sa.text(
                """
                DROP POLICY IF EXISTS records_select_policy ON records;
                CREATE POLICY records_select_policy ON records
                    FOR SELECT
                    USING (
                        (
                            coalesce(current_setting('app.role', true), '') = 'admin'
                            AND coalesce(current_setting('app.action', true), '') = 'revoke'
                        )
                        OR (
                            revoked = FALSE
                            AND expires_at > now()
                            AND coalesce(current_setting('app.role', true), '') <> ''
                            AND coalesce(current_setting('app.purpose', true), '') <> ''
                            AND allowed_roles::jsonb ? current_setting('app.role', true)
                            AND allowed_purposes::jsonb ? current_setting('app.purpose', true)
                        )
                    );

                DROP POLICY IF EXISTS claims_select_policy ON claims;
                CREATE POLICY claims_select_policy ON claims
                    FOR SELECT
                    USING (
                        (
                            coalesce(current_setting('app.role', true), '') = 'admin'
                            AND coalesce(current_setting('app.action', true), '') = 'revoke'
                        )
                        OR (
                            status <> 'withdrawn'
                            AND EXISTS (
                                SELECT 1 FROM records r
                                WHERE r.id = claims.record_id
                                  AND r.revoked = FALSE
                                  AND r.expires_at > now()
                                  AND coalesce(current_setting('app.role', true), '') <> ''
                                  AND coalesce(current_setting('app.purpose', true), '') <> ''
                                  AND r.allowed_roles::jsonb ? current_setting('app.role', true)
                                  AND r.allowed_purposes::jsonb ? current_setting('app.purpose', true)
                            )
                        )
                    );
                """
            )
        )


def downgrade() -> None:
    pass
