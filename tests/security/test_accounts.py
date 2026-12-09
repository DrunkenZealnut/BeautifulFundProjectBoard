"""Catch ID loss, unsafe compensation and unrecoverable Auth/app split writes."""
import copy
import unittest
from urllib.parse import urlsplit, parse_qs
from uuid import UUID
from api._account import AccountService, AccountError
from api._supabase import ServiceError

UID = '10000000-0000-0000-0000-000000000001'
AID = '90000000-0000-0000-0000-000000000001'


class AccountTransport:
    """In-memory external HTTP boundary; the account orchestration remains real."""
    def __init__(self):
        self.users = {UID: dict(id=UID, username='admin', email='admin@example.test',
                               name='가상 관리자', role='admin', is_active=True, auth_user_id=None)}
        self.auth = {}
        self.operations = {}
        self.fail_link = False
        self.fail_delete = False
        self.fail_operation = False
        self.fail_change = False

    def request(self, method, path, *, body=None, schema=None, bearer=None):
        path_only = urlsplit(path).path
        query = parse_qs(urlsplit(path).query)
        if path_only == '/auth/v1/admin/users' and method == 'POST':
            self.auth[AID] = dict(id=AID, email=body['email'], user_metadata=body['user_metadata'])
            return copy.deepcopy(self.auth[AID])
        if path_only == '/auth/v1/admin/users' and method == 'GET':
            return {'users': list(self.auth.values())}
        if path_only.startswith('/auth/v1/admin/users/'):
            aid = path_only.rsplit('/', 1)[1]
            if method == 'DELETE':
                if self.fail_delete:
                    raise ServiceError(503)
                self.auth.pop(aid, None)
                return {}
            if method == 'PUT':
                self.auth[aid].update(body)
                return copy.deepcopy(self.auth[aid])
            if aid not in self.auth:
                raise ServiceError(404)
            return copy.deepcopy(self.auth[aid])
        table = path_only.rsplit('/', 1)[1]
        if table == 'apply_account_change':
            if self.fail_change: raise ServiceError(400)
            self.users[body['user_uuid']].update(body['fields'])
            return copy.deepcopy(self.users[body['user_uuid']])
        records = self.users if table == 'users' else self.operations
        if method == 'GET':
            rows = list(records.values())
            for key, values in query.items():
                if values[0].startswith('eq.'):
                    rows = [r for r in rows if str(r.get(key)) == values[0][3:]]
            return copy.deepcopy(rows)
        if method == 'POST':
            if table == 'account_operations' and self.fail_operation:
                raise ServiceError(503)
            records[body['id']] = copy.deepcopy(body)
            return [copy.deepcopy(body)]
        record_id = query['id'][0][3:]
        if method == 'PATCH':
            if table == 'users' and self.fail_link:
                raise ServiceError(503)
            records[record_id].update(body)
            return [copy.deepcopy(records[record_id])]
        if method == 'DELETE':
            records.pop(record_id, None)
            return []
        raise AssertionError((method, path))


class AccountTests(unittest.TestCase):
    def test_link_preserves_business_user_id_and_never_returns_hash(self):
        transport = AccountTransport()
        profile = AccountService(transport).link_existing(UID, 'correct-password-87')
        self.assertEqual(profile['id'], UID)
        self.assertEqual(transport.users[UID]['auth_user_id'], AID)
        self.assertNotIn('password_hash', profile)
        self.assertNotIn('auth_user_id', profile)

    def test_repeated_link_does_not_create_auth_user(self):
        transport = AccountTransport()
        transport.users[UID]['auth_user_id'] = AID
        AccountService(transport).link_existing(UID, 'correct-password-87')
        self.assertEqual(transport.auth, {})

    def test_link_failure_compensates_only_new_auth_user(self):
        transport = AccountTransport()
        transport.fail_link = True
        with self.assertRaises(AccountError):
            AccountService(transport).link_existing(UID, 'correct-password-87')
        self.assertEqual(transport.auth, {})
        self.assertIsNone(transport.users[UID]['auth_user_id'])
        self.assertEqual(next(iter(transport.operations.values()))['state'], 'rolled_back')

    def test_failed_compensation_is_recoverable_without_password(self):
        transport = AccountTransport()
        transport.fail_link = transport.fail_delete = True
        accounts = AccountService(transport)
        with self.assertRaises(AccountError):
            accounts.link_existing(UID, 'correct-password-87')
        operation = next(iter(transport.operations.values()))
        self.assertEqual(operation['state'], 'needs_recovery')
        self.assertNotIn('password', repr(operation))
        transport.fail_delete = False
        result = accounts.recover(operation['id'])
        self.assertEqual(result['state'], 'rolled_back')
        self.assertEqual(transport.auth, {})
        self.assertIn(UID, transport.users)

    def test_invalid_input_has_no_external_side_effect(self):
        for user_id, password in [('bad-id', 'correct-password-87'), (UID, ''), (UID, 'admin1234')]:
            transport = AccountTransport()
            with self.assertRaises(AccountError):
                AccountService(transport).link_existing(user_id, password)
            self.assertEqual(transport.auth, {})
            self.assertEqual(transport.operations, {})

    def test_create_rejects_duplicate_email_before_creating_auth_user(self):
        transport = AccountTransport()
        with self.assertRaises(AccountError):
            AccountService(transport).create(dict(username='other', email='admin@example.test',
                                                   name='Other', role='viewer'), 'correct-password-87')
        self.assertEqual(transport.auth, {})

    def test_create_links_new_profile_with_valid_uuid(self):
        transport = AccountTransport()
        result = AccountService(transport).create(dict(username='other', email='other@example.test',
                                                       name='Other', role='viewer'), 'correct-password-87')
        UUID(result['id'])
        self.assertEqual(transport.users[result['id']]['auth_user_id'], AID)
        self.assertTrue(transport.users[result['id']]['is_active'])

    def test_create_record_is_removed_if_operation_cannot_be_recorded(self):
        transport = AccountTransport()
        transport.fail_operation = True
        with self.assertRaises(AccountError):
            AccountService(transport).create(dict(username='other', email='other@example.test',
                                                   name='Other', role='viewer'), 'correct-password-87')
        self.assertEqual(list(transport.users), [UID])
        self.assertEqual(transport.auth, {})

    def test_recovery_can_be_repeated_after_successful_rollback(self):
        transport = AccountTransport()
        transport.fail_link = transport.fail_delete = True
        accounts = AccountService(transport)
        with self.assertRaises(AccountError):
            accounts.link_existing(UID, 'correct-password-87')
        operation_id = next(iter(transport.operations))
        transport.fail_delete = False
        self.assertEqual(accounts.recover(operation_id)['state'], 'rolled_back')
        self.assertEqual(accounts.recover(operation_id)['state'], 'rolled_back')

    def test_recovery_finishes_if_auth_was_already_deleted_before_checkpoint(self):
        transport = AccountTransport()
        operation_id = '80000000-0000-0000-0000-000000000001'
        transport.operations[operation_id] = dict(id=operation_id,user_id=UID,auth_user_id=AID,
                                                   created_business=False,state='needs_recovery')
        result = AccountService(transport).recover(operation_id)
        self.assertEqual(result['state'], 'rolled_back')
        self.assertIn(UID, transport.users)

    def test_admin_email_update_changes_both_records_without_auth_id_change(self):
        transport = AccountTransport()
        accounts = AccountService(transport)
        accounts.link_existing(UID, 'correct-password-87')
        result = accounts.update_user(UID, {'email':'new@example.test','name':'New Name'})
        self.assertEqual(result['email'], 'new@example.test')
        self.assertEqual(transport.auth[AID]['email'], 'new@example.test')
        self.assertEqual(transport.users[UID]['auth_user_id'], AID)

    def test_failed_business_email_update_restores_auth_email(self):
        transport = AccountTransport()
        accounts = AccountService(transport)
        accounts.link_existing(UID, 'correct-password-87')
        transport.fail_change = True
        with self.assertRaises(AccountError):
            accounts.update_user(UID, {'email':'new@example.test'})
        self.assertEqual(transport.users[UID]['email'], 'admin@example.test')
        self.assertEqual(transport.auth[AID]['email'], 'admin@example.test')

    def test_lost_auth_email_response_still_restores_auth_email(self):
        # Auth applied the new email, but its response was lost before the business update.
        transport = AccountTransport()
        accounts = AccountService(transport)
        accounts.link_existing(UID, 'correct-password-87')
        original, lost = transport.request, []
        def request(method, path, **kwargs):
            result = original(method, path, **kwargs)
            if method == 'PUT' and path.startswith('/auth/v1/admin/users/') and not lost:
                lost.append(path)
                raise ServiceError(504)
            return result
        transport.request = request
        with self.assertRaises(AccountError):
            accounts.update_user(UID, {'email':'new@example.test'})
        self.assertEqual(transport.users[UID]['email'], 'admin@example.test')
        self.assertEqual(transport.auth[AID]['email'], 'admin@example.test')
        op = next(o for o in transport.operations.values() if o.get('operation_kind') == 'email')
        self.assertEqual(op['state'], 'rolled_back')

    def test_update_rejects_auth_mapping_and_combined_password_change(self):
        for fields in [{'auth_user_id':AID}, {'name':'New','password':'new-password-87'}]:
            with self.assertRaises(AccountError):
                AccountService(AccountTransport()).update_user(UID,fields)

    def test_create_invalid_field_types_and_lengths_are_rejected_before_writes(self):
        for bad in [{'username':None},{'name':17},{'email':'x'*110+'@example.test'},
                    {'phone':{}},{'organization':'x'*101}]:
            transport = AccountTransport()
            fields = dict(username='new',email='new@example.test',name='New',role='viewer')
            fields.update(bad)
            with self.assertRaises(AccountError):
                AccountService(transport).create(fields,'correct-password-87')
            self.assertEqual(list(transport.users),[UID])
            self.assertEqual(transport.auth,{})


if __name__ == '__main__':
    unittest.main()
