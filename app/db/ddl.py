"""Raw DDL shared by Alembic migrations and test setup (create_all)."""

AUDIT_IMMUTABLE_FUNCTION = """
CREATE OR REPLACE FUNCTION audit_logs_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only';
END;
$$ LANGUAGE plpgsql;
"""

AUDIT_IMMUTABLE_TRIGGER = """
CREATE TRIGGER trg_audit_logs_immutable
BEFORE UPDATE OR DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION audit_logs_immutable();
"""

AUDIT_TRUNCATE_TRIGGER = """
CREATE TRIGGER trg_audit_logs_no_truncate
BEFORE TRUNCATE ON audit_logs
FOR EACH STATEMENT EXECUTE FUNCTION audit_logs_immutable();
"""

AUDIT_DROP_TRUNCATE_TRIGGER = "DROP TRIGGER IF EXISTS trg_audit_logs_no_truncate ON audit_logs"
AUDIT_DROP_TRIGGER = "DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs"
AUDIT_DROP_FUNCTION = "DROP FUNCTION IF EXISTS audit_logs_immutable()"
