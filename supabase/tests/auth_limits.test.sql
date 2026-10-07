BEGIN;
SELECT plan(6);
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
SET LOCAL ROLE anon;
SELECT throws_ok($$SELECT bf.consume_login_attempt(repeat('a',64),repeat('b',64))$$,
 '42501',NULL,'Login counters cannot be queried or bypassed by anonymous clients');
RESET ROLE;
SELECT * FROM finish();
ROLLBACK;
