-- Existing tables created outside the normal default privileges need service
-- CRUD access for the loopback UI proxy. Anonymous/authenticated grants and
-- RLS policies are not changed by this migration.
BEGIN;
GRANT SELECT, INSERT, UPDATE, DELETE ON bf.payee_budget_rules, bf.newsletters TO service_role;
COMMIT;
