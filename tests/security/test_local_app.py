import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest

UID='10000000-0000-0000-0000-000000000001'
PID='20000000-0000-0000-0000-000000000001'

class Remote:
    url='https://virtual.supabase.co'
    key='PRIVATE_SERVICE_KEY'
    def __init__(self):
        self.calls=[]
        self.definitions={'comments':{'properties':{'board_id':{},'author_name':{}}}}
    def request(self,method,path,**options):
        self.calls.append((method,path,options))
        if '/users?' in path:return [{'id':UID,'name':'가상 관리자','role':'admin','is_active':True,'username':'virtual','email':'virtual@example.test'}]
        if path=='/rest/v1/':return {'definitions':self.definitions}
        if '/projects' in path:return [{'id':PID,'name':'가상 사업'}]
        if '/budget_executions' in path:return [{'id':'virtual-execution','project_id':PID,'amount':12000}]
        return []

class LocalAppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.local_app import create_server
        cls.temp=tempfile.TemporaryDirectory()
        cls.root=Path(cls.temp.name)
        (cls.root/'index.html').write_text('<html><head></head><body>virtual app</body></html>')
        (cls.root/'.env.local').write_text('SECRET=PRIVATE_VALUE')
        (cls.root/'assets').mkdir();(cls.root/'assets/credential.js').symlink_to(cls.root/'.env.local')
        (cls.root/'assets/app.js').write_text('virtual module')
        (cls.root/'account').mkdir();(cls.root/'account/private.csv').write_text('PRIVATE_RECORD')
        cls.remote=Remote()
        cls.server=create_server(cls.root,cls.remote,UID,port=0)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.temp.cleanup()
    def request(self,path,method='GET',body=None,headers=None,cookie=True):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=10)
        hdr=dict(headers or {})
        if cookie:hdr['X-BF-Local-Key']=self.launch_key()
        conn.request(method,path,body=body,headers=hdr);response=conn.getresponse()
        result=(response.status,dict(response.getheaders()),response.read());conn.close();return result
    def launch_key(self):
        from urllib.parse import urlsplit,parse_qs
        return parse_qs(urlsplit(self.server.launch_url).query)['launch'][0]
    def test_loopback_binding_and_no_login_bootstrap_never_exposes_service_key(self):
        self.assertEqual(self.server.server_address[0],'127.0.0.1')
        status,headers,body=self.request('/?launch='+self.launch_key(),cookie=False)
        self.assertEqual(status,200);self.assertIn(b'BF_LOCAL_CONFIG',body);self.assertIn(b'autoLogin',body)
        self.assertIn(self.launch_key().encode(),body);self.assertNotIn('Set-Cookie',headers)
        self.assertNotIn(b'PRIVATE_SERVICE_KEY',body)
    def test_admin_requests_require_this_launch_key_in_a_header(self):
        # Cookies are not port-scoped; the key travels only in a header that other origins cannot read or send.
        status,headers,body=self.request('/',cookie=False)
        self.assertEqual(status,200);self.assertNotIn(self.launch_key().encode(),body);self.assertNotIn('Set-Cookie',headers)
        status,headers,body=self.request('/?launch=wrong-key',cookie=False)
        self.assertEqual(status,403);self.assertIn('start-local.command'.encode(),body);self.assertNotIn(b'BF_LOCAL_CONFIG',body)
        for extra in ({},{'Cookie':'bf_local_session='+self.launch_key()},{'X-BF-Local-Key':'wrong-key'}):
            self.assertEqual(self.request('/api/local-session',headers=extra,cookie=False)[0],403)
        self.assertEqual(self.request('/api/local-session')[0],200)
    def test_public_app_modules_load_without_the_key(self):
        status,_,body=self.request('/assets/app.js',cookie=False)
        self.assertEqual((status,body),(200,b'virtual module'))
    def test_local_session_uses_active_business_admin_without_auth_password(self):
        status,_,body=self.request('/api/local-session')
        self.assertEqual(status,200);self.assertEqual(json.loads(body)['profile']['id'],UID)
        self.assertNotIn(b'password',body);self.assertNotIn(b'access_token',body)
    def test_missing_cookie_cannot_access_remote_data(self):
        self.assertEqual(self.request('/rest/v1/projects',cookie=False)[0],403)
    def test_foreign_origin_and_rebinding_host_are_rejected(self):
        self.assertEqual(self.request('/rest/v1/projects',headers={'Origin':'https://foreign.example'})[0],403)
        self.assertEqual(self.request('/',headers={'Host':'attacker.example'},cookie=False)[0],403)
    def test_rest_proxy_forces_bf_schema_and_keeps_pagination_headers(self):
        status,_,body=self.request('/rest/v1/projects?select=id,name',headers={'Accept-Profile':'public','Authorization':'Bearer forged'})
        self.assertEqual(status,200);self.assertEqual(json.loads(body)[0]['id'],PID)
        self.assertEqual(self.remote.calls[-1][2]['schema'],'bf')
    def test_no_arbitrary_rpc_auth_admin_or_other_application_bucket(self):
        for path in ['/rest/v1/rpc/exec_sql','/rest/v1/account_operations','/auth/v1/admin/users','/storage/v1/object/safecam-images/private.jpg']:
            self.assertIn(self.request(path)[0],(403,404))
    def test_credentials_account_files_and_encoded_traversal_are_never_static(self):
        for path in ['/.env.local','/account/private.csv','/%2e%2e/.env.local','/api/_auth.py','/docs/security/rollout-status.md','/assets/credential.js']:
            status,_,body=self.request(path)
            self.assertIn(status,(403,404));self.assertNotIn(b'PRIVATE',body)
    def test_known_directory_rpc_works_without_production_policy_cutover(self):
        status,_,body=self.request('/rest/v1/rpc/user_directory','POST',json.dumps({'project_uuid':PID}),{'Content-Type':'application/json'})
        self.assertEqual(status,200);self.assertEqual(json.loads(body),[{'id':UID,'name':'가상 관리자'}])
    def test_capabilities_report_execution_tax_columns_only_when_present(self):
        status,_,body=self.request('/rest/v1/rpc/app_capabilities','POST','{}',{'Content-Type':'application/json'})
        self.assertEqual(status,200);self.assertEqual(json.loads(body),{'comment_shape':'foreign_keys','comment_author_name':True,'execution_tax':False})
        self.remote.definitions={**self.remote.definitions,'budget_executions':{'properties':{'amount':{},'income_type':{}}}}
        try:self.assertTrue(json.loads(self.request('/rest/v1/rpc/app_capabilities','POST','{}',{'Content-Type':'application/json'})[2])['execution_tax'])
        finally:self.remote.definitions={'comments':{'properties':{'board_id':{},'author_name':{}}}}
    def test_missing_public_asset_table_is_explicitly_empty(self):
        status,_,body=self.request('/rest/v1/public_assets?select=file_path')
        self.assertEqual(status,200);self.assertEqual(json.loads(body),[])
    def test_local_profile_becoming_inactive_denies_subsequent_requests(self):
        original=self.remote.request
        def inactive(method,path,**opts):
            if '/users?' in path:return [{'id':UID,'role':'admin','is_active':False}]
            return original(method,path,**opts)
        self.remote.request=inactive
        try:self.assertEqual(self.request('/rest/v1/projects')[0],403)
        finally:self.remote.request=original

    def test_binary_storage_proxy_preserves_bytes_mime_and_range_headers(self):
        self.remote.relay=lambda method,path,data,headers,schema: (206,{'content-type':'image/png','content-range':'bytes 0-3/4'},b'\x89PNG')
        try:
            status,headers,body=self.request('/storage/v1/object/authenticated/project-files/virtual.png')
            self.assertEqual(status,206);self.assertEqual(body,b'\x89PNG')
            self.assertEqual(headers['Content-Type'],'image/png')
            self.assertEqual(headers['content-range'],'bytes 0-3/4')
        finally:del self.remote.relay

    def test_user_listing_is_read_only_and_does_not_select_auth_secrets(self):
        status,_,body=self.request('/rest/v1/users?select=*')
        self.assertEqual(status,200);self.assertEqual(json.loads(body)[0]['id'],UID)
        path=self.remote.calls[-1][1]
        self.assertNotIn('select=*',path);self.assertNotIn('password_hash',path);self.assertNotIn('auth_user_id',path)
        self.assertEqual(self.request('/rest/v1/users','PATCH','{}',{'Content-Type':'application/json'})[0],403)
    def test_korean_file_path_and_encoded_delimiters_remain_valid_upstream_urls(self):
        from urllib.parse import quote
        encoded='/storage/v1/object/authenticated/project-files/'+quote('가상 증빙?#.pdf',safe='')
        paths=[]
        def relay(method,path,data,headers,schema):
            path.encode('ascii');paths.append(path)
            return 200,{'content-type':'application/pdf'},b'%PDF-virtual'
        self.remote.relay=relay
        try:
            status,_,body=self.request(encoded)
            self.assertEqual(status,200);self.assertEqual(paths,[encoded]);self.assertEqual(body,b'%PDF-virtual')
        finally:del self.remote.relay

    def test_relationship_embeds_cannot_bypass_user_secret_projection(self):
        status,_,_=self.request('/rest/v1/project_members?select=*,users(*)')
        self.assertEqual(status,403)

    def test_page_reload_disconnect_does_not_raise_or_retry_error_response(self):
        class ClosedBrowser:
            command='GET'
            def send_response(self,*args):pass
            def send_header(self,*args):pass
            def end_headers(self):pass
            @property
            def wfile(self):return self
            def write(self,data):raise BrokenPipeError('browser disconnected')
        failures=[]
        try:self.server.RequestHandlerClass.reply(ClosedBrowser(),200,b'virtual response')
        except OSError as error:failures.append(type(error).__name__)
        self.assertEqual(failures,[])

class PrivateBucketTests(unittest.TestCase):
    def test_upload_preparation_creates_private_bucket_without_changing_legacy(self):
        from scripts.local_app import Upstream
        from api._supabase import ServiceError
        calls=[]
        remote=Upstream('https://virtual.supabase.co','PRIVATE')
        def request(method,path,**options):
            calls.append((method,path,options))
            # Storage may answer a missing bucket with HTTP 400; the bucket list avoids that ambiguity.
            if method=='GET' and path=='/storage/v1/bucket':return [{'id':'attachments','public':True}]
            if method=='GET':raise ServiceError(400)
            return {'id':'project-files','public':False}
        remote.request=request
        remote.ensure_private_bucket('project-files')
        self.assertEqual(calls[-1][2]['body']['public'],False)
        self.assertFalse(any('attachments' in path for method,path,options in calls))
    def test_existing_public_bucket_is_not_used_for_private_upload(self):
        from scripts.local_app import Upstream
        from api._auth import AuthError
        remote=Upstream('https://virtual.supabase.co','PRIVATE')
        remote.request=lambda *args,**kwargs: [{'id':'project-files','public':True}]
        with self.assertRaises(AuthError):remote.ensure_private_bucket('project-files')
