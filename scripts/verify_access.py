#!/usr/bin/env python3
"""Read-only access audit. Output includes check names/statuses, never response bodies."""
import argparse
from dataclasses import dataclass
import getpass
import json
from pathlib import Path
import subprocess
import urllib.error
import urllib.parse
import urllib.request


@dataclass(frozen=True)
class Session:
    access_token: str
    api_key: str


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(method, url, headers, body):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=20) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise ValueError('Response limit')
            try:
                value = json.loads(raw)
            except (ValueError, UnicodeError):
                value = raw
            return response.status, value
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
        return status, None


def verify_access(base_url: str, sessions: dict[str, Session], project_ids: dict[str, str], *,
                  transport=request, api_base_url=None, browser_status=None, inventory_status=None,
                  local_write_checks=False) -> dict:
    """Use own/foreign fixture project IDs. Missing prerequisites remain not_run.

    local_write_checks only invokes the isolated pgTAP suite; it never writes to
    the supplied remote URL. Real verification tokens are supplied by the operator.
    """
    parsed = urllib.parse.urlsplit(base_url)
    if local_write_checks and (base_url.rstrip('/') != 'http://127.0.0.1:56321'):
        raise ValueError('Writes require isolated local fixture')
    if parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('', '/'):
        raise ValueError('Invalid server origin')
    if parsed.scheme != 'https' and base_url.rstrip('/') != 'http://127.0.0.1:56321':
        raise ValueError('HTTPS required')
    if api_base_url:
        app = urllib.parse.urlsplit(api_base_url)
        if app.username or app.password or app.query or app.fragment or app.path not in ('', '/'):
            raise ValueError('Invalid API origin')
        if app.scheme != 'https' and not (app.scheme == 'http' and app.hostname in ('localhost','127.0.0.1')):
            raise ValueError('HTTPS required')
    checks = []

    def record(name, status):
        checks.append({'name': name, 'status': status})

    def probe(name, role, path, predicate, *, body=None, api=False, storage=False):
        session = sessions.get(role)
        if not session or not session.api_key or (role != 'anonymous' and not session.access_token) or (api and not api_base_url):
            record(name, 'not_run')
            return
        headers = {'Content-Type': 'application/json', 'Cache-Control':'no-store'}
        if not api:
            headers.update({'apikey':session.api_key, 'Accept-Profile':'bf', 'Content-Profile':'bf'})
        if session.access_token:
            headers['Authorization'] = 'Bearer ' + session.access_token
        origin = api_base_url if api else base_url
        try:
            status, value = transport('GET' if body is None else 'POST', origin.rstrip('/') + path, headers, body)
            record(name, 'pass' if predicate(status, value) else 'fail')
        except Exception:
            record(name, 'fail')

    def empty(status, value):
        return status in (401,403) or (status == 200 and value in ([],None))

    def rows_owned(pid):
        return lambda s,v: s==200 and isinstance(v,list) and bool(v) and all(isinstance(r,dict) and r.get('project_id')==pid for r in v)

    summary_fields={'id','project_id','execution_date','category_name','subcategory_id','subcategory_name','budget_item_id','budget_item_name','type','amount','status'}
    for table in ('users','budget_executions','recipients','documents','system_settings','public_assets','project_members'):
        probe('anonymous.db.'+table, 'anonymous', '/rest/v1/'+table+'?select=*', empty)
    for role in ('admin','staff','viewer','participant','inactive'):
        def profile(status,value,role=role):
            if role=='inactive':return empty(status,value)
            if isinstance(value,list):value=value[0] if len(value)==1 else None
            return status==200 and isinstance(value,dict) and value.get('role')==role and bool(value.get('id'))
        probe(role+'.profile',role,'/rest/v1/rpc/current_profile',profile,body={})
        for which in ('own','foreign'):
            pid=project_ids.get(which)
            name=role+'.executions.'+which
            if not pid:
                record(name,'not_run');continue
            path='/rest/v1/budget_executions?select=*&project_id=eq.'+urllib.parse.quote(pid,safe='')
            allowed=role=='admin' or (role=='staff' and which=='own')
            probe(name,role,path,rows_owned(pid) if allowed else empty)
            if role=='viewer':
                def summary(status,value,which=which,pid=pid):
                    if which=='foreign':return empty(status,value)
                    return status==200 and isinstance(value,list) and bool(value) and all(isinstance(r,dict) and set(r)<=summary_fields and r.get('project_id')==pid for r in value)
                probe(role+'.summary.'+which,role,'/rest/v1/rpc/execution_summaries',summary,body={'project_uuid':pid})
        if role in ('viewer','participant','inactive'):
            for table in ('recipients','documents','system_settings'):
                probe(role+'.private.'+table,role,'/rest/v1/'+table+'?select=*',empty)
        probe(role+'.api.metadata',role,'/api/supabase-admin',
              (lambda s,v:s==200 and isinstance(v,dict)) if role=='admin' else (lambda s,v:s== (401 if role=='inactive' else 403)),
              body={'operation':'list_tables','params':{'schema':'bf'}},api=True)
    probe('anonymous.api.metadata','anonymous','/api/supabase-admin',lambda s,v:s==401,
          body={'operation':'list_tables','params':{'schema':'bf'}},api=True)
    bucket=project_ids.get('evidence_bucket');path=project_ids.get('evidence_path')
    if bucket and path:
        encoded=urllib.parse.quote(bucket+'/'+path,safe='/')
        probe('anonymous.storage.public','anonymous','/storage/v1/object/public/'+encoded,lambda s,v:s in (400,401,403,404),storage=True)
        for role in ('staff','viewer','participant','inactive'):
            predicate=(lambda s,v:s==200 and isinstance(v,bytes) and bool(v)) if role=='staff' else (lambda s,v:s in (400,401,403,404))
            probe(role+'.storage.private',role,'/storage/v1/object/authenticated/'+encoded,predicate,storage=True)
    else:
        record('storage','not_run')
    # 직원이 배정되지 않은 사업의 증빙은 받을 수 없어야 한다
    foreign_bucket=project_ids.get('foreign_evidence_bucket');foreign_path=project_ids.get('foreign_evidence_path')
    if foreign_bucket and foreign_path:
        encoded=urllib.parse.quote(foreign_bucket+'/'+foreign_path,safe='/')
        probe('staff.storage.foreign','staff','/storage/v1/object/authenticated/'+encoded,lambda s,v:s in (400,401,403,404),storage=True)
    else:
        record('staff.storage.foreign','not_run')
    record('browser',browser_status if browser_status in ('pass','fail') else 'not_run')
    record('legacy_inventory',inventory_status if inventory_status in ('pass','fail') else 'not_run')
    if local_write_checks:
        result=subprocess.run(['python3',str(Path(__file__).with_name('security_db.py')),'test'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        record('local.fixture.writes','pass' if result.returncode==0 else 'fail')
    statuses={c['status'] for c in checks}
    return {'status':'fail' if 'fail' in statuses else 'not_run' if 'not_run' in statuses else 'pass','checks':checks}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url',required=True)
    parser.add_argument('--api-url')
    parser.add_argument('--own',required=True);parser.add_argument('--foreign',required=True)
    parser.add_argument('--evidence-bucket');parser.add_argument('--evidence-path')
    parser.add_argument('--foreign-evidence-bucket');parser.add_argument('--foreign-evidence-path',help='Evidence path in the --foreign project (staff download must be denied)')
    parser.add_argument('--session-file',type=Path,help='0600 JSON role → {access_token, api_key}; never printed')
    parser.add_argument('--local-write-checks',action='store_true')
    args=parser.parse_args()
    if args.local_write_checks and args.url.rstrip('/')!='http://127.0.0.1:56321':
        parser.error('Writes require isolated local fixture')
    try:
        if args.session_file:
            if args.session_file.stat().st_mode & 0o077:raise ValueError('Session file must have mode 0600')
            sessions={k:Session(**v) for k,v in json.loads(args.session_file.read_text()).items()}
        else:
            key=getpass.getpass('Publishable key (hidden): ')
            sessions={'anonymous':Session('',key)}
            for role in ('admin','staff','viewer','participant','inactive'):
                token=getpass.getpass(role+' access token (blank = not_run): ')
                if token:sessions[role]=Session(token,key)
        project_ids={'own':args.own,'foreign':args.foreign,'evidence_bucket':args.evidence_bucket,'evidence_path':args.evidence_path,
                     'foreign_evidence_bucket':args.foreign_evidence_bucket,'foreign_evidence_path':args.foreign_evidence_path}
        report=verify_access(args.url,sessions,project_ids,api_base_url=args.api_url,local_write_checks=args.local_write_checks)
    except Exception:
        parser.exit(2,'Verification setup failed; check protected inputs.\n')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report['status']=='pass' else 1


if __name__=='__main__':
    raise SystemExit(main())
