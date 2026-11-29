BEGIN;
SELECT plan(10);
SELECT results_eq($$SELECT bf.consume_login_attempt(repeat('a',64),repeat('b',64)) FROM generate_series(1,11)$$,
 ARRAY[true,true,true,true,true,true,true,true,true,true,false],'Eleventh identifier attempt rejected');
SELECT results_eq($$SELECT bf.consume_login_attempt(md5(i::text)||md5(i::text),repeat('c',64)) FROM generate_series(1,31) i$$,
 ARRAY[true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,true,false],
 'Thirty-first source attempt rejected');
UPDATE bf.login_attempt_windows SET window_start=window_start-interval '1 hour';
SELECT ok(bf.consume_login_attempt(repeat('a',64),repeat('b',64)),'Expired window allows retry');
SELECT throws_ok($$SELECT bf.apply_account_change('10000000-0000-0000-0000-000000000001','{"is_active":false}')$$,
 '23514',NULL,'Last active administrator cannot be disabled');
SELECT throws_ok($$SELECT bf.apply_account_change('10000000-0000-0000-0000-000000000001','{"role":"viewer"}')$$,
 '23514',NULL,'Last active administrator cannot be demoted');
SELECT throws_ok($$SELECT bf.apply_account_change('10000000-0000-0000-0000-000000000001','{"is_active":null}')$$,
 '22023',NULL,'Null activity is rejected instead of bypassing the guard');
SELECT throws_ok($$SELECT bf.apply_account_change('10000000-0000-0000-0000-000000000001','{"is_active":"off"}')$$,
 '22023',NULL,'Text activity is rejected instead of being cast after the guard');
INSERT INTO auth.users(id) VALUES ('90000000-0000-0000-0000-000000000101'),('90000000-0000-0000-0000-000000000105') ON CONFLICT DO NOTHING;
UPDATE bf.users SET auth_user_id='90000000-0000-0000-0000-000000000101' WHERE id='10000000-0000-0000-0000-000000000001';
INSERT INTO bf.users(id,username,email,name,role,is_active) VALUES
 ('10000000-0000-0000-0000-000000000105','unlinked-admin','unlinked@example.test','가상 미연결 관리자','admin',true);
SELECT throws_ok($$SELECT bf.apply_account_change('10000000-0000-0000-0000-000000000001','{"is_active":false}')$$,
 '23514',NULL,'An Auth-unlinked administrator does not count as a replacement');
UPDATE bf.users SET auth_user_id='90000000-0000-0000-0000-000000000105' WHERE id='10000000-0000-0000-0000-000000000105';
SELECT lives_ok($$SELECT bf.apply_account_change('10000000-0000-0000-0000-000000000001','{"is_active":false}')$$,
 'A linked replacement administrator allows disabling');
SET LOCAL ROLE anon;
SELECT throws_ok($$SELECT bf.consume_login_attempt(repeat('a',64),repeat('b',64))$$,
 '42501',NULL,'Login counters cannot be queried or bypassed by anonymous clients');
RESET ROLE;
SELECT * FROM finish();
ROLLBACK;
