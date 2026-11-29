import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from api._account import AccountService,AccountError
from api._supabase import ServiceError
from test_accounts import AccountTransport,UID
from test_existing_api_access import invoke,load_api
from test_auth_api import AuthTransport
from test_evidence_migration import EvidenceTransport,PID
from scripts.migrate_evidence import resume_manifest,plan_evidence

class FinalReviewTests(unittest.TestCase):
    def test_truncated_supabase_response_is_a_service_error(self):
        # A body cut off mid-read must reach the callers' ServiceError compensation paths.
        import http.client
        from unittest.mock import Mock
        from api._supabase import SupabaseServer
        class Truncated:
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self,*args):raise http.client.IncompleteRead(b'partial',10)
        server=SupabaseServer('https://virtual.supabase.co','PRIVATE')
        server.opener=Mock();server.opener.open=Mock(return_value=Truncated())
        with self.assertRaises(ServiceError):server.request('PUT','/auth/v1/admin/users/x',body={})
        with self.assertRaises(ServiceError):server.download('project-files','p/x.png')
        # The error body of a failed response can be cut off as well.
        from urllib.error import HTTPError
        class TruncatedError(HTTPError):
            def read(self,*args):raise http.client.IncompleteRead(b'partial',10)
        import io
        def fail(*args,**kwargs):raise TruncatedError('https://virtual.supabase.co',400,'bad',{},io.BytesIO(b''))
        server.opener.open=Mock(side_effect=fail)
        with self.assertRaises(ServiceError):server.download('project-files','p/x.png')
        from scripts.local_app import Upstream
        relay=Upstream('https://virtual.supabase.co','PRIVATE');relay.opener=server.opener
        with self.assertRaises(ServiceError):relay.relay('GET','/rest/v1/projects',None,{})

    def test_auth_commit_then_lost_response_is_recoverable(self):
        for created in (False,True):
            server=AccountTransport();original=server.request
            def request(method,path,**kwargs):
                result=original(method,path,**kwargs)
                if method=='POST' and path=='/auth/v1/admin/users':raise ServiceError(503)
                return result
            server.request=request;service=AccountService(server)
            with self.assertRaises(AccountError):
                if created:service.create({'username':'new','email':'new@example.test','name':'New','role':'staff'},'correct-password-87')
                else:service.link_existing(UID,'correct-password-87')
            op=next(iter(server.operations.values()))
            self.assertEqual(op['state'],'needs_recovery')
            self.assertIn(op['user_id'],server.users)
            self.assertEqual(service.recover(op['id'])['state'],'rolled_back')
            self.assertEqual(server.auth,{})
            self.assertIn(UID,server.users)

    def test_admin_can_explicitly_assign_projects_but_staff_cannot(self):
        server=AuthTransport();calls=[];original=server.request
        def request(method,path,**kwargs):
            if path=='/rest/v1/rpc/set_project_members':calls.append(kwargs['body']);return [PID]
            return original(method,path,**kwargs)
        server.request=request
        fields={'id':server.row['id'],'project_ids':[PID]}
        status,body,_=invoke(load_api('admin-users'),{'action':'projects','fields':fields},'test-token',server=server)
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['profile']['project_ids'],[PID])
        self.assertEqual(calls,[{'user_uuid':server.row['id'],'project_uuids':[PID]}])
        server.row['role']='staff';calls.clear()
        self.assertEqual(invoke(load_api('admin-users'),{'action':'projects','fields':fields},'test-token',server=server)[0],403)
        self.assertEqual(calls,[])

    def test_manifest_missing_origin_or_version_refuses_all_mutation(self):
        server=EvidenceTransport()
        for manifest in ({'entries':plan_evidence(server)},{'server_url':server.url,'version':99,'entries':plan_evidence(server)}):
            with tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/'manifest.json';path.write_text(json.dumps(manifest))
                before=dict(server.files)
                with self.assertRaises(ValueError):resume_manifest(path,server,'copy')
                self.assertEqual(server.files,before)

    def test_private_canonical_gallery_photo_can_be_explicitly_approved(self):
        server=EvidenceTransport();gid='50000000-0000-0000-0000-000000000001';path=PID+'/'+gid+'/photo.png'
        content=b'virtual photo'
        server.rows['galleries']=[{'id':gid,'project_id':PID,'bucket_id':'project-files','image_path':path,'is_public':True,'category':'활동사진'}]
        server.rows['users']=[{'id':UID,'role':'admin','is_active':True}]
        server.files['project-files',path]=content
        entries=plan_evidence(server,[{'gallery_id':gid,'reference_column':'image_path','sha256':hashlib.sha256(content).hexdigest(),'approved_by':UID}])
        self.assertEqual(next(e for e in entries if e['reference_table']=='galleries')['target_bucket'],'newsletter-assets')
