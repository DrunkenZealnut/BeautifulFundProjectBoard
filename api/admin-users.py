"""Administrative Auth/app user management through fixed, authenticated actions."""
from http.server import BaseHTTPRequestHandler
try:
    from ._auth import *
except ImportError:
    from _auth import *


class handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(204)
        cors_headers(self)
        self.end_headers()

    def do_POST(self):
        try:
            server=SupabaseServer.from_environment()
            principal=authenticate(self.headers,server)
            require_role(principal,{'admin'})
            body=read_json(self)
            if set(body)!={'action','fields'}: raise AuthError(400,'INVALID_INPUT')
            result=manage_user(principal,body['action'],body['fields'],AccountService(server))
            send_json(self,200,{'profile':result})
        except AuthError as exc:
            send_json(self,exc.status,exc.payload())
        except ServiceError:
            error=AuthError(503,'SERVICE_UNAVAILABLE')
            send_json(self,error.status,error.payload())

    def log_message(self,format,*args):
        pass
