"""Catch unauthorized document generation, DDL routes and reflected upstream errors."""
import importlib.util
import io
import json
from email.message import Message
from pathlib import Path
import unittest
from unittest.mock import patch
from api._supabase import SupabaseServer
from test_auth_api import AuthTransport

ROOT=Path(__file__).resolve().parents[2]


def load_api(name):
    spec=importlib.util.spec_from_file_location('api.test_'+name.replace('-','_'),ROOT/'api'/f'{name}.py')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def invoke(module,body=None,token=None,method='POST',server=None):
    request=module.handler.__new__(module.handler)
    request.headers=Message()
    request.headers['Content-Type']='application/json'
    raw=json.dumps(body or {}).encode()
    request.headers['Content-Length']=str(len(raw))
    if token: request.headers['Authorization']='Bearer '+token
    request.rfile=io.BytesIO(raw)
    request.wfile=io.BytesIO()
    request.path='/api/test'
    request.client_address=('127.0.0.1',1)
    status=[]
    headers={}
    request.send_response=lambda code,*args:status.append(code)
    request.send_header=lambda key,value:headers.update({key:value})
    request.end_headers=lambda:None
    with patch.object(SupabaseServer,'from_environment',return_value=server or AuthTransport()):
        getattr(request,'do_'+method)()
    return status[-1],request.wfile.getvalue(),headers


class ExistingApiTests(unittest.TestCase):
    def test_password_change_returns_reauthenticated_session_for_client(self):
        import os
        server=AuthTransport();original=server.request
        def request(method,path,**kwargs):
            if method=='PUT' and path=='/auth/v1/user':return {'id':server.row['auth_user_id']}
            return original(method,path,**kwargs)
        server.request=request
        with patch.dict(os.environ,AUTH_RATE_LIMIT_SECRET='local-test-secret-32-characters-only'):
            status,body,headers=invoke(load_api('auth'),{'action':'password','currentPassword':'current-test-87','newPassword':'new-test-password-87'},'test-token',server=server)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['session']['access_token'],'test-token')

    @classmethod
    def setUpClass(cls):
        cls.modules={name:load_api(name) for name in ['hwpx','hwpx-fill','rewrite','neis','supabase-admin']}

    def test_every_business_endpoint_requires_a_token_before_work(self):
        for name,module in self.modules.items():
            with self.subTest(api=name):
                status,body,headers=invoke(module,method='GET' if name=='neis' else 'POST')
                self.assertEqual(status,401)
                self.assertEqual(json.loads(body)['error']['code'],'AUTH_REQUIRED')

    def test_viewer_cannot_generate_or_rewrite_documents(self):
        server=AuthTransport();server.row['role']='viewer'
        for name in ['hwpx','hwpx-fill','rewrite']:
            with self.subTest(api=name):
                self.assertEqual(invoke(self.modules[name],token='test-token',server=server)[0],403)

    def test_inactive_token_cannot_use_any_endpoint(self):
        server=AuthTransport();server.row['is_active']=False
        for name,module in self.modules.items():
            with self.subTest(api=name):
                self.assertEqual(invoke(module,token='test-token',server=server,
                                       method='GET' if name=='neis' else 'POST')[0],401)

    def test_even_admin_ddl_and_other_schema_are_rejected(self):
        module=self.modules['supabase-admin']
        for operation,params in [('create_schema',{}),('move_table',{}),('rename_table',{}),
                                 ('list_tables',{'schema':'public'}),
                                 ('table_structure',{'table':'users;DROP TABLE users'})]:
            with self.subTest(operation=operation,params=params):
                self.assertEqual(invoke(module,{'operation':operation,'params':params},'test-token')[0],400)

    def test_upstream_exception_does_not_reflect_sensitive_text(self):
        module=self.modules['neis']
        with patch.object(module,'_fetch_neis',side_effect=RuntimeError('PRIVATE-ACCOUNT-123456789')):
            # Supply a valid query so the external boundary is actually reached.
            request=module.handler.__new__(module.handler)
            request.headers=Message();request.headers['Authorization']='Bearer test-token'
            request.path='/api/neis?q=test-school';request.wfile=io.BytesIO();request.client_address=('127.0.0.1',1)
            status=[];request.send_response=lambda code,*args:status.append(code)
            request.send_header=lambda *args:None;request.end_headers=lambda:None
            with patch.object(SupabaseServer,'from_environment',return_value=AuthTransport()):request.do_GET()
            self.assertNotIn(b'PRIVATE-ACCOUNT',request.wfile.getvalue())
            self.assertGreaterEqual(status[-1],500)

    def test_authenticated_fill_preserves_all_three_existing_templates(self):
        module=self.modules['hwpx-fill']
        for template in ['salary','receipt','minutes']:
            with self.subTest(template=template):
                status,body,headers=invoke(module,{'template':template,'documents':[{'fields':{},'filename':'test'}]},'test-token')
                self.assertEqual(status,200)
                self.assertTrue(body.startswith(b'PK'))
                self.assertEqual(headers.get('Cache-Control'),'no-store')


if __name__=='__main__':unittest.main()
