"""Database-level protections that application code cannot bypass.

- audit_events: no UPDATE, DELETE or TRUNCATE, ever.
- payments, receipts: immutable after insert.
- cash_movements, consumption_entries, z_reports, platform_totals: never deleted, amounts never changed.
- order_lines: never deleted (removal is a status change).
"""
from sqlalchemy import text
from sqlalchemy.engine import Connection

GUARD_SQL = r"""
CREATE OR REPLACE FUNCTION salma_forbid() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'SALMA: % on % is not allowed (append-only)', TG_OP, TG_TABLE_NAME;
END; $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION salma_amount_fixed() RETURNS trigger AS $$
BEGIN
  IF NEW.amount IS DISTINCT FROM OLD.amount THEN
    RAISE EXCEPTION 'SALMA: amount on % cannot be changed', TG_TABLE_NAME;
  END IF;
  RETURN NEW;
END; $$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION salma_total_fixed() RETURNS trigger AS $$
BEGIN
  IF NEW.total IS DISTINCT FROM OLD.total THEN
    RAISE EXCEPTION 'SALMA: total on % cannot be changed', TG_TABLE_NAME;
  END IF;
  RETURN NEW;
END; $$ LANGUAGE plpgsql;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['audit_events','payments','receipts'] LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS %I_no_change ON %I', t, t);
    EXECUTE format('CREATE TRIGGER %I_no_change BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION salma_forbid()', t, t);
    EXECUTE format('DROP TRIGGER IF EXISTS %I_no_truncate ON %I', t, t);
    EXECUTE format('CREATE TRIGGER %I_no_truncate BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION salma_forbid()', t, t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['cash_movements','consumption_entries','z_reports','platform_totals','order_lines','orders','closings','approvals'] LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS %I_no_delete ON %I', t, t);
    EXECUTE format('CREATE TRIGGER %I_no_delete BEFORE DELETE ON %I FOR EACH ROW EXECUTE FUNCTION salma_forbid()', t, t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['cash_movements','consumption_entries'] LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS %I_amount_fixed ON %I', t, t);
    EXECUTE format('CREATE TRIGGER %I_amount_fixed BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION salma_amount_fixed()', t, t);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['z_reports','platform_totals'] LOOP
    EXECUTE format('DROP TRIGGER IF EXISTS %I_total_fixed ON %I', t, t);
    EXECUTE format('CREATE TRIGGER %I_total_fixed BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION salma_total_fixed()', t, t);
  END LOOP;
END $$;
"""


def install_guards(conn: Connection) -> None:
    conn.execute(text(GUARD_SQL))
