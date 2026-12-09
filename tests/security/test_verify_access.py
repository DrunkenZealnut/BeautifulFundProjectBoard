import unittest
from unittest.mock import Mock
from scripts.verify_access import Session, verify_access


class VerifyAccessTests(unittest.TestCase):
    def test_success_http_with_sensitive_rows_is_failure(self):
        transport=Mock(return_value=(200,[{'id':'private-id','bank_account':'private-value'}]))
        report=verify_access('http://127.0.0.1:56321',{'anonymous':Session('','public')},{},transport=transport)
        self.assertEqual(report['status'],'fail')
        self.assertNotIn('private-value',str(report))
        self.assertTrue(any(c['status']=='fail' for c in report['checks']))

    def test_missing_database_browser_credentials_are_not_run(self):
        report=verify_access('http://127.0.0.1:56321',{}, {})
        self.assertEqual(report['status'],'not_run')
        self.assertIn({'name':'browser','status':'not_run'},report['checks'])

    def test_remote_write_request_is_rejected_before_any_network(self):
        transport=Mock()
        with self.assertRaises(ValueError):
            verify_access('https://example.supabase.co',{}, {},transport=transport,local_write_checks=True)
        transport.assert_not_called()

    def test_verifier_output_does_not_contain_credentials_or_response(self):
        transport=Mock(side_effect=RuntimeError('secret-token'))
        report=verify_access('http://127.0.0.1:56321',{'anonymous':Session('', 'secret-token')},{},transport=transport)
        self.assertNotIn('secret-token',str(report))
        self.assertEqual(report['status'],'fail')

    def test_inactive_cannot_pass_with_active_profile(self):
        transport=Mock(return_value=(200, {'id':'x','role':'staff','is_active':True}))
        report=verify_access('http://127.0.0.1:56321',{'inactive':Session('token','public')},{},transport=transport)
        self.assertEqual(report['status'],'fail')

    def test_staff_foreign_evidence_download_must_be_denied(self):
        def transport(method,url,headers,body):
            return (200,b'evidence bytes') if '/storage/' in url else (200,[])
        ids={'own':'p','foreign':'q','evidence_bucket':'execution-evidence','evidence_path':'p/x/own.pdf',
             'foreign_evidence_bucket':'execution-evidence','foreign_evidence_path':'q/y/foreign.pdf'}
        report=verify_access('http://127.0.0.1:56321',{'staff':Session('token','public')},ids,transport=transport)
        self.assertIn({'name':'staff.storage.private','status':'pass'},report['checks'])
        self.assertIn({'name':'staff.storage.foreign','status':'fail'},report['checks'])
        ids.pop('foreign_evidence_path')
        report=verify_access('http://127.0.0.1:56321',{'staff':Session('token','public')},ids,transport=transport)
        self.assertIn({'name':'staff.storage.foreign','status':'not_run'},report['checks'])

    def test_viewer_safe_rpc_checks_field_names_even_null_values(self):
        def transport(method,url,headers,body):
            if url.endswith('current_profile'):return 200,{'id':'x','role':'viewer','is_active':True}
            if url.endswith('execution_summaries'):return 200,[{'id':'x','project_id':'p','recipient':None}]
            return 200,[]
        report=verify_access('http://127.0.0.1:56321',{'viewer':Session('token','public')},{'own':'p','foreign':'q'},transport=transport)
        self.assertIn({'name':'viewer.summary.own','status':'fail'}, report['checks'])
