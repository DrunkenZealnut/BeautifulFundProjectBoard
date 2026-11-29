"""Small server-only Supabase REST client; credentials never enter exception messages."""
from http.client import HTTPException
import json
import os
import mimetypes
from urllib.parse import urlsplit, quote
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError


class ServiceError(Exception):
    def __init__(self, status=503):
        self.status = status
        super().__init__('Supabase service request failed.')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class SupabaseServer:
    def __init__(self, url, service_key):
        parsed = urlsplit(url)
        if not service_key or not parsed.hostname or parsed.username or parsed.query or parsed.fragment:
            raise ServiceError()
        if parsed.scheme != 'https' and not (parsed.scheme == 'http' and parsed.hostname in ('localhost','127.0.0.1','::1')):
            raise ServiceError()
        self.url = url.rstrip('/')
        self.key = service_key
        self.opener = build_opener(NoRedirect())

    @classmethod
    def from_environment(cls):
        return cls(os.environ.get('VITE_SUPABASE_URL',''), os.environ.get('SUPABASE_SERVICE_ROLE_KEY',''))

    def request(self, method, path, *, body=None, schema=None, bearer=None):
        if not path.startswith('/') or path.startswith('//') or '\\' in path:
            raise ServiceError(400)
        headers = {'apikey': self.key, 'Authorization': 'Bearer ' + (bearer or self.key),
                   'Content-Type': 'application/json', 'Prefer': 'return=representation'}
        if schema:
            headers['Accept-Profile'] = schema
            headers['Content-Profile'] = schema
        data = json.dumps(body).encode() if body is not None else None
        try:
            with self.opener.open(Request(self.url + path, data=data, headers=headers, method=method), timeout=15) as response:
                payload = response.read()
                return json.loads(payload) if payload else {}
        except HTTPError as exc:
            raise ServiceError(exc.code) from None
        except (URLError, TimeoutError, OSError, ValueError, HTTPException):
            # HTTPException covers a body cut off mid-read (IncompleteRead); callers compensate on ServiceError.
            raise ServiceError() from None

    def _storage_bytes(self,method,bucket,path,data=None):
        uri='/storage/v1/object/'+('authenticated/' if method=='GET' else '')+quote(bucket,safe='')+'/'+quote(path,safe='/')
        headers={'apikey':self.key,'Authorization':'Bearer '+self.key,'Content-Type':mimetypes.guess_type(path)[0] or 'application/octet-stream',
                 'x-upsert':'false'}
        try:
            with self.opener.open(Request(self.url+uri,headers=headers,data=data,method=method),timeout=30) as response:
                return response.read()
        except HTTPError as exc:
            status=exc.code
            try:
                error=json.loads(exc.read(4096))
                if method=='GET' and error.get('error') in ('not_found','NoSuchKey') and str(error.get('statusCode'))=='404':status=404
            except (ValueError,OSError,HTTPException):pass  # an unreadable error body keeps the HTTP status
            exc.close()
            raise ServiceError(status) from None
        except (URLError,TimeoutError,OSError,HTTPException):raise ServiceError() from None

    def download(self,bucket,path):
        return self._storage_bytes('GET',bucket,path)

    def upload(self,bucket,path,data):
        self._storage_bytes('POST',bucket,path,data)

    def remove(self,bucket,path):
        self.request('DELETE','/storage/v1/object/'+quote(bucket,safe=''),body={'prefixes':[path]})
