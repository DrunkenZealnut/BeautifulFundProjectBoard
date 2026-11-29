"""Catch missing core columns, mistaken legacy scope and sensitive inventory output."""
import json
import os
import unittest
from unittest.mock import patch
from scripts.security_inventory import DbConnection, inventory, validate_inventory


class MetadataConnection:
    def query(self, sql):
        if 'information_schema.columns' in sql:
            fields = {
                ('bf', 'users'): ['id', 'username', 'email', 'role', 'is_active', 'password_hash'],
                ('bf', 'projects'): ['id', 'name'],
                ('bf', 'budget_executions'): ['id', 'project_id', 'created_by', 'status', 'amount'],
                ('bf', 'documents'): ['id', 'execution_id', 'file_path'],
                ('bf', 'comments'): ['id', 'parent_type', 'parent_id', 'author_id'],
                ('public', 'users'): ['id', 'username', 'email', 'role', 'is_active', 'password_hash'],
                ('public', 'other_app'): ['id', 'password_hash'],
            }
            return [dict(table_schema=s, table_name=t, column_name=c, data_type='text')
                    for (s, t), columns in fields.items() for c in columns]
        return []


class InventoryTests(unittest.TestCase):
    def test_connection_ignores_inherited_libpq_targets(self):
        inherited = {'PGHOSTADDR': '10.0.0.9', 'PGSERVICE': 'other', 'PGSSLMODE': 'disable', 'PATH': os.environ.get('PATH', '')}
        with patch.dict(os.environ, inherited, clear=True):
            env = DbConnection('postgresql://reader@127.0.0.1:56322/postgres').env
        self.assertNotIn('PGHOSTADDR', env)
        self.assertNotIn('PGSERVICE', env)
        self.assertNotIn('PGSSLMODE', env)
        self.assertEqual((env['PGHOST'], env['PGPORT'], env['PATH']), ('127.0.0.1', '56322', inherited['PATH']))

    def test_legacy_candidates_do_not_include_other_app(self):
        report = inventory(MetadataConnection())
        self.assertIn('public.users', report['legacy_candidates'])
        self.assertNotIn('public.other_app', report['legacy_candidates'])

    def test_core_shape_and_comment_variant_are_recognized(self):
        report = inventory(MetadataConnection())
        self.assertEqual(validate_inventory(report), [])
        self.assertEqual(report['comment_shape'], 'typed_parent')
        self.assertNotIn('password_hash_value', json.dumps(report))

    def test_missing_user_id_stops_application(self):
        report = inventory(MetadataConnection())
        report['columns'] = [c for c in report['columns']
                             if not (c['table_schema'] == 'bf' and c['table_name'] == 'users'
                                     and c['column_name'] == 'id')]
        self.assertIn('bf.users: missing id', validate_inventory(report))

    def test_ambiguous_comment_shape_requires_review(self):
        report = inventory(MetadataConnection())
        report['columns'].append(dict(table_schema='bf', table_name='comments',
                                      column_name='board_id', data_type='uuid'))
        self.assertIn('bf.comments: ambiguous parent shape', validate_inventory(report))


if __name__ == '__main__':
    unittest.main()
