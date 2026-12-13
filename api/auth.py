"""Username login and verified self-service account operations."""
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
            body=read_json(self)
            server=SupabaseServer.from_environment()
            action=body.get('action')
            if action=='login':
                if set(body)-{'action','username','password'}: raise AuthError(400,'INVALID_INPUT')
                result=login(body.get('username'),body.get('password'),request_source(self),server)
            else:
                principal=authenticate(self.headers,server)
                if action=='profile' and set(body)=={'action','fields'}:
                    result={'profile':update_self(principal,body['fields'],server)}
                elif action=='password' and set(body)=={'action','currentPassword','newPassword'}:
                    try: validate_password(body['newPassword'])
                    except AccountError: raise AuthError(400,'INVALID_INPUT') from None
                    row=AccountService(server)._user(principal.user_id)
                    # Use the same limited password login for current-password reauthentication.
                    verified=login(row['username'],body['currentPassword'],request_source(self),server)
                    if verified['session']['user']['id']!=principal.auth_user_id: raise AuthError()
                    server.request('PUT','/auth/v1/user',bearer=verified['session']['access_token'],
                                   body={'password':body['newPassword']})
                    result={'profile':profile(row),'session':verified['session']}
                else: raise AuthError(400,'INVALID_INPUT')
            send_json(self,200,result)
        except AuthError as exc:
            send_json(self,exc.status,exc.payload())
        except (ServiceError,AccountError):
            error=AuthError(503,'SERVICE_UNAVAILABLE')
            send_json(self,error.status,error.payload())

    def log_message(self,format,*args):
        pass  # Avoid URL/body/credential logging; platform keeps status telemetry.
