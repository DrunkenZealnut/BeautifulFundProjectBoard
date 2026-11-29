"""Recoverable orchestration of Auth accounts and existing business user IDs."""
from uuid import UUID, uuid4
from urllib.parse import quote
try:
    from ._supabase import ServiceError
except ImportError:
    from _supabase import ServiceError

PROFILE_FIELDS = 'id,username,name,email,role,phone,organization,position'
ROLES = frozenset(('admin','staff','participant','viewer'))


class AccountError(Exception):
    def __init__(self, code='ACCOUNT_OPERATION_FAILED'):
        self.code = code
        super().__init__('Account operation could not be completed.')


def uuid_string(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise AccountError('INVALID_INPUT') from None


def validate_password(password):
    if (not isinstance(password,str) or len(password) < 8 or len(password.encode()) > 1024
            or password in ('admin1234','password','12345678')):
        raise AccountError('INVALID_INPUT')


def profile(row):
    return {key: row.get(key) for key in PROFILE_FIELDS.split(',')}


class AccountService:
    def __init__(self, server):
        self.server = server

    def _rows(self, path):
        return self.server.request('GET', '/rest/v1/' + path, schema='bf')

    def _user(self, user_id):
        rows = self._rows('users?id=eq.' + uuid_string(user_id) + '&select=' + PROFILE_FIELDS + ',auth_user_id,is_active')
        if len(rows) != 1:
            raise AccountError('INVALID_INPUT')
        return rows[0]

    def _state(self, operation_id, **fields):
        self.server.request('PATCH', '/rest/v1/account_operations?id=eq.' + operation_id,
                            schema='bf', body=fields)

    def _link(self, row, password, created_business=False):
        operation_id = str(uuid4())
        op = dict(id=operation_id,user_id=row['id'],created_business=created_business,
                  auth_user_id=None,state='prepared')
        self.server.request('POST','/rest/v1/account_operations',schema='bf',body=op)
        auth_id = None
        linked = False
        try:
            auth = self.server.request('POST','/auth/v1/admin/users',body={
                'email':row['email'],'password':password,'email_confirm':True,
                'user_metadata':{'bf_operation_id':operation_id}})
            auth_id = uuid_string(auth['id'])
            self._state(operation_id,auth_user_id=auth_id,state='auth_created')
            update = {'auth_user_id':auth_id}
            if created_business:
                update['is_active'] = True
            rows = self.server.request('PATCH','/rest/v1/users?id=eq.'+row['id'],schema='bf',body=update)
            if not rows:
                raise AccountError()
            linked = True
            self._state(operation_id,state='linked')
            return profile(rows[0])
        except (ServiceError, AccountError, KeyError, TypeError):
            state = 'needs_recovery'
            if not linked and auth_id:
                try:
                    if auth_id:
                        self.server.request('DELETE','/auth/v1/admin/users/'+auth_id)
                    if created_business:
                        self.server.request('DELETE','/rest/v1/users?id=eq.'+row['id'],schema='bf')
                    state = 'rolled_back'
                except ServiceError:
                    pass
            try:
                self._state(operation_id,auth_user_id=auth_id,state=state)
            except ServiceError:
                pass  # Auth metadata still identifies this operation after process/network failure.
            raise AccountError() from None

    def link_existing(self, user_id, password):
        uuid_string(user_id)
        validate_password(password)
        row = self._user(user_id)
        if row.get('auth_user_id'):
            return profile(row)
        # A previous interrupted operation must be recovered before creating another account.
        pending = self._rows('account_operations?user_id=eq.'+row['id']+'&state=in.(prepared,auth_created,needs_recovery)&select=id')
        if pending:
            raise AccountError('RECOVERY_REQUIRED')
        return self._link(row,password)

    def create(self, fields, password):
        validate_password(password)
        if not isinstance(fields,dict) or set(fields) - set(PROFILE_FIELDS.split(',')[1:]):
            raise AccountError('INVALID_INPUT')
        for key,limit in {'username':50,'email':100,'name':100,'phone':20,'organization':100,'position':50}.items():
            if key in fields and (not isinstance(fields[key],str) or len(fields[key])>limit):
                raise AccountError('INVALID_INPUT')
        username = fields.get('username','').strip()
        email = fields.get('email','').strip().lower()
        name = fields.get('name','').strip()
        if not 1 <= len(username) <= 50 or '@' not in email or not name or fields.get('role') not in ROLES:
            raise AccountError('INVALID_INPUT')
        for key,value in [('username',username),('email',email)]:
            if self._rows('users?'+key+'=eq.'+quote(value,safe='')+'&select=id'):
                raise AccountError('DUPLICATE_ACCOUNT')
        row = dict(fields,id=str(uuid4()),username=username,email=email,name=name,is_active=False)
        self.server.request('POST','/rest/v1/users',schema='bf',body=row)
        try:
            return self._link(row,password,created_business=True)
        except ServiceError:
            # No Auth request was sent if operation creation failed.
            try:
                self.server.request('DELETE','/rest/v1/users?id=eq.'+row['id'],schema='bf')
            except ServiceError:
                pass  # Retained inactive rows remain visible to the administrator for recovery.
            raise AccountError() from None

    def update_user(self,user_id,fields):
        limits={'username':50,'email':100,'name':100,'phone':20,'organization':100,'position':50}
        if not isinstance(fields,dict) or not fields or set(fields)-set(limits)-{'role','is_active'}:
            raise AccountError('INVALID_INPUT')
        fields=dict(fields)
        for key,value in fields.items():
            if key in limits and (not isinstance(value,str) or len(value)>limits[key]
                                  or (key in ('username','name','email') and not value.strip())):
                raise AccountError('INVALID_INPUT')
        if 'role' in fields and fields['role'] not in ROLES: raise AccountError('INVALID_INPUT')
        if 'is_active' in fields and type(fields['is_active']) is not bool: raise AccountError('INVALID_INPUT')
        if 'email' in fields:
            fields['email']=fields['email'].strip().lower()
            if '@' not in fields['email']: raise AccountError('INVALID_INPUT')
        row=self._user(user_id)
        email_change='email' in fields and fields['email']!=row['email']
        operation_id=None
        auth_changed=False
        committed=False
        try:
            if email_change:
                if not row.get('auth_user_id'): raise AccountError('INVALID_INPUT')
                operation_id=str(uuid4())
                self.server.request('POST','/rest/v1/account_operations',schema='bf',body={
                    'id':operation_id,'user_id':row['id'],'auth_user_id':row['auth_user_id'],
                    'state':'prepared','operation_kind':'email','context':{'old_email':row['email'],'new_email':fields['email']}})
                # Set before sending: Auth may apply the change even if the response is lost or times out.
                auth_changed=True
                self.server.request('PUT','/auth/v1/admin/users/'+row['auth_user_id'],body={'email':fields['email'],'email_confirm':True})
            updated=self.server.request('POST','/rest/v1/rpc/apply_account_change',schema='bf',
                                         body={'user_uuid':row['id'],'fields':fields})
            committed=True
            if operation_id: self._state(operation_id,state='linked')
            return profile(updated)
        except ServiceError:
            if operation_id:
                state='needs_recovery'
                if not committed:
                    try:
                        # Re-read the business record: an HTTP timeout may follow a committed transaction.
                        authoritative=self._user(row['id'])
                        if auth_changed:
                            self.server.request('PUT','/auth/v1/admin/users/'+row['auth_user_id'],
                                                body={'email':authoritative['email'],'email_confirm':True})
                        state='linked' if authoritative['email']==fields['email'] else 'rolled_back'
                    except ServiceError: pass
                try: self._state(operation_id,state=state)
                except ServiceError: pass
            raise AccountError() from None

    def recover(self, operation_id):
        operation_id = uuid_string(operation_id)
        operations = self._rows('account_operations?id=eq.'+operation_id+'&select=*')
        if len(operations) != 1:
            raise AccountError('INVALID_INPUT')
        op = operations[0]
        if op['state'] == 'rolled_back':
            return {'id':operation_id,'state':'rolled_back'}
        user_rows = self._rows('users?id=eq.'+op['user_id']+'&select='+PROFILE_FIELDS+',auth_user_id,is_active')
        if op.get('operation_kind')=='email':
            if len(user_rows)!=1 or user_rows[0].get('auth_user_id')!=op.get('auth_user_id'):
                raise AccountError('RECOVERY_REQUIRED')
            self.server.request('PUT','/auth/v1/admin/users/'+uuid_string(op['auth_user_id']),
                                body={'email':user_rows[0]['email'],'email_confirm':True})
            state='linked' if user_rows[0]['email']==op.get('context',{}).get('new_email') else 'rolled_back'
            self._state(operation_id,state=state)
            return {'id':operation_id,'state':state}
        auth_id = op.get('auth_user_id')
        if not auth_id:
            # A crash can occur between Auth creation and recording its returned ID.
            for page in range(1,101):
                data = self.server.request('GET',f'/auth/v1/admin/users?page={page}&per_page=1000')
                users = data.get('users',[])
                matches = [u for u in users if u.get('user_metadata',{}).get('bf_operation_id') == operation_id]
                if matches:
                    if len(matches) != 1:
                        raise AccountError('RECOVERY_REQUIRED')
                    auth_id = matches[0]['id']
                    break
                if len(users) < 1000:
                    break
            else:
                raise AccountError('RECOVERY_REQUIRED')
        if auth_id:
            if user_rows and user_rows[0].get('auth_user_id') == auth_id:
                self._state(operation_id,state='linked')
                return {'id':operation_id,'state':'linked'}
            try:
                auth = self.server.request('GET','/auth/v1/admin/users/'+uuid_string(auth_id))
            except ServiceError as exc:
                if exc.status != 404:
                    raise
                auth = None
            if auth is not None:
                if auth.get('user_metadata',{}).get('bf_operation_id') != operation_id:
                    raise AccountError('RECOVERY_REQUIRED')
                self.server.request('DELETE','/auth/v1/admin/users/'+auth_id)
        if op.get('created_business') and user_rows:
            self.server.request('DELETE','/rest/v1/users?id=eq.'+op['user_id'],schema='bf')
        self._state(operation_id,state='rolled_back')
        return {'id':operation_id,'state':'rolled_back'}
