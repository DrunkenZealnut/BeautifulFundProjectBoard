"""Catch forged/inactive sessions, role escalation and account enumeration."""
import os
import unittest
from unittest.mock import patch
from api._auth import authenticate, require_role, Principal, AuthError, login, update_self, manage_user
from api._supabase import ServiceError

UID='10000000-0000-0000-0000-000000000001'
AID='90000000-0000-0000-0000-000000000001'


class AuthTransport:
    def __init__(self):
        self.row=dict(id=UID,auth_user_id=AID,username='admin',email='admin@example.test',
                      name='가상 사용자',role='admin',is_active=True)
        self.bad_token=False
        self.bad_password=False
        self.allowed=True
        self.missing=False
        self.down=False

    def request(self,method,path,*,body=None,schema=None,bearer=None):
        if self.down:
            raise ServiceError(503)
        if path=='/auth/v1/user':
            if self.bad_token:
                raise ServiceError(401)
            return {'id':AID,'email':'admin@example.test'}
        if path=='/rest/v1/rpc/consume_login_attempt':
            return self.allowed
        if path.startswith('/rest/v1/users?'):
            if method=='PATCH':
                self.row.update(body)
            return [] if self.missing else [self.row.copy()]
        if path=='/auth/v1/token?grant_type=password':
            if self.bad_password:
                raise ServiceError(400)
            return dict(access_token='test-token',refresh_token='test-refresh',expires_in=3600,
                        token_type='bearer',user={'id':AID})
        raise AssertionError((method,path))


class AuthApiTests(unittest.TestCase):
    def setUp(self):
        self.secret=patch.dict(os.environ,AUTH_RATE_LIMIT_SECRET='local-test-secret-32-characters-only')
        self.secret.start()
        self.addCleanup(self.secret.stop)

    def assert_error(self,status,call):
        with self.assertRaises(AuthError) as error:
            call()
        self.assertEqual(error.exception.status,status)
        return error.exception.payload()

    def test_no_or_forged_token_is_rejected(self):
        server=AuthTransport()
        self.assert_error(401,lambda:authenticate({},server))
        server.bad_token=True
        self.assert_error(401,lambda:authenticate({'Authorization':'Bearer forged'},server))

    def test_live_role_and_activation_are_read_for_every_request(self):
        server=AuthTransport()
        headers={'Authorization':'Bearer test-token'}
        self.assertEqual(authenticate(headers,server).role,'admin')
        server.row['role']='viewer'
        self.assertEqual(authenticate(headers,server).role,'viewer')
        server.row['is_active']=False
        self.assert_error(401,lambda:authenticate(headers,server))

    def test_valid_auth_without_business_link_is_rejected(self):
        server=AuthTransport()
        server.missing=True
        self.assert_error(401,lambda:authenticate({'Authorization':'Bearer test-token'},server))

    def test_viewer_cannot_manage_accounts(self):
        self.assert_error(403,lambda:manage_user(Principal(UID,AID,'viewer'),'disable',{'id':UID},None))

    def test_profile_rejects_security_fields_before_changes(self):
        for field in ['role','auth_user_id','is_active','password_hash','email']:
            server=AuthTransport()
            self.assert_error(400,lambda:update_self(Principal(UID,AID,'admin'),{field:'admin'},server))
            self.assertEqual(server.row['role'],'admin')

    def test_profile_update_preserves_omitted_fields_and_can_clear_phone(self):
        server=AuthTransport()
        server.row['phone']='010-0000-0000'
        result=update_self(Principal(UID,AID,'admin'),{'phone':''},server)
        self.assertEqual(result['phone'],'')
        self.assertEqual(result['name'],'가상 사용자')
        self.assertNotIn('auth_user_id',result)

    def test_unknown_id_wrong_password_and_inactive_use_identical_error(self):
        results=[]
        for case in ['missing','bad_password','inactive']:
            server=AuthTransport()
            if case=='inactive': server.row['is_active']=False
            else: setattr(server,case,True)
            results.append(self.assert_error(401,lambda:login('admin','wrong-password','127.0.0.1',server)))
        self.assertEqual(results[0],results[1])
        self.assertEqual(results[1],results[2])

    def test_rate_limit_applies_before_unknown_user_lookup(self):
        server=AuthTransport()
        server.allowed=False
        server.missing=True
        self.assert_error(429,lambda:login('unknown','wrong-password','127.0.0.1',server))

    def test_login_returns_only_required_session_and_profile(self):
        result=login('admin','correct-password-87','127.0.0.1',AuthTransport())
        self.assertEqual(result['profile']['id'],UID)
        self.assertEqual(result['session']['access_token'],'test-token')
        self.assertNotIn('auth_user_id',result['profile'])

    def test_service_failure_is_not_reported_as_bad_password(self):
        server=AuthTransport()
        server.down=True
        self.assert_error(503,lambda:login('admin','correct-password-87','127.0.0.1',server))

    def test_admin_update_does_not_accept_combined_profile_and_password(self):
        from test_accounts import AccountService, AccountTransport
        self.assert_error(400,lambda:manage_user(Principal(UID,AID,'admin'),'update',
                          {'id':UID,'name':'New','password':'new-password-87'},AccountService(AccountTransport())))


if __name__=='__main__': unittest.main()
