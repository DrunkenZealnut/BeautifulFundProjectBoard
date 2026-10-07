BEGIN;
SELECT plan(35);
INSERT INTO auth.users(id) SELECT ('90000000-0000-0000-0000-'||lpad(i::text,12,'0'))::uuid FROM generate_series(1,4)i ON CONFLICT DO NOTHING;
UPDATE bf.users SET auth_user_id=('90000000-0000-0000-0000-'||right(id::text,12))::uuid;
INSERT INTO bf.project_members(project_id,user_id)
 SELECT '20000000-0000-0000-0000-000000000001',id FROM bf.users WHERE role<>'admin';
INSERT INTO bf.boards(id,board_type,title,content,author_id,project_id,is_public) VALUES
 ('50000000-0000-0000-0000-000000000001','notice','Public','Public','10000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001',true),
 ('50000000-0000-0000-0000-000000000002','notice','Private','Private','10000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001',false);
INSERT INTO bf.system_settings(setting_key,setting_value) VALUES ('org_seal','PRIVATE TEST SEAL') ON CONFLICT(setting_key) DO UPDATE SET setting_value=excluded.setting_value;
INSERT INTO bf.schools(id,name,project_id,contact_teacher_phone) VALUES
 ('60000000-0000-0000-0000-000000000001','가상 학교','20000000-0000-0000-0000-000000000001','PRIVATE TEACHER PHONE');
INSERT INTO bf.school_textbooks(school_id,textbook_name) VALUES('60000000-0000-0000-0000-000000000001','가상 교재');
INSERT INTO bf.attachments(board_id,execution_id,file_path,original_filename,file_size,file_type,uploaded_by) VALUES
 ('50000000-0000-0000-0000-000000000001','30000000-0000-0000-0000-000000000001','ambiguous.txt','test.txt',4,'text/plain','10000000-0000-0000-0000-000000000001');
SET LOCAL ROLE anon;
SELECT throws_ok('SELECT id FROM bf.users','42501',NULL,'Anonymous cannot read users');
SELECT throws_ok('SELECT * FROM bf.budget_executions','42501',NULL,'Anonymous cannot read executions');
SELECT throws_ok('SELECT * FROM bf.recipients','42501',NULL,'Anonymous cannot read recipients');
SELECT throws_ok('SELECT * FROM bf.documents','42501',NULL,'Anonymous cannot read evidence');
SELECT throws_ok('SELECT * FROM public.users','42501',NULL,'Approved old app copy is protected');
SELECT is((SELECT count(*)::integer FROM public.other_app),1,'Unrelated public app grant is preserved');
RESET ROLE;
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000003","role":"authenticated"}',true);
SELECT is((SELECT count(*)::integer FROM bf.budget_executions),0,'Viewer cannot read raw financial rows');
SELECT is((SELECT sum(amount)::integer FROM bf.execution_summaries('20000000-0000-0000-0000-000000000001')),12000,'Viewer sees exact assigned-project summary');
SELECT is((SELECT count(*)::integer FROM bf.execution_summaries('20000000-0000-0000-0000-000000000002')),0,'Other project summary denied');
SELECT is((SELECT count(*)::integer FROM bf.execution_summaries(NULL)),0,'Unassigned summary denied');
SELECT ok(NOT ((SELECT to_jsonb(s) FROM bf.execution_summaries('20000000-0000-0000-0000-000000000001')s LIMIT 1) ?| ARRAY['recipient','description','notes']),'Summary contains no private fields');
WITH changed AS(UPDATE bf.budget_executions SET status='approved' RETURNING id)
 SELECT is((SELECT count(*)::integer FROM changed),0,'Viewer cannot approve through direct requests');
SELECT is((SELECT count(*)::integer FROM bf.documents),0,'Viewer cannot read evidence metadata');
SELECT is((SELECT count(*)::integer FROM bf.system_settings WHERE setting_key='org_seal'),0,'Viewer cannot fetch seal');
SELECT throws_ok('SELECT password_hash FROM bf.users','42501',NULL,'Even authenticated users cannot read password hashes');
SELECT throws_ok($$UPDATE bf.users SET role='admin'$$,'42501',NULL,'Direct role escalation denied');
SELECT is((SELECT count(*)::integer FROM bf.schools),0,'Viewer cannot read private teacher contacts');
SELECT ok(NOT ((SELECT s FROM bf.school_directory('20000000-0000-0000-0000-000000000001')s LIMIT 1) ? 'contact_teacher_phone'),'School directory omits private teacher contacts');
SELECT is((SELECT count(*)::integer FROM bf.school_textbooks),1,'Viewer can read assigned school textbook inventory');
SELECT is((SELECT count(*)::integer FROM bf.attachments),0,'Ambiguous multiple-parent attachment is denied');
RESET ROLE;
UPDATE bf.users SET is_active=false WHERE role='viewer';
SET LOCAL ROLE authenticated;
SELECT is((SELECT count(*)::integer FROM bf.execution_summaries('20000000-0000-0000-0000-000000000001')),0,'Existing JWT denied immediately after deactivation');
SELECT ok(bf.current_profile() IS NULL,'Inactive profile cannot restore session');
RESET ROLE;
UPDATE bf.users SET is_active=true,role='staff' WHERE id='10000000-0000-0000-0000-000000000003';
SET LOCAL ROLE authenticated;
SELECT is((SELECT count(*)::integer FROM bf.budget_executions),1,'Existing JWT receives new live staff scope');
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000002","role":"authenticated"}',true);
WITH changed AS(UPDATE bf.budget_executions SET amount=13000 WHERE id='30000000-0000-0000-0000-000000000001' RETURNING id)
 SELECT is((SELECT count(*)::integer FROM changed),1,'Staff can edit own pending execution');
SELECT throws_ok($$UPDATE bf.budget_executions SET status='approved' WHERE id='30000000-0000-0000-0000-000000000001'$$,'42501',NULL,'Staff cannot mutate approval state');
SELECT throws_ok($$UPDATE bf.budget_executions SET created_by='10000000-0000-0000-0000-000000000001' WHERE id='30000000-0000-0000-0000-000000000001'$$,'42501',NULL,'Staff cannot forge creator');
SELECT throws_ok($$UPDATE bf.budget_executions SET amount=0 WHERE id='30000000-0000-0000-0000-000000000001'$$,'42501',NULL,'Positive amount validation is retained');
WITH changed AS(UPDATE bf.budget_executions SET amount=1 WHERE id='30000000-0000-0000-0000-000000000002' RETURNING id)
 SELECT is((SELECT count(*)::integer FROM changed),0,'Other-project write denied');
SELECT throws_ok($$INSERT INTO bf.budget_executions(project_id,subcategory_id,subcategory_name,category_name,budget_item_name,type,description,amount,payment_method,execution_date,created_by)
 VALUES('20000000-0000-0000-0000-000000000001','sub','sub','category','item','type','forged',1,'카드','2026-06-30','10000000-0000-0000-0000-000000000001')$$,
 '42501',NULL,'Staff cannot insert a forged creator');
SELECT is((SELECT count(*)::integer FROM bf.boards),2,'Assigned staff sees private project materials');
SELECT set_config('request.jwt.claims','{"sub":"90000000-0000-0000-0000-000000000004","role":"authenticated"}',true);
SELECT is((SELECT count(*)::integer FROM bf.boards),1,'Participant sees only public assigned materials');
SELECT lives_ok($$INSERT INTO bf.comments(parent_type,parent_id,author_id,content) VALUES('board','50000000-0000-0000-0000-000000000001','10000000-0000-0000-0000-000000000004','Own comment')$$,'Participant can add own comment');
SELECT throws_ok($$INSERT INTO bf.comments(parent_type,parent_id,author_id,content) VALUES('board','50000000-0000-0000-0000-000000000001','10000000-0000-0000-0000-000000000001','Forged comment')$$,'42501',NULL,'Comment author spoofing denied');
SELECT throws_ok($$INSERT INTO bf.comments(parent_type,parent_id,author_id,content) VALUES('board','50000000-0000-0000-0000-000000000002','10000000-0000-0000-0000-000000000004','Private parent')$$,'42501',NULL,'Private parent comment denied');
SELECT is((SELECT count(*)::integer FROM bf.budget_executions),0,'Participant cannot read finances');
RESET ROLE;
SELECT * FROM finish();
ROLLBACK;
