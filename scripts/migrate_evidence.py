"""Plan, verify, switch and clean up private evidence without guessing project ownership."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tempfile
from urllib.parse import quote,unquote,urlsplit
from uuid import UUID
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from api._supabase import SupabaseServer,ServiceError

BUCKETS={'attachments','execution-evidence','project-files','organization-private','newsletter-assets'}
TABLES=('budget_executions','boards','galleries','documents','attachments','system_settings')


def all_rows(server,table):
    rows=[];cursor=''
    while True:
        query='/rest/v1/'+table+'?select=*&order=id.asc&limit=500'
        if cursor:query+='&id=gt.'+cursor
        page=server.request('GET',query,schema='bf')
        if not isinstance(page,list):raise ValueError('Incomplete inventory')
        if not page:return rows
        next_cursor=page[-1]['id']
        if next_cursor<=cursor:raise ValueError('Unstable inventory pagination')
        rows.extend(page);cursor=next_cursor


def source_location(server,bucket,path):
    if not isinstance(path,str) or not path:return None
    if path.startswith('storage://'):
        parsed=urlsplit(path);bucket=parsed.netloc;path=unquote(parsed.path.lstrip('/'))
    elif path.startswith(('https://','http://')):
        parsed=urlsplit(path)
        if parsed.netloc!=urlsplit(server.url).netloc:return None
        prefix='/storage/v1/object/'
        if not parsed.path.startswith(prefix):return None
        suffix=parsed.path[len(prefix):]
        if suffix.startswith(('public/','authenticated/')):suffix=suffix.split('/',1)[1]
        if '/' not in suffix:return None
        bucket,path=suffix.split('/',1);path=unquote(path)
    if bucket not in BUCKETS or path.startswith('/') or any(p in ('..','.') for p in path.split('/')):
        return None
    return bucket,path


def project_for(row,table,maps):
    if table=='documents':
        return maps['budget_executions'].get(row.get('execution_id'),{}).get('project_id')
    if table=='attachments':
        parents=[('execution_id','budget_executions'),('board_id','boards'),('gallery_id','galleries')]
        chosen=[(key,parent) for key,parent in parents if row.get(key)]
        if len(chosen)!=1:return None
        key,parent=chosen[0];return maps[parent].get(row[key],{}).get('project_id')
    if table=='galleries':
        project=row.get('project_id')
        if row.get('execution_id') and maps['budget_executions'].get(row['execution_id'],{}).get('project_id')!=project:
            return None
        return project
    return None


def validate_approval(entry,server):
    approval=entry.get('public_approval')
    if not approval:return
    if entry['reference_table']!='galleries' or entry['reference_column'] not in ('image_path','thumbnail_path'):
        raise ValueError('Only reviewed gallery photos may be public')
    rows=server.request('GET','/rest/v1/galleries?id=eq.'+entry['reference_id']+'&select=*',schema='bf')
    admins=server.request('GET','/rest/v1/users?id=eq.'+approval['approved_by']+'&select=id,role,is_active',schema='bf')
    if len(rows)!=1 or rows[0].get('category')=='영수증' or rows[0].get('execution_id') or not rows[0].get('is_public') or rows[0].get('project_id')!=entry['project_id']:
        raise ValueError('Photo is not eligible for publication')
    if len(admins)!=1 or admins[0].get('role')!='admin' or not admins[0].get('is_active'):
        raise ValueError('Approval requires an active administrator')
    source=(entry['source_bucket'],entry['source_path'])
    galleries={row['id']:row for row in all_rows(server,'galleries')}
    for table in ('documents','attachments','galleries','system_settings'):
        for row in all_rows(server,table):
            private=(table=='documents' or (table=='system_settings' and row.get('setting_key')=='org_seal')
                     or (table=='attachments' and (row.get('execution_id') or galleries.get(row.get('gallery_id'),{}).get('category')=='영수증'))
                     or (table=='galleries' and (row.get('execution_id') or row.get('category')=='영수증')))
            if not private:continue
            for column in ('file_path','image_path','thumbnail_path','setting_value'):
                bucket='thumbnail_bucket_id' if column=='thumbnail_path' else 'bucket_id'
                if source_location(server,row.get(bucket) or row.get('bucket_id') or 'attachments',row.get(column))==source:
                    raise ValueError('Photo is also referenced as private evidence')


def plan_evidence(server,approved_assets=None):
    maps={t:{r['id']:r for r in all_rows(server,t)} for t in TABLES}
    entries=[]
    for table in ('documents','attachments','galleries','system_settings'):
        for row in maps[table].values():
            columns=['image_path','thumbnail_path'] if table=='galleries' else ['setting_value'] if table=='system_settings' else ['file_path']
            if table=='system_settings' and row.get('setting_key')!='org_seal':continue
            for column in columns:
                value=row.get(column)
                if not value or (column=='setting_value' and not str(value).startswith(('http://','https://','storage://'))):continue
                bucket_column='thumbnail_bucket_id' if column=='thumbnail_path' else 'bucket_id'
                location=source_location(server,row.get(bucket_column) or row.get('bucket_id') or 'attachments',value)
                entry={'reference_table':table,'reference_id':row['id'],'reference_column':column,
                       'bucket_column':bucket_column,'original_value':value,'state':'planned',
                       'original_bucket':row.get(bucket_column),'bytes':None,'sha256':None}
                if not location:
                    entry.update(state='blocked',reason='unknown_storage_reference');entries.append(entry);continue
                bucket,path=location
                entry.update(source_bucket=bucket,source_path=path)
                if table=='system_settings':
                    entry.update(target_bucket='organization-private',project_id=None,
                                 target_path='organization/'+row['id']+'/'+PurePosixPath(path).name)
                else:
                    project=project_for(row,table,maps)
                    if not project:
                        entry.update(state='blocked',reason='unassigned_or_ambiguous_parent');entries.append(entry);continue
                    # 원본과 썸네일이 같은 파일 이름이어도 대상이 겹치지 않게 썸네일은 하위 폴더에 둔다
                    folder='thumbnail/' if column=='thumbnail_path' else ''
                    entry.update(project_id=project,target_bucket='execution-evidence' if table=='documents' else 'project-files',
                                 target_path=project+'/'+row['id']+'/'+folder+PurePosixPath(path).name)
                    if table=='galleries':
                        entry.update(category=row.get('category'),is_public=row.get('is_public'),execution_id=row.get('execution_id'))
                if bucket==entry['target_bucket'] and path==entry['target_path']:
                    if not any(a.get('gallery_id')==row['id'] and a.get('reference_column')==column for a in approved_assets or []):
                        continue
                entries.append(entry)
    for approval in approved_assets or []:
        try:
            UUID(approval['gallery_id']);UUID(approval['approved_by'])
            digest=approval['sha256']
            if len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):raise ValueError('Invalid digest')
            matches=[e for e in entries if e['reference_table']=='galleries' and e['reference_id']==approval['gallery_id'] and e['reference_column']==approval['reference_column'] and e['state']=='planned']
            if len(matches)!=1:raise ValueError('Approval does not identify one planned photo')
            entry=matches[0];entry['public_approval']=dict(approval)
            validate_approval(entry,server)
            entry.update(target_bucket='newsletter-assets',sha256=digest)
        except (KeyError,TypeError):raise ValueError('Invalid public approval') from None
    return entries


def copy_and_verify(entry,server):
    entry=dict(entry)
    if entry['state'] in ('referenced','cleaned'):return entry
    if not entry.get('target_bucket'):return entry
    try:
        validate_approval(entry,server)
        source=server.download(entry['source_bucket'],entry['source_path'])
        digest=hashlib.sha256(source).hexdigest()
        if entry.get('sha256') and entry['sha256']!=digest:
            entry.update(state='blocked',reason='source_changed');return entry
        if entry.get('public_approval'):
            assets=server.request('GET','/rest/v1/public_assets?file_path=eq.'+quote(entry['target_path'],safe='')+'&select=*',schema='bf')
            asset=dict(file_path=entry['target_path'],source_gallery_id=entry['reference_id'],project_id=entry['project_id'],sha256=digest,approved_by=entry['public_approval']['approved_by'])
            if assets and any(assets[0].get(k)!=v for k,v in asset.items()):raise ValueError('Conflicting public asset approval')
            if not assets:server.request('POST','/rest/v1/public_assets',body=asset,schema='bf')
        try:target=server.download(entry['target_bucket'],entry['target_path'])
        except ServiceError as exc:
            if exc.status!=404:raise
            server.upload(entry['target_bucket'],entry['target_path'],source)
            target=server.download(entry['target_bucket'],entry['target_path'])
        if target!=source:
            entry.update(state='blocked',reason='copy_bytes_mismatch');return entry
        entry.update(state='copied_verified',sha256=digest,bytes=len(source));entry.pop('reason',None)
    except (ServiceError,ValueError):entry.update(state='blocked',reason='copy_or_approval_failure')
    return entry


def switch_reference(entry,server):
    entry=dict(entry)
    if entry['state'] in ('referenced','cleaned'):return entry
    if entry['state']!='copied_verified':return entry
    try:
        validate_approval(entry,server)
        target=server.download(entry['target_bucket'],entry['target_path'])
        if hashlib.sha256(target).hexdigest()!=entry['sha256']:
            entry.update(state='blocked',reason='target_changed');return entry
        source=server.download(entry['source_bucket'],entry['source_path'])
        if hashlib.sha256(source).hexdigest()!=entry['sha256']:
            entry.update(state='blocked',reason='source_changed');return entry
        table=entry['reference_table'];column=entry['reference_column'];record_id=entry['reference_id']
        rows=server.request('GET','/rest/v1/'+table+'?id=eq.'+record_id+'&select=*',schema='bf')
        if len(rows)!=1:
            entry.update(state='blocked',reason='missing_reference');return entry
        row=rows[0]
        if table!='system_settings':
            maps={t:{r['id']:r for r in all_rows(server,t)} for t in ('budget_executions','boards','galleries')}
            if project_for(row,table,maps)!=entry['project_id']:
                entry.update(state='blocked',reason='project_changed');return entry
        value='storage://'+entry['target_bucket']+'/'+entry['target_path'] if table=='system_settings' else entry['target_path']
        if row.get(column)==value and (table=='system_settings' or row.get(entry['bucket_column'])==entry['target_bucket']):
            entry.update(state='referenced');return entry
        if row.get(column)!=entry['original_value'] or (table!='system_settings' and row.get(entry['bucket_column'])!=entry.get('original_bucket')):
            entry.update(state='blocked',reason='reference_changed');return entry
        update={column:value}
        if table!='system_settings':update[entry['bucket_column']]=entry['target_bucket']
        query='/rest/v1/'+table+'?id=eq.'+record_id+'&'+column+'=eq.'+quote(entry['original_value'],safe='')
        if table!='system_settings':
            query+='&'+entry['bucket_column']+('=is.null' if entry.get('original_bucket') is None else '=eq.'+quote(entry['original_bucket'],safe=''))
        changed=server.request('PATCH',query,schema='bf',body=update)
        if len(changed)!=1:
            entry.update(state='blocked',reason='reference_conflict');return entry
        entry.update(state='referenced');entry.pop('reason',None)
    except ServiceError:entry['reason']='reference_service_failure'
    except ValueError:entry.update(state='blocked',reason='approval_changed')
    return entry


def cleanup_source(entry,server):
    entry=dict(entry)
    if entry['state']!='referenced':return entry
    try:
        target=server.download(entry['target_bucket'],entry['target_path'])
        if hashlib.sha256(target).hexdigest()!=entry['sha256']:
            entry.update(state='blocked',reason='target_changed');return entry
        for table in ('documents','attachments','galleries','system_settings'):
            for row in all_rows(server,table):
                columns=['image_path','thumbnail_path'] if table=='galleries' else ['setting_value'] if table=='system_settings' else ['file_path']
                for column in columns:
                    bucket_column='thumbnail_bucket_id' if column=='thumbnail_path' else 'bucket_id'
                    location=source_location(server,row.get(bucket_column) or row.get('bucket_id') or 'attachments',row.get(column))
                    if location==(entry['source_bucket'],entry['source_path']):
                        entry['reason']='remaining_reference';return entry
        # Keep sources used by stored newsletter snapshots; those need a reviewed public asset conversion.
        for newsletter in all_rows(server,'newsletters'):
            if entry['source_path'] in json.dumps(newsletter,ensure_ascii=False):
                entry['reason']='newsletter_reference';return entry
        try:
            source=server.download(entry['source_bucket'],entry['source_path'])
            if hashlib.sha256(source).hexdigest()!=entry['sha256']:
                entry.update(state='blocked',reason='source_changed');return entry
            server.remove(entry['source_bucket'],entry['source_path'])
        except ServiceError as exc:
            if exc.status!=404:raise
        entry.update(state='cleaned');entry.pop('reason',None)
    except ServiceError:entry['reason']='cleanup_service_failure'
    return entry


def save_manifest(path,manifest):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix='.bf-evidence-',dir=path.parent)
    try:
        with os.fdopen(fd,'w') as file:json.dump(manifest,file,ensure_ascii=False,indent=2);file.flush();os.fsync(file.fileno())
        os.chmod(temp,0o600);os.replace(temp,path)
    finally:
        if os.path.exists(temp):os.unlink(temp)


def resume_manifest(path,server,phase):
    if phase not in ('copy','switch','cleanup'):raise ValueError('Unknown migration phase')
    path=Path(path);manifest=json.loads(path.read_text())
    if manifest.get('version')!=1 or manifest.get('server_url')!=server.url:
        raise ValueError('Manifest belongs to another Supabase instance')
    function={'copy':copy_and_verify,'switch':switch_reference,'cleanup':cleanup_source}[phase]
    for i,entry in enumerate(manifest['entries']):
        manifest['entries'][i]=function(entry,server)
        save_manifest(path,manifest)
    save_manifest(path,manifest)
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase',choices=['plan','copy','switch','cleanup'],nargs='?',default='plan')
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--approved-assets',type=Path,help='Reviewed gallery ID, column, SHA-256 and active admin ID list (plan only)')
    args=parser.parse_args()
    try:
        key=os.environ.get('SUPABASE_SERVICE_ROLE_KEY') or getpass.getpass('Service role key: ')
        server=SupabaseServer(os.environ.get('VITE_SUPABASE_URL',''),key)
        if args.phase=='plan':
            if args.manifest.exists():raise ValueError('Existing manifest must be resumed, not overwritten.')
            approvals=json.loads(args.approved_assets.read_text()) if args.approved_assets else None
            result={'version':1,'server_url':server.url,'entries':plan_evidence(server,approvals)};save_manifest(args.manifest,result)
        else:result=resume_manifest(args.manifest,server,args.phase)
        counts={state:sum(e['state']==state for e in result['entries']) for state in ('planned','copied_verified','referenced','cleaned','blocked')}
        print(json.dumps(counts));return int(counts['blocked']>0)
    except (ServiceError,ValueError,OSError):
        print('Evidence migration could not complete. Source files were retained where verification was incomplete.')
        return 1


if __name__=='__main__':raise SystemExit(main())
