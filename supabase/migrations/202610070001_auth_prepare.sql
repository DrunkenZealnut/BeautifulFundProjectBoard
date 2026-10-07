-- Additive preparation only. Target: existing bf schema, verified by inventory.
BEGIN;
ALTER TABLE bf.users ADD COLUMN IF NOT EXISTS auth_user_id uuid REFERENCES auth.users(id);
CREATE UNIQUE INDEX IF NOT EXISTS users_auth_user_id_unique ON bf.users(auth_user_id);
CREATE TABLE IF NOT EXISTS bf.project_members (
    project_id uuid NOT NULL REFERENCES bf.projects(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES bf.users(id) ON DELETE CASCADE,
    PRIMARY KEY(project_id,user_id)
);
CREATE TABLE IF NOT EXISTS bf.account_operations (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL,
    auth_user_id uuid,
    created_business boolean NOT NULL DEFAULT false,
    state text NOT NULL CHECK(state IN ('prepared','auth_created','linked','rolled_back','needs_recovery')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS account_operations_pending_user_unique
 ON bf.account_operations(user_id) WHERE state IN ('prepared','auth_created','needs_recovery');
ALTER TABLE bf.project_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE bf.account_operations ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON bf.project_members,bf.account_operations FROM PUBLIC,anon,authenticated;
GRANT ALL ON bf.project_members,bf.account_operations TO service_role;
DO $$ DECLARE t text; BEGIN
FOREACH t IN ARRAY ARRAY['schedules','boards','galleries','newsletters','schools'] LOOP
    EXECUTE format('ALTER TABLE bf.%I ADD COLUMN IF NOT EXISTS project_id uuid REFERENCES bf.projects(id)',t);
END LOOP;
END $$;
ALTER TABLE bf.documents ADD COLUMN IF NOT EXISTS bucket_id text NOT NULL DEFAULT 'attachments';
ALTER TABLE bf.attachments ADD COLUMN IF NOT EXISTS bucket_id text NOT NULL DEFAULT 'attachments';
ALTER TABLE bf.galleries ADD COLUMN IF NOT EXISTS bucket_id text NOT NULL DEFAULT 'attachments';
COMMIT;
