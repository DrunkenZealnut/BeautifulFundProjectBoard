"""Verify Auth tokens with Supabase and re-read active business permissions per request."""
from dataclasses import dataclass
import hashlib
import hmac
import ipaddress
import json
import os
from urllib.parse import quote
try:
    from ._supabase import SupabaseServer, ServiceError
    from ._account import AccountService, AccountError, PROFILE_FIELDS, ROLES, profile, uuid_string, validate_password
except ImportError:
    from _supabase import SupabaseServer, ServiceError
    from _account import AccountService, AccountError, PROFILE_FIELDS, ROLES, profile, uuid_string, validate_password


@dataclass(frozen=True)
class Principal:
    user_id: str
    auth_user_id: str
    role: str


class AuthError(Exception):
    def __init__(self,status=401,code='AUTH_REQUIRED'):
        self.status=status
        self.code=code
        super().__init__(code)

    def payload(self):
        messages={'AUTH_REQUIRED':'로그인이 필요합니다.','FORBIDDEN':'접근 권한이 없습니다.',
                  'LOGIN_FAILED':'아이디 또는 비밀번호를 확인해 주세요.',
                  'LOGIN_RATE_LIMITED':'로그인 시도가 많습니다. 잠시 후 다시 시도해 주세요.',
                  'SERVICE_UNAVAILABLE':'서비스 연결에 실패했습니다. 다시 시도해 주세요.',
                  'INVALID_INPUT':'입력 내용을 확인해 주세요.',
                  'ACCOUNT_OPERATION_FAILED':'계정 변경에 실패했습니다. 관리자에게 확인해 주세요.'}
        return {'error':{'code':self.code,'message':messages.get(self.code,messages['INVALID_INPUT'])}}


def authenticate(headers,server):
    value=headers.get('Authorization') or headers.get('authorization') or ''
    parts=value.split()
    if len(parts)!=2 or parts[0].lower()!='bearer' or len(value)>8192:
        raise AuthError()
    try:
        auth=server.request('GET','/auth/v1/user',bearer=parts[1])
        auth_id=uuid_string(auth['id'])
        rows=server.request('GET','/rest/v1/users?auth_user_id=eq.'+auth_id+
                            '&select=id,auth_user_id,role,is_active',schema='bf')
        if (len(rows)!=1 or rows[0].get('is_active') is not True
                or rows[0].get('auth_user_id')!=auth_id or rows[0].get('role') not in ROLES):
            raise AuthError()
        return Principal(uuid_string(rows[0]['id']),auth_id,rows[0]['role'])
    except ServiceError as exc:
        if exc.status in (400,401,403,404):
            raise AuthError() from None
        raise AuthError(503,'SERVICE_UNAVAILABLE') from None
    except (AccountError,KeyError,TypeError,ValueError):
        raise AuthError() from None


def require_role(principal,roles):
    if principal.role not in roles:
        raise AuthError(403,'FORBIDDEN')


def login(username,password,source,server):
    if (not isinstance(username,str) or not 1<=len(username.strip())<=50
            or not isinstance(password,str) or not password or len(password.encode())>1024):
        raise AuthError(400,'INVALID_INPUT')
    secret=os.environ.get('AUTH_RATE_LIMIT_SECRET','')
    if len(secret)<32:
        raise AuthError(503,'SERVICE_UNAVAILABLE')
    def digest(kind,value):
        return hmac.new(secret.encode(),(kind+':'+value).encode(),hashlib.sha256).hexdigest()
    username=username.strip()
    try:
        allowed=server.request('POST','/rest/v1/rpc/consume_login_attempt',schema='bf',body={
            'identifier_hash':digest('identifier',username.casefold()),'source_hash':digest('source',source)})
        if allowed is not True:
            raise AuthError(429,'LOGIN_RATE_LIMITED')
        rows=server.request('GET','/rest/v1/users?username=eq.'+quote(username,safe='')+
                            '&select='+PROFILE_FIELDS+',auth_user_id,is_active',schema='bf')
        if len(rows)!=1 or rows[0].get('is_active') is not True or not rows[0].get('auth_user_id'):
            raise AuthError(401,'LOGIN_FAILED')
        session=server.request('POST','/auth/v1/token?grant_type=password',
                               body={'email':rows[0]['email'],'password':password})
        if session.get('user',{}).get('id')!=rows[0]['auth_user_id']:
            raise AuthError(401,'LOGIN_FAILED')
        # Return no provider identities, internal metadata or server-side user columns.
        session={k:session[k] for k in ('access_token','refresh_token','expires_in','token_type','user')}
        session['user']={'id':session['user']['id']}
        return {'session':session,'profile':profile(rows[0])}
    except ServiceError as exc:
        if exc.status in (400,401,403): raise AuthError(401,'LOGIN_FAILED') from None
        if exc.status==429: raise AuthError(429,'LOGIN_RATE_LIMITED') from None
        raise AuthError(503,'SERVICE_UNAVAILABLE') from None
    except (KeyError,TypeError):
        raise AuthError(503,'SERVICE_UNAVAILABLE') from None


def update_self(principal,fields,server):
    limits={'name':100,'phone':20,'organization':100,'position':50}
    if not isinstance(fields,dict) or not fields or set(fields)-set(limits):
        raise AuthError(400,'INVALID_INPUT')
    for key,value in fields.items():
        if not isinstance(value,str) or len(value)>limits[key] or (key=='name' and not value.strip()):
            raise AuthError(400,'INVALID_INPUT')
    try:
        rows=server.request('PATCH','/rest/v1/users?id=eq.'+principal.user_id,
                            schema='bf',body=fields)
        if len(rows)!=1: raise AuthError(503,'SERVICE_UNAVAILABLE')
        return profile(rows[0])
    except ServiceError:
        raise AuthError(503,'SERVICE_UNAVAILABLE') from None


def manage_user(principal,action,fields,accounts):
    require_role(principal,{'admin'})
    if not isinstance(fields,dict): raise AuthError(400,'INVALID_INPUT')
    try:
        if action=='create':
            if 'password' not in fields: raise AccountError('INVALID_INPUT')
            return accounts.create({k:v for k,v in fields.items() if k!='password'},fields['password'])
        user_id=uuid_string(fields.get('id'))
        if action=='projects':
            if set(fields)!={'id','project_ids'} or not isinstance(fields['project_ids'],list) or len(fields['project_ids'])>1000:
                raise AccountError('INVALID_INPUT')
            project_ids=list(dict.fromkeys(uuid_string(p) for p in fields['project_ids']))
            row=accounts._user(user_id)
            assigned=accounts.server.request('POST','/rest/v1/rpc/set_project_members',schema='bf',
                                             body={'user_uuid':user_id,'project_uuids':project_ids})
            return {**profile(row),'project_ids':assigned}
        if action in ('disable','restore'):
            if set(fields)!={'id'}: raise AccountError('INVALID_INPUT')
            return accounts.update_user(user_id,{'is_active':action=='restore'})
        if action=='password':
            if set(fields)!={'id','password'}: raise AccountError('INVALID_INPUT')
            validate_password(fields['password'])
            row=accounts._user(user_id)
            if not row.get('auth_user_id'): raise AccountError('INVALID_INPUT')
            accounts.server.request('PUT','/auth/v1/admin/users/'+row['auth_user_id'],
                                    body={'password':fields['password']})
            return profile(row)
        if action=='update':
            return accounts.update_user(user_id,{k:v for k,v in fields.items() if k!='id'})
        raise AccountError('INVALID_INPUT')
    except AccountError as exc:
        if exc.code in ('INVALID_INPUT','DUPLICATE_ACCOUNT'): raise AuthError(400,'INVALID_INPUT') from None
        raise AuthError(503,'ACCOUNT_OPERATION_FAILED') from None
    except ServiceError:
        raise AuthError(503,'ACCOUNT_OPERATION_FAILED') from None


def request_source(handler):
    value=handler.client_address[0]
    if os.environ.get('VERCEL')=='1':
        value=(handler.headers.get('x-vercel-forwarded-for') or value).split(',')[0].strip()
    try: return str(ipaddress.ip_address(value))
    except ValueError: raise AuthError(400,'INVALID_INPUT') from None


def read_json(handler,max_bytes=8192):
    try: length=int(handler.headers.get('Content-Length','0'))
    except ValueError: raise AuthError(400,'INVALID_INPUT') from None
    if not 0<length<=max_bytes or handler.headers.get_content_type()!='application/json':
        raise AuthError(400,'INVALID_INPUT')
    try: body=json.loads(handler.rfile.read(length))
    except (ValueError,UnicodeDecodeError): raise AuthError(400,'INVALID_INPUT') from None
    if not isinstance(body,dict): raise AuthError(400,'INVALID_INPUT')
    return body


def cors_headers(handler):
    origin=handler.headers.get('Origin')
    allowed={o.strip() for o in os.environ.get('ALLOWED_ORIGINS','').split(',') if o.strip()}
    if origin and origin in allowed:
        handler.send_header('Access-Control-Allow-Origin',origin)
        handler.send_header('Vary','Origin')
    handler.send_header('Access-Control-Allow-Headers','Content-Type, Authorization')
    handler.send_header('Access-Control-Allow-Methods','POST, GET, OPTIONS')


def send_json(handler,status,body):
    payload=json.dumps(body,ensure_ascii=False).encode()
    handler.send_response(status)
    handler.send_header('Content-Type','application/json; charset=utf-8')
    handler.send_header('Cache-Control','no-store')
    handler.send_header('Content-Length',str(len(payload)))
    cors_headers(handler)
    handler.end_headers()
    handler.wfile.write(payload)
