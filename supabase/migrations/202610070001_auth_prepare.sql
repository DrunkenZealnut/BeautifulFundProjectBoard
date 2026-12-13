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

ALTER TABLE bf.account_operations ADD COLUMN IF NOT EXISTS operation_kind text NOT NULL DEFAULT 'link'
 CHECK(operation_kind IN ('link','email'));
ALTER TABLE bf.account_operations ADD COLUMN IF NOT EXISTS context jsonb NOT NULL DEFAULT '{}';

CREATE TABLE IF NOT EXISTS bf.login_attempt_windows (
 kind text NOT NULL CHECK(kind IN ('identifier','source')),
 key_hash text NOT NULL CHECK(key_hash ~ '^[a-f0-9]{64}$'),
 window_start timestamptz NOT NULL,
 attempts integer NOT NULL CHECK(attempts>0),
 PRIMARY KEY(kind,key_hash,window_start)
);
ALTER TABLE bf.login_attempt_windows ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON bf.login_attempt_windows FROM PUBLIC,anon,authenticated;
GRANT ALL ON bf.login_attempt_windows TO service_role;

CREATE OR REPLACE FUNCTION bf.consume_login_attempt(identifier_hash text,source_hash text)
 RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE window_time timestamptz := to_timestamp(floor(extract(epoch FROM clock_timestamp())/900)*900);
BEGIN
 IF identifier_hash !~ '^[a-f0-9]{64}$' OR source_hash !~ '^[a-f0-9]{64}$' THEN
  RAISE EXCEPTION 'Invalid login key' USING ERRCODE='22023';
 END IF;
 PERFORM pg_advisory_xact_lock(hashtext('bf_login_attempt_windows'));
 DELETE FROM bf.login_attempt_windows WHERE window_start<clock_timestamp()-interval '24 hours';
 IF EXISTS(SELECT 1 FROM bf.login_attempt_windows WHERE window_start=window_time
  AND ((kind='identifier' AND key_hash=identifier_hash AND attempts>=10)
    OR (kind='source' AND key_hash=source_hash AND attempts>=30))) THEN RETURN false; END IF;
 INSERT INTO bf.login_attempt_windows(kind,key_hash,window_start,attempts) VALUES
 ('identifier',identifier_hash,window_time,1),('source',source_hash,window_time,1)
 ON CONFLICT(kind,key_hash,window_start) DO UPDATE SET attempts=bf.login_attempt_windows.attempts+1;
 RETURN true;
END $$;
REVOKE ALL ON FUNCTION bf.consume_login_attempt(text,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION bf.consume_login_attempt(text,text) TO service_role;

CREATE OR REPLACE FUNCTION bf.apply_account_change(user_uuid uuid,fields jsonb)
 RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path='' AS $$
DECLARE row_before bf.users; row_after bf.users; key text;
BEGIN
 IF jsonb_typeof(fields)<>'object' THEN RAISE EXCEPTION 'Invalid fields' USING ERRCODE='22023'; END IF;
 FOR key IN SELECT jsonb_object_keys(fields) LOOP
  IF key<>ALL(ARRAY['username','email','name','phone','organization','position','role','is_active']) THEN
   RAISE EXCEPTION 'Invalid fields' USING ERRCODE='22023'; END IF;
 END LOOP;
 LOCK TABLE bf.users IN SHARE ROW EXCLUSIVE MODE;
 SELECT * INTO STRICT row_before FROM bf.users WHERE id=user_uuid FOR UPDATE;
 IF row_before.role='admin' AND row_before.is_active
  AND ((fields ? 'role' AND fields->>'role'<>'admin') OR fields->>'is_active'='false')
  AND (SELECT count(*) FROM bf.users WHERE role='admin' AND is_active AND id<>user_uuid)=0 THEN
  RAISE EXCEPTION 'Last active administrator' USING ERRCODE='23514'; END IF;
 UPDATE bf.users SET
  username=CASE WHEN fields ? 'username' THEN fields->>'username' ELSE username END,
  email=CASE WHEN fields ? 'email' THEN fields->>'email' ELSE email END,
  name=CASE WHEN fields ? 'name' THEN fields->>'name' ELSE name END,
  phone=CASE WHEN fields ? 'phone' THEN fields->>'phone' ELSE phone END,
  organization=CASE WHEN fields ? 'organization' THEN fields->>'organization' ELSE organization END,
  position=CASE WHEN fields ? 'position' THEN fields->>'position' ELSE position END,
  role=CASE WHEN fields ? 'role' THEN fields->>'role' ELSE role END,
  is_active=CASE WHEN fields ? 'is_active' THEN (fields->>'is_active')::boolean ELSE is_active END,
  updated_at=now() WHERE id=user_uuid RETURNING * INTO row_after;
 RETURN to_jsonb(row_after)-'password_hash'-'auth_user_id';
END $$;
REVOKE ALL ON FUNCTION bf.apply_account_change(uuid,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION bf.apply_account_change(uuid,jsonb) TO service_role;
COMMIT;
