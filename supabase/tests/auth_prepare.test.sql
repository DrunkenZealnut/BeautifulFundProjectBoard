BEGIN;
CREATE EXTENSION IF NOT EXISTS pgtap WITH SCHEMA extensions;
SELECT plan(10);
SELECT has_column('bf','users','auth_user_id','Auth link is additive');
SELECT is((SELECT count(*)::integer FROM bf.users),4,'Existing users retained');
SELECT is((SELECT count(*)::integer FROM bf.budget_executions),3,'Existing executions retained');
SELECT is((SELECT sum(amount)::integer FROM bf.budget_executions),102000,'Existing amounts retained');
SELECT is((SELECT count(*)::integer FROM bf.project_members),0,'No guessed membership');
SELECT is((SELECT count(*)::integer FROM bf.budget_executions WHERE project_id IS NULL),1,'Unassigned record retained');
SELECT ok(EXISTS(SELECT 1 FROM pg_constraint WHERE conrelid='bf.users'::regclass AND contype='f'
                  AND confrelid='auth.users'::regclass),'Auth link has foreign key');
INSERT INTO auth.users(id) VALUES ('90000000-0000-0000-0000-000000000001');
UPDATE bf.users SET auth_user_id='90000000-0000-0000-0000-000000000001'
 WHERE id='10000000-0000-0000-0000-000000000001';
SELECT throws_ok($$UPDATE bf.users SET auth_user_id='90000000-0000-0000-0000-000000000001'
 WHERE id='10000000-0000-0000-0000-000000000002'$$,'23505',NULL,'Duplicate Auth mapping rejected');
INSERT INTO bf.account_operations(id,user_id,state) VALUES
('80000000-0000-0000-0000-000000000001','10000000-0000-0000-0000-000000000002','prepared');
SELECT throws_ok($$INSERT INTO bf.account_operations(id,user_id,state) VALUES
('80000000-0000-0000-0000-000000000002','10000000-0000-0000-0000-000000000002','prepared')$$,
'23505',NULL,'Concurrent account linking rejected before Auth creation');
SET LOCAL ROLE anon;
SELECT throws_ok('SELECT * FROM bf.account_operations','42501',NULL,'Operation metadata is private');
RESET ROLE;
SELECT * FROM finish();
ROLLBACK;
