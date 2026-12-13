"""Catch unverified deletion, cross-reference loss and unsafe public classification."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from scripts.migrate_evidence import plan_evidence,copy_and_verify,switch_reference,cleanup_source,resume_manifest
from api._supabase import ServiceError
from api._supabase import SupabaseServer
from unittest.mock import Mock
from urllib.error import HTTPError
from io import BytesIO

PID='20000000-0000-0000-0000-000000000001'
EID='30000000-0000-0000-0000-000000000001'
DID='40000000-0000-0000-0000-000000000001'


class EvidenceTransport:
    url='http://localhost:56321'
    def __init__(self):
        self.rows={'budget_executions':[{'id':EID,'project_id':PID}],
                   'documents':[{'id':DID,'execution_id':EID,'bucket_id':'attachments','file_path':'execution/'+EID+'/test.txt'}],
                   'attachments':[],'boards':[],'galleries':[],'system_settings':[],'users':[],'public_assets':[]}
        self.files={('attachments','execution/'+EID+'/test.txt'):b'virtual evidence bytes'}
        self.corrupt=False
        self.fail_reference=False

    def request(self,method,path,*,body=None,schema=None,bearer=None):
        from urllib.parse import urlsplit,parse_qs
        table=urlsplit(path).path.rsplit('/',1)[1]
        query=parse_qs(urlsplit(path).query)
        rows=self.rows.get(table,[])
        for key,values in query.items():
            if values[0].startswith('eq.'):rows=[r for r in rows if str(r.get(key))==values[0][3:]]
            if values[0].startswith('gt.'):rows=[r for r in rows if r['id']>values[0][3:]]
        if method=='GET':return copy.deepcopy(sorted(rows,key=lambda r:r['id']))
        if method=='PATCH':
            if self.fail_reference:raise ServiceError(503)
            for row in rows:row.update(body)
            return copy.deepcopy(rows)
        if method=='POST':
            self.rows[table].append(copy.deepcopy(body));return [body.copy()]
        raise AssertionError((method,path))

    def download(self,bucket,path):
        if (bucket,path) not in self.files:raise ServiceError(404)
        return self.files[bucket,path]

    def upload(self,bucket,path,data):
        if (bucket,path) in self.files:raise ServiceError(409)
        self.files[bucket,path]=b'corrupted bytes' if self.corrupt else data

    def remove(self,bucket,path):self.files.pop((bucket,path),None)


class EvidenceTests(unittest.TestCase):
    def test_migrated_image_keeps_image_content_type(self):
        server=SupabaseServer('http://localhost:56321','local-test-key');server.opener=Mock()
        server.opener.open.return_value.__enter__=Mock(return_value=BytesIO(b'{}'))
        server.opener.open.return_value.__exit__=Mock(return_value=False)
        server.upload('organization-private','organization/virtual/seal.png',b'virtual bytes')
        request=server.opener.open.call_args.args[0]
        self.assertEqual(request.get_header('Content-type'),'image/png')

    def test_storage_not_found_payload_normalizes_http_400_to_404(self):
        server=SupabaseServer('http://localhost:56321','local-test-key')
        server.opener=Mock()
        server.opener.open.side_effect=HTTPError('http://localhost',400,'Bad Request',{},BytesIO(b'{"statusCode":"404","error":"not_found"}'))
        with self.assertRaises(ServiceError) as error:server.download('execution-evidence','absent.txt')
        self.assertEqual(error.exception.status,404)
    def public_fixture(self,category='활동사진',execution_id=None):
        server=EvidenceTransport()
        gid='50000000-0000-0000-0000-000000000001'
        server.rows['galleries']=[dict(id=gid,project_id=PID,bucket_id='attachments',image_path='photo.jpg',category=category,execution_id=execution_id,is_public=True)]
        server.files['attachments','photo.jpg']=b'approved virtual photo'
        uid='10000000-0000-0000-0000-000000000001'
        server.rows['users']=[dict(id=uid,role='admin',is_active=True)]
        approval=dict(gallery_id=gid,reference_column='image_path',approved_by=uid,sha256=hashlib.sha256(b'approved virtual photo').hexdigest())
        return server,approval

    def test_only_explicit_hash_bound_admin_approval_can_publish_photo(self):
        server,approval=self.public_fixture()
        entries=plan_evidence(server,approved_assets=[approval])
        entry=next(e for e in entries if e['reference_table']=='galleries')
        self.assertEqual(entry['target_bucket'],'newsletter-assets')
        entry=switch_reference(copy_and_verify(entry,server),server)
        self.assertEqual(entry['state'],'referenced')
        self.assertEqual(server.rows['public_assets'][0]['sha256'],approval['sha256'])
        self.assertEqual(server.rows['galleries'][0]['bucket_id'],'newsletter-assets')

    def test_receipts_and_execution_photos_cannot_be_approved_public(self):
        for category,execution in [('영수증',None),('활동사진',EID)]:
            server,approval=self.public_fixture(category,execution)
            with self.assertRaises(ValueError):plan_evidence(server,approved_assets=[approval])
            self.assertFalse(any(b=='newsletter-assets' for b,p in server.files))

    def test_photo_shared_with_financial_evidence_cannot_be_published(self):
        server,approval=self.public_fixture()
        server.rows['documents'][0].update(file_path='photo.jpg',bucket_id='attachments')
        with self.assertRaises(ValueError):plan_evidence(server,approved_assets=[approval])
        self.assertFalse(any(bucket=='newsletter-assets' for bucket,path in server.files))

    def test_changed_content_or_inactive_approver_prevents_public_upload(self):
        for change in ('content','approver'):
            server,approval=self.public_fixture()
            entry=next(e for e in plan_evidence(server,approved_assets=[approval]) if e['reference_table']=='galleries')
            if change=='content':server.files['attachments','photo.jpg']=b'changed photo'
            else:server.rows['users'][0]['is_active']=False
            self.assertEqual(copy_and_verify(entry,server)['state'],'blocked')
            self.assertFalse(any(b=='newsletter-assets' for b,p in server.files))

    def test_corrupt_copy_blocks_switch_and_preserves_source(self):
        server=EvidenceTransport();server.corrupt=True
        entry=copy_and_verify(plan_evidence(server)[0],server)
        self.assertEqual(entry['state'],'blocked')
        self.assertEqual(server.rows['documents'][0]['bucket_id'],'attachments')
        self.assertIn(('attachments',entry['source_path']),server.files)

    def test_verified_copy_switch_and_cleanup_keep_original_record_id(self):
        server=EvidenceTransport();entry=copy_and_verify(plan_evidence(server)[0],server)
        self.assertEqual(entry['state'],'copied_verified')
        self.assertEqual(entry['sha256'],hashlib.sha256(b'virtual evidence bytes').hexdigest())
        entry=switch_reference(entry,server)
        self.assertEqual(server.rows['documents'][0]['id'],DID)
        self.assertEqual(server.rows['documents'][0]['bucket_id'],'execution-evidence')
        entry=cleanup_source(entry,server)
        self.assertEqual(entry['state'],'cleaned')
        self.assertNotIn(('attachments',entry['source_path']),server.files)
        self.assertEqual(server.files[entry['target_bucket'],entry['target_path']],b'virtual evidence bytes')

    def test_gallery_original_and_thumbnail_with_same_name_both_migrate(self):
        server=EvidenceTransport();gid='50000000-0000-0000-0000-000000000002'
        server.rows['galleries']=[{'id':gid,'project_id':PID,'bucket_id':'attachments','thumbnail_bucket_id':'attachments',
                                   'image_path':'original/photo.jpg','thumbnail_path':'thumb/photo.jpg','category':'활동사진','is_public':False}]
        server.files['attachments','original/photo.jpg']=b'original bytes'
        server.files['attachments','thumb/photo.jpg']=b'thumbnail bytes'
        entries=[e for e in plan_evidence(server) if e['reference_table']=='galleries']
        self.assertEqual(len({e['target_path'] for e in entries}),2)
        for entry in entries:self.assertEqual(copy_and_verify(entry,server)['state'],'copied_verified')

    def test_one_remaining_reference_prevents_source_deletion(self):
        server=EvidenceTransport()
        server.rows['documents'].append(dict(server.rows['documents'][0],id='40000000-0000-0000-0000-000000000002'))
        entry=switch_reference(copy_and_verify(plan_evidence(server)[0],server),server)
        entry=cleanup_source(entry,server)
        self.assertEqual(entry['state'],'referenced')
        self.assertIn(('attachments',entry['source_path']),server.files)

    def test_copy_checkpoint_can_resume_and_manifest_is_private(self):
        server=EvidenceTransport();entry=copy_and_verify(plan_evidence(server)[0],server)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'manifest.json';path.write_text(json.dumps({'version':1,'server_url':server.url,'entries':[entry]}))
            result=resume_manifest(path,server,'switch')
            self.assertEqual(result['entries'][0]['state'],'referenced')
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            self.assertEqual(resume_manifest(path,server,'switch')['entries'][0]['state'],'referenced')
            self.assertEqual(resume_manifest(path,server,'cleanup')['entries'][0]['state'],'cleaned')
            self.assertEqual(resume_manifest(path,server,'cleanup')['entries'][0]['state'],'cleaned')

    def test_manifest_for_another_server_never_mutates_storage(self):
        server=EvidenceTransport()
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'manifest.json'
            path.write_text(json.dumps({'version':1,'server_url':'https://other.example','entries':plan_evidence(server)}))
            with self.assertRaises(ValueError):resume_manifest(path,server,'copy')
            self.assertEqual(len(server.files),1)

    def test_failed_reference_write_preserves_verified_copy_for_retry(self):
        server=EvidenceTransport();server.fail_reference=True
        entry=switch_reference(copy_and_verify(plan_evidence(server)[0],server),server)
        self.assertEqual(entry['state'],'copied_verified')
        server.fail_reference=False
        self.assertEqual(switch_reference(entry,server)['state'],'referenced')

    def test_unassigned_and_ambiguous_references_are_never_public(self):
        server=EvidenceTransport();server.rows['budget_executions'][0]['project_id']=None
        entry=plan_evidence(server)[0]
        self.assertEqual(entry['state'],'blocked')
        self.assertNotEqual(entry.get('target_bucket'),'newsletter-assets')
        server.rows['attachments']=[dict(id='70000000-0000-0000-0000-000000000001',execution_id=EID,
                                          board_id='50000000-0000-0000-0000-000000000001',gallery_id=None,
                                          file_path='mixed.txt',bucket_id='attachments')]
        self.assertTrue(all(e.get('target_bucket')!='newsletter-assets' for e in plan_evidence(server)))

    def test_source_change_after_copy_blocks_reference_switch(self):
        server=EvidenceTransport();entry=copy_and_verify(plan_evidence(server)[0],server)
        server.files[entry['source_bucket'],entry['source_path']]=b'new source version'
        result=switch_reference(entry,server)
        self.assertEqual(result['state'],'blocked')
        self.assertEqual(server.rows['documents'][0]['bucket_id'],'attachments')

    def test_repeating_copy_after_cleanup_does_not_regress_manifest_state(self):
        server=EvidenceTransport();entry=cleanup_source(switch_reference(copy_and_verify(plan_evidence(server)[0],server),server),server)
        self.assertEqual(copy_and_verify(entry,server)['state'],'cleaned')

    def test_canonical_remaining_reference_also_prevents_cleanup(self):
        server=EvidenceTransport();old=server.rows['documents'][0]
        old_path=PID+'/'+DID+'/test.txt'
        server.files['execution-evidence',old_path]=server.files.pop(('attachments',old['file_path']))
        old.update(bucket_id='execution-evidence',file_path=old_path)
        server.rows['documents'].append(dict(old,id='40000000-0000-0000-0000-000000000002'))
        entry=switch_reference(copy_and_verify(plan_evidence(server)[0],server),server)
        self.assertEqual(cleanup_source(entry,server)['state'],'referenced')
        self.assertIn(('execution-evidence',old_path),server.files)


if __name__=='__main__':unittest.main()
