"""Authenticated, read-only bf metadata inspection. DDL belongs in migrations."""
import re
from http.server import BaseHTTPRequestHandler
try:
    from ._auth import authenticate,require_role,AuthError,SupabaseServer,ServiceError,read_json,send_json,cors_headers
except ImportError:
    from _auth import authenticate,require_role,AuthError,SupabaseServer,ServiceError,read_json,send_json,cors_headers

ALLOWED_OPERATIONS=frozenset(('list_tables','table_structure','list_rls_policies','table_row_counts','list_indexes','storage_buckets'))


def inspect_bf(principal,operation,table,server):
    require_role(principal,{'admin'})
    if operation not in ALLOWED_OPERATIONS or (table is not None and not re.fullmatch('[a-z_][a-z0-9_]{0,62}',table)):
        raise AuthError(400,'INVALID_INPUT')
    return server.request('POST','/rest/v1/rpc/admin_inspect',schema='bf',body={'operation':operation,'table_name':table})


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            server=SupabaseServer.from_environment()
            principal=authenticate(self.headers,server)
            require_role(principal,{'admin'})
            body=read_json(self)
            if set(body)-{'operation','params'}:raise AuthError(400,'INVALID_INPUT')
            params=body.get('params',{})
            if not isinstance(params,dict) or set(params)-{'schema','table'} or params.get('schema','bf')!='bf':
                raise AuthError(400,'INVALID_INPUT')
            result=inspect_bf(principal,body.get('operation'),params.get('table'),server)
            send_json(self,200,{'success':True,'data':result})
        except AuthError as exc:
            send_json(self,exc.status,exc.payload())
        except ServiceError:
            send_json(self,503,AuthError(503,'SERVICE_UNAVAILABLE').payload())

    def do_OPTIONS(self):
        self.send_response(204)
        cors_headers(self)
        self.end_headers()

    def log_message(self,format,*args):
        pass
