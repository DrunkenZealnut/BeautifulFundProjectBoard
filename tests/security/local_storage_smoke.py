"""Explicit integration check: virtual data, isolated local Supabase only."""
import json
from pathlib import Path
import subprocess
import sys
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.security_db import LOCAL
from api._supabase import SupabaseServer
from scripts.migrate_evidence import plan_evidence,copy_and_verify,switch_reference,cleanup_source

def main():
    config=json.loads(subprocess.check_output(['supabase','--workdir',str(LOCAL),'status','-o','json'],stderr=subprocess.DEVNULL))
    if config['API_URL']!='http://127.0.0.1:56321':raise RuntimeError('Only isolated local project is allowed')
    server=SupabaseServer(config['API_URL'],config['SERVICE_ROLE_KEY'])
    uid='10000000-0000-0000-0000-000000000002';pid='20000000-0000-0000-0000-000000000001'
    did=str(uuid4());source='execution/local-'+did+'.txt';content=b'virtual local storage integration'
    auth_id=None;entry=None
    old=server.request('GET','/rest/v1/users?id=eq.'+uid+'&select=auth_user_id',schema='bf')[0]['auth_user_id']
    if old:raise RuntimeError('Reset the isolated fixture before this check')
    try:
        user=server.request('POST','/auth/v1/admin/users',body={'email':'storage-'+did+'@example.test','password':'local-test-password-87','email_confirm':True})
        auth_id=user['id']
        server.request('PATCH','/rest/v1/users?id=eq.'+uid,schema='bf',body={'auth_user_id':auth_id})
        server.request('POST','/rest/v1/project_members',schema='bf',body={'project_id':pid,'user_id':uid})
        server.request('POST','/rest/v1/documents',schema='bf',body={'id':did,'execution_id':'30000000-0000-0000-0000-000000000001','document_name':'local test only','bucket_id':'attachments','file_path':source,'uploaded_by':uid})
        server.upload('attachments',source,content)
        entry=next(e for e in plan_evidence(server) if e['reference_id']==did)
        entry=switch_reference(copy_and_verify(entry,server),server)
        assert entry['state']=='referenced',entry.get('reason')
        token=server.request('POST','/auth/v1/token?grant_type=password',body={'email':user['email'],'password':'local-test-password-87'})['access_token']
        def download(public=False):
            url=server.url+'/storage/v1/object/'+('public/' if public else 'authenticated/')+entry['target_bucket']+'/'+entry['target_path']
            headers={} if public else {'apikey':config['ANON_KEY'],'Authorization':'Bearer '+token}
            try:
                with urlopen(Request(url,headers=headers)) as response:return response.status,response.read()
            except HTTPError as error:return error.code,b''
        assert download(True)[0]>=400
        assert download()==(200,content)
        entry=cleanup_source(entry,server);assert entry['state']=='cleaned'
        assert cleanup_source(entry,server)['state']=='cleaned'
        assert download()==(200,content)
        print('Local Storage: copy, anonymous denial, assigned staff download, cleanup and resume PASS')
    finally:
        if entry:server.remove(entry['target_bucket'],entry['target_path'])
        server.remove('attachments',source)
        server.request('DELETE','/rest/v1/documents?id=eq.'+did,schema='bf')
        server.request('DELETE','/rest/v1/project_members?user_id=eq.'+uid,schema='bf')
        server.request('PATCH','/rest/v1/users?id=eq.'+uid,schema='bf',body={'auth_user_id':None})
        if auth_id:server.request('DELETE','/auth/v1/admin/users/'+auth_id)

if __name__=='__main__':main()
