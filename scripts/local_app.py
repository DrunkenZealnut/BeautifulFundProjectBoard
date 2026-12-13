"""Single-user loopback app server; Supabase credentials stay in this process.

Run: python3 scripts/local_app.py --env-file /private/path/local.env
Only bf data and the application's storage buckets are proxied. No remote
Auth account is created or modified to open the local application.
"""
import argparse
import ast
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import mimetypes
import os
from pathlib import Path
import secrets
import sys
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit
from urllib.request import Request
import uuid
import webbrowser

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from api._account import PROFILE_FIELDS, profile
from api._auth import Principal, AuthError, read_json, send_json, update_self
from api._supabase import SupabaseServer, ServiceError

TABLES=frozenset(('users','projects','budget_executions','documents','attachments','schedules','participants','galleries','boards','comments','newsletters','schools','school_textbooks','recipients','system_settings','activity_logs','payee_budget_rules','project_members'))
BUCKETS=frozenset(('attachments','execution-evidence','project-files','organization-private','newsletter-assets'))
ROUTES=frozenset(('hwpx','hwpx-fill','rewrite','neis','admin-users','supabase-admin'))
FORWARD=('Accept','Content-Type','Prefer','Range','Range-Unit','x-upsert')

class Upstream(SupabaseServer):
    def ensure_private_bucket(self,bucket):
        if bucket not in ('execution-evidence','project-files','organization-private'):raise AuthError(403,'FORBIDDEN')
        # 버킷 목록에서 찾는다 — Storage는 없는 버킷 조회에 404가 아니라 400을 돌려주기도 한다
        existing=next((row for row in self.request('GET','/storage/v1/bucket') or [] if isinstance(row,dict) and row.get('id')==bucket),None)
        if existing is None:
            self.request('POST','/storage/v1/bucket',body={'id':bucket,'name':bucket,'public':False})
        elif existing.get('public') is not False:raise AuthError(403,'FORBIDDEN')

    def relay(self,method,path,data,headers,schema=None):
        outgoing={name:headers[name] for name in FORWARD if headers.get(name)}
        outgoing.update(apikey=self.key,Authorization='Bearer '+self.key)
        if schema:outgoing.update({'Accept-Profile':schema,'Content-Profile':schema})
        try:
            with self.opener.open(Request(self.url+path,data=data,headers=outgoing,method=method),timeout=30) as response:
                return response.status,dict(response.headers),response.read()
        except HTTPError as error:
            with error:
                try:return error.code,dict(error.headers),error.read(1024*1024)
                except (OSError,HTTPException):raise ServiceError() from None
        except (URLError,OSError,TimeoutError,HTTPException):raise ServiceError() from None


def create_server(root,remote,user_id,port=8765):
    root=Path(root).resolve();user_id=str(uuid.UUID(user_id))
    # 실행할 때마다 새로 만드는 실행 키. 쿠키가 아니라 요청 헤더로만 받는다 — 쿠키는 포트를 구분하지 않아
    # 같은 컴퓨터의 다른 포트로 새어 나갈 수 있다. 페이지는 키를 탭 저장소(sessionStorage)에만 둔다.
    launch_key=secrets.token_urlsafe(32)
    def principal_profile():
        rows=remote.request('GET','/rest/v1/users?id=eq.'+user_id+'&select='+PROFILE_FIELDS+',is_active',schema='bf')
        if len(rows)!=1 or rows[0].get('is_active') is not True or rows[0].get('role')!='admin':raise AuthError(403,'FORBIDDEN')
        return profile(rows[0])
    # Dedicated module instances belong only to this loopback process. Production
    # API files and their authenticate() functions retain their normal behavior.
    handlers={}
    def load_handler(name):
        if name not in handlers:
            path=root/'api'/f'{name}.py'
            spec=importlib.util.spec_from_file_location('api._local_'+name.replace('-','_'),path)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            def local_principal(headers,server):
                row=principal_profile();return Principal(row['id'],row['id'],'admin')
            module.authenticate=local_principal
            handlers[name]=module.handler
        return handlers[name]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def reply(self,status,data=b'',content_type='application/json',extra=None):
            if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
            try:
                self.send_response(status);self.send_header('Content-Type',content_type)
                self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer')
                for key,value in (extra or {}).items():self.send_header(key,value)
                self.end_headers()
                if self.command!='HEAD':self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):
                return  # Page reload/navigation intentionally closes pending responses.
        def guard(self,session=True):
            expected={f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
            host=self.headers.get('Host','')
            if host not in expected or self.client_address[0]!='127.0.0.1':raise AuthError(403,'FORBIDDEN')
            origin=self.headers.get('Origin')
            if origin and origin!='http://'+host:raise AuthError(403,'FORBIDDEN')
            if self.headers.get('Sec-Fetch-Site') in ('cross-site','same-site'):raise AuthError(403,'FORBIDDEN')
            if session and not self.has_session():raise AuthError(403,'FORBIDDEN')
        def has_session(self):
            return hmac.compare_digest(self.headers.get('X-BF-Local-Key',''),launch_key)
        def body(self,max_size=32*1024*1024):
            if self.headers.get('Transfer-Encoding'):raise AuthError(400,'INVALID_INPUT')
            try:length=int(self.headers.get('Content-Length','0'))
            except ValueError:raise AuthError(400,'INVALID_INPUT') from None
            if not 0<=length<=max_size:raise AuthError(413,'INVALID_INPUT')
            return self.rfile.read(length)
        def relay(self,path,schema=None):
            payload=self.body() if self.command in ('POST','PATCH','PUT','DELETE') else None
            if hasattr(remote,'relay'):
                status,headers,data=remote.relay(self.command,path,payload,self.headers,schema)
                extra={k:v for k,v in headers.items() if k.lower() in ('content-range','content-disposition','range-unit')}
                self.reply(status,data,{k.lower():v for k,v in headers.items()}.get('content-type','application/json'),extra)
            else:
                result=remote.request(self.command,path,body=json.loads(payload) if payload else None,schema=schema)
                self.reply(200,result)
        def rest(self,path,query):
            if path.startswith('/rest/v1/rpc/'):
                name=path.rsplit('/',1)[-1]
                if name=='current_profile':self.reply(200,principal_profile())
                elif name=='app_capabilities':
                    definitions=remote.request('GET','/rest/v1/',schema='bf').get('definitions',{})
                    shape=definitions.get('comments',{}).get('properties',{})
                    executions=definitions.get('budget_executions',{}).get('properties',{})
                    self.reply(200,{'comment_shape':'typed_parent' if 'parent_type' in shape else 'foreign_keys','comment_author_name':'author_name' in shape,
                                    'execution_tax':'income_type' in executions})
                elif name=='user_directory':
                    if self.command!='POST':raise AuthError(400,'INVALID_INPUT')
                    body=read_json(self);uuid.UUID(body.get('project_uuid',''))
                    rows=remote.request('GET','/rest/v1/users?select=id,name',schema='bf')
                    self.reply(200,[{'id':r['id'],'name':r['name']} for r in rows])
                else:raise AuthError(403,'FORBIDDEN')
                return
            table=path.removeprefix('/rest/v1/')
            if table=='public_assets' and self.command=='GET':
                # No public image approvals exist until the separate rollout.
                self.reply(200,[]);return
            if table not in TABLES or '/' in table:raise AuthError(403,'FORBIDDEN')
            if table=='users' and self.command!='GET':raise AuthError(403,'FORBIDDEN')
            pairs=parse_qsl(query,keep_blank_values=True)
            if any(key=='select' and ('(' in value or ')' in value or ':' in value) for key,value in pairs):raise AuthError(403,'FORBIDDEN')
            if table=='users':pairs=[(k,v) for k,v in pairs if k!='select']+[('select',PROFILE_FIELDS+',is_active')]
            self.relay(path+('?' +urlencode(pairs,safe='(),.*') if pairs else ''),schema='bf')
        def storage(self,path,query):
            parts=path.split('/')[3:]
            # Support the SDK's object/download/upload/list/remove routes only.
            if not parts or parts[0]!='object':raise AuthError(403,'FORBIDDEN')
            tail=parts[1:]
            if tail and tail[0] in ('authenticated','public','list'):tail=tail[1:]
            if not tail or tail[0] not in BUCKETS:raise AuthError(403,'FORBIDDEN')
            if self.command in ('POST','PUT') and parts[1] not in ('list',):
                if tail[0] not in ('execution-evidence','project-files','organization-private'):raise AuthError(403,'FORBIDDEN')
                if hasattr(remote,'ensure_private_bucket'):remote.ensure_private_bucket(tail[0])
            self.relay(quote(path,safe='/')+('?' +query if query else ''))
        def dispatch(self):
            try:
                parsed=urlsplit(self.path);path=unquote(parsed.path)
                if '\\' in path or any(p in ('.','..') for p in path.split('/')):raise AuthError(403,'FORBIDDEN')
                if path in ('/','/index.html') and self.command in ('GET','HEAD'):
                    self.guard(False)
                    key=dict(parse_qsl(parsed.query)).get('launch')
                    if key is not None and not hmac.compare_digest(key,launch_key):
                        self.reply(403,NOT_LAUNCHED.encode(),'text/html; charset=utf-8');return
                    origin='http://'+self.headers['Host']
                    config={'supabaseUrl':origin,'supabaseKey':'local-only-placeholder','sourceSupabaseUrl':remote.url,'autoLogin':True}
                    # 키는 실행 주소로 연 페이지에만 넣는다. 새로고침한 같은 탭은 탭 저장소의 키를 쓴다.
                    if key is not None:config['localKey']=launch_key
                    injection='<script>window.BF_LOCAL_CONFIG='+json.dumps(config).replace('<','\\u003c')+';</script>'
                    html=(root/'index.html').read_text().replace('<head>','<head>'+injection,1)
                    self.reply(200,html.encode(),'text/html; charset=utf-8');return
                # 앱 모듈·매뉴얼은 저장소에 공개된 파일이라 키 없이 준다(<script src>는 헤더를 보낼 수 없다)
                if self.command in ('GET','HEAD') and ((path.startswith('/assets/') and Path(path).suffix.lower() in STATIC_SUFFIXES) or path in STATIC_FILES):
                    self.guard(False)
                    target=(root/path.lstrip('/')).resolve()
                    if path.startswith('/assets/') and not target.is_relative_to(root/'assets'):raise AuthError(404,'INVALID_INPUT')
                    if not target.is_relative_to(root) or not target.is_file():raise AuthError(404,'INVALID_INPUT')
                    self.reply(200,target.read_bytes(),mimetypes.guess_type(str(target))[0] or 'application/octet-stream');return
                self.guard();row=principal_profile()
                if path=='/api/local-session' and self.command=='GET':self.reply(200,{'profile':row});return
                if path.startswith('/rest/v1/'):self.rest(path,parsed.query);return
                if path.startswith('/storage/v1/'):self.storage(path,parsed.query);return
                if path=='/api/auth' and self.command=='POST':
                    body=read_json(self)
                    if set(body)!={'action','fields'} or body['action']!='profile':raise AuthError(400,'INVALID_INPUT')
                    self.reply(200,{'profile':update_self(Principal(row['id'],row['id'],'admin'),body['fields'],remote)});return
                if path.startswith('/api/'):
                    name=path.removeprefix('/api/')
                    if name not in ROUTES:raise AuthError(404,'INVALID_INPUT')
                    cls=load_handler(name);method=getattr(cls,'do_'+self.command,None)
                    if not method:raise AuthError(405,'INVALID_INPUT')
                    # Existing handlers use helper methods on their handler class.
                    for attr in dir(cls):
                        if attr.startswith('_') and not attr.startswith('__') and callable(getattr(cls,attr)):
                            setattr(self,attr,getattr(cls,attr).__get__(self,type(self)))
                    method(self);return
                raise AuthError(404,'INVALID_INPUT')
            except (BrokenPipeError,ConnectionResetError):pass
            except AuthError as error:self.reply(error.status,error.payload())
            except (ValueError,TypeError,KeyError):self.reply(400,AuthError(400,'INVALID_INPUT').payload())
            except (ServiceError,OSError):self.reply(503,AuthError(503,'SERVICE_UNAVAILABLE').payload())
        do_GET=dispatch;do_HEAD=dispatch;do_POST=dispatch;do_PATCH=dispatch;do_PUT=dispatch;do_DELETE=dispatch;do_OPTIONS=dispatch
    server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    server.launch_url=f'http://127.0.0.1:{server.server_port}/?launch={launch_key}'
    return server


STATIC_SUFFIXES=('.js','.css','.svg','.png','.jpg','.jpeg','.webp','.woff','.woff2','.ico')
STATIC_FILES=('/manifest.json','/docs/manual/관리시스템.md')
NOT_LAUNCHED='''<!doctype html><html lang="ko"><meta charset="utf-8"><title>로컬 관리 화면</title>
<body style="font-family:sans-serif;max-width:560px;margin:60px auto;line-height:1.6">
<h1>실행 키가 필요합니다</h1>
<p>보안을 위해 로컬 관리 화면은 실행할 때 만든 주소로만 열립니다.
<b>start-local.command</b>를 다시 실행하면 브라우저가 알맞은 주소로 열립니다.
터미널에서 실행했다면 터미널에 표시된 주소를 여세요.</p></body></html>'''


def load_environment(path):
    if not path.is_file():raise RuntimeError('로컬 서버 환경 파일이 없습니다. --env-file 경로를 확인해주세요.')
    for line in path.read_text().splitlines():
        line=line.strip()
        if not line or line.startswith('#') or '=' not in line:continue
        key,value=line.split('=',1);value=value.strip()
        if value[:1] in ('"',"'"):
            try:value=ast.literal_eval(value)
            except (SyntaxError,ValueError):raise RuntimeError('환경 파일의 따옴표를 확인해주세요.') from None
        if key.strip() in ('VITE_SUPABASE_URL','SUPABASE_SERVICE_ROLE_KEY','ADMIN_USERNAME','BF_LOCAL_ADMIN_ID','NEIS_API_KEY','ANTHROPIC_API_KEY'):
            os.environ[key.strip()]=str(value)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file',type=Path,default=ROOT/'.env.local')
    parser.add_argument('--port',type=int,default=8765)
    parser.add_argument('--open',action='store_true',help='브라우저에서 로컬 화면 열기')
    args=parser.parse_args()
    try:
        if os.environ.get('VERCEL'):raise RuntimeError('이 서버는 로컬에서만 실행할 수 있습니다.')
        load_environment(args.env_file)
        remote=Upstream.from_environment()
        admin_id=os.environ.get('BF_LOCAL_ADMIN_ID','')
        if not admin_id:
            username=os.environ.get('ADMIN_USERNAME','')
            if not username:raise RuntimeError('BF_LOCAL_ADMIN_ID 또는 ADMIN_USERNAME 설정이 필요합니다.')
            rows=remote.request('GET','/rest/v1/users?username=eq.'+quote(username,safe='')+'&select=id,role,is_active',schema='bf')
            if len(rows)!=1 or rows[0]['role']!='admin' or rows[0]['is_active'] is not True:raise RuntimeError('활성 관리자 연결을 확인해주세요.')
            admin_id=rows[0]['id']
        server=create_server(ROOT,remote,admin_id,args.port)
        print(f'로컬 화면: {server.launch_url}',flush=True)
        print('이 주소(실행 키 포함)로 열면 로그인 없이 관리자 화면이 열립니다. 저장·수정은 기존 Supabase에 반영됩니다.',flush=True)
        if args.open:webbrowser.open(server.launch_url)
        try:server.serve_forever()
        except KeyboardInterrupt:pass
        finally:server.server_close()
        return 0
    except (ServiceError,RuntimeError,OSError,ValueError) as error:
        print(str(error) if isinstance(error,RuntimeError) else '로컬 서버를 시작하지 못했습니다. 환경 설정·연결·포트를 확인해주세요.')
        return 1
if __name__=='__main__':raise SystemExit(main())
