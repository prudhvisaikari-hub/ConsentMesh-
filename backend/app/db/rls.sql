-- ConsentMesh PostgreSQL Row-Level Security (RLS) and Append-Only Ledger Policies
-- Applied by Alembic migration 0001_initial.py on PostgreSQL.
-- Deny by default: missing or empty app.role / app.purpose session variables deny all access.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'consentmesh_app') THEN
        CREATE ROLE consentmesh_app NOLOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO consentmesh_app;
GRANT SELECT, INSERT, UPDATE ON records, claims, claim_revisions, claim_challenges, export_batches, users TO consentmesh_app;
GRANT SELECT, INSERT ON ledger, ledger_anchors TO consentmesh_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO consentmesh_app;
REVOKE UPDATE, DELETE, TRUNCATE ON ledger FROM consentmesh_app;
REVOKE UPDATE, DELETE, TRUNCATE ON ledger_anchors FROM consentmesh_app;

-- Enable AND force RLS so even table owners cannot bypass policies inadvertently
ALTER TABLE records ENABLE ROW LEVEL SECURITY;
ALTER TABLE records FORCE ROW LEVEL SECURITY;

ALTER TABLE claims ENABLE ROW LEVEL SECURITY;
ALTER TABLE claims FORCE ROW LEVEL SECURITY;

ALTER TABLE claim_revisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE claim_revisions FORCE ROW LEVEL SECURITY;

ALTER TABLE claim_challenges ENABLE ROW LEVEL SECURITY;
ALTER TABLE claim_challenges FORCE ROW LEVEL SECURITY;

ALTER TABLE export_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE export_batches FORCE ROW LEVEL SECURITY;

-- Records: INSERT only by analyst
DROP POLICY IF EXISTS records_insert_policy ON records;
CREATE POLICY records_insert_policy ON records
    FOR INSERT
    WITH CHECK (
        coalesce(current_setting('app.role', true), '') = 'analyst'
    );

-- Records: SELECT denied by default unless NOT revoked, NOT expired, role allowed, AND purpose allowed
-- (or admin performing explicit revoke action so SQLAlchemy/Postgres UPDATE can locate the row to crypto-shred).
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

-- Records: UPDATE restricted strictly to admin revocation (crypto-shredding)
DROP POLICY IF EXISTS records_update_revoke_policy ON records;
CREATE POLICY records_update_revoke_policy ON records
    FOR UPDATE
    USING (
        coalesce(current_setting('app.role', true), '') = 'admin'
        AND coalesce(current_setting('app.action', true), '') = 'revoke'
    )
    WITH CHECK (
        coalesce(current_setting('app.role', true), '') = 'admin'
        AND revoked = TRUE
        AND body_ciphertext IS NULL
        AND wrapped_dek IS NULL
    );

-- Claims: SELECT denied unless parent record passes active consent + role + purpose check and claim not withdrawn
-- (or admin performing explicit revoke action to withdraw dependent claims).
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

DROP POLICY IF EXISTS claims_insert_policy ON claims;
CREATE POLICY claims_insert_policy ON claims
    FOR INSERT
    WITH CHECK (
        coalesce(current_setting('app.role', true), '') = 'analyst'
    );

DROP POLICY IF EXISTS claims_update_policy ON claims;
CREATE POLICY claims_update_policy ON claims
    FOR UPDATE
    USING (
        coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'community_reviewer', 'admin')
    );

-- Revisions & challenges: require active role
DROP POLICY IF EXISTS revisions_select_policy ON claim_revisions;
CREATE POLICY revisions_select_policy ON claim_revisions
    FOR SELECT
    USING (coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'community_reviewer', 'admin'));

DROP POLICY IF EXISTS revisions_insert_policy ON claim_revisions;
CREATE POLICY revisions_insert_policy ON claim_revisions
    FOR INSERT
    WITH CHECK (coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'community_reviewer', 'admin'));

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

DROP POLICY IF EXISTS challenges_select_policy ON claim_challenges;
CREATE POLICY challenges_select_policy ON claim_challenges
    FOR SELECT
    USING (coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'community_reviewer', 'admin'));

DROP POLICY IF EXISTS challenges_insert_policy ON claim_challenges;
CREATE POLICY challenges_insert_policy ON claim_challenges
    FOR INSERT
    WITH CHECK (coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'community_reviewer'));

-- Export batches: visible to analyst, expert, admin only
DROP POLICY IF EXISTS exports_select_policy ON export_batches;
CREATE POLICY exports_select_policy ON export_batches
    FOR SELECT
    USING (coalesce(current_setting('app.role', true), '') IN ('analyst', 'expert', 'admin'));

DROP POLICY IF EXISTS exports_insert_policy ON export_batches;
CREATE POLICY exports_insert_policy ON export_batches
    FOR INSERT
    WITH CHECK (coalesce(current_setting('app.role', true), '') = 'analyst');

DROP POLICY IF EXISTS exports_update_policy ON export_batches;
CREATE POLICY exports_update_policy ON export_batches
    FOR UPDATE
    USING (coalesce(current_setting('app.role', true), '') IN ('expert', 'admin'));

-- Append-only trigger on ledger (blocks UPDATE and DELETE even for privileged users)
CREATE OR REPLACE FUNCTION cm_ledger_append_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'ledger is append-only: % denied', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_ledger_no_update ON ledger;
CREATE TRIGGER trg_ledger_no_update BEFORE UPDATE ON ledger
    FOR EACH ROW EXECUTE FUNCTION cm_ledger_append_only();

DROP TRIGGER IF EXISTS trg_ledger_no_delete ON ledger;
CREATE TRIGGER trg_ledger_no_delete BEFORE DELETE ON ledger
    FOR EACH ROW EXECUTE FUNCTION cm_ledger_append_only();
