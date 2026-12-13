"""Read schema metadata only. Never fetch application rows or secret values."""
import argparse
import getpass
import json
import os
import shutil
import subprocess
from urllib.parse import urlparse, unquote

APP_TABLES = frozenset('users projects budget_executions documents schedules participants '
                      'galleries boards attachments comments activity_logs system_settings '
                      'recipients schools school_textbooks newsletters payee_budget_rules'.split())
REQUIRED = {
    'users': {'id', 'username', 'email', 'role', 'is_active', 'password_hash'},
    'projects': {'id', 'name'},
    'budget_executions': {'id', 'project_id', 'created_by', 'status', 'amount'},
    'documents': {'id', 'execution_id', 'file_path'},
}


class DbConnection:
    def __init__(self, url):
        parsed = urlparse(url)
        if parsed.scheme not in ('postgres', 'postgresql') or not parsed.hostname:
            raise ValueError('A PostgreSQL connection is required.')
        # libpq reads PGHOSTADDR, PGSERVICE and similar variables; inherit none so only this URL is used.
        inherited = {k: v for k, v in os.environ.items() if not k.startswith('PG')}
        self.env = dict(inherited, PGHOST=parsed.hostname,
                        PGPORT=str(parsed.port or 5432), PGDATABASE=unquote(parsed.path[1:]),
                        PGUSER=unquote(parsed.username or ''),
                        PGPASSWORD=unquote(parsed.password or ''),
                        PGOPTIONS='-c default_transaction_read_only=on -c statement_timeout=15000')
        if parsed.hostname not in ('localhost', '127.0.0.1', '::1'):
            self.env['PGSSLMODE'] = 'verify-full'

    def query(self, sql):
        if not shutil.which('psql'):
            raise RuntimeError('psql is required; install PostgreSQL client tools before inventory.')
        query = "SELECT COALESCE(json_agg(t), '[]'::json) FROM (" + sql + ') t;'
        result = subprocess.run(['psql', '-X', '-A', '-t', '-v', 'ON_ERROR_STOP=1'],
                                input=query, text=True, capture_output=True, env=self.env)
        if result.returncode:
            raise RuntimeError('Read-only inventory failed. Check connection and permissions.')
        return json.loads(result.stdout)


def _columns(report, schema, table):
    return {row['column_name'] for row in report['columns']
            if row['table_schema'] == schema and row['table_name'] == table}


def _comment_shape(columns):
    typed = {'parent_type', 'parent_id'} <= columns
    foreign = bool({'board_id', 'gallery_id'} & columns)
    if typed and foreign:
        return 'ambiguous'
    return 'typed_parent' if typed else 'foreign_keys' if foreign else 'unknown'


def inventory(connection):
    report = {'columns': connection.query("SELECT table_schema, table_name, column_name, data_type "
                                         "FROM information_schema.columns "
                                         "WHERE table_schema IN ('bf','public') ORDER BY 1,2,3"),
              'policies': connection.query("SELECT schemaname,tablename,policyname,roles,cmd,qual,with_check "
                                           "FROM pg_policies WHERE schemaname IN ('bf','public','storage')"),
              'grants': connection.query("SELECT table_schema,table_name,grantee,privilege_type "
                                         "FROM information_schema.role_table_grants "
                                         "WHERE table_schema IN ('bf','public')"),
              'functions': connection.query("SELECT routine_schema,routine_name,security_type "
                                            "FROM information_schema.routines "
                                            "WHERE routine_schema IN ('bf','public')"),
              'buckets': connection.query('SELECT id,public,file_size_limit FROM storage.buckets')}
    report['legacy_candidates'] = sorted('public.' + name for name in APP_TABLES
                                         if {'id'} <= _columns(report, 'public', name)
                                         and (REQUIRED.get(name, set()) <= _columns(report, 'public', name)))
    report['comment_shape'] = _comment_shape(_columns(report, 'bf', 'comments'))
    return report


def validate_inventory(report):
    errors = []
    for table, required in REQUIRED.items():
        missing = required - _columns(report, 'bf', table)
        if missing:
            errors.append(f"bf.{table}: missing {', '.join(sorted(missing))}")
    shape = _comment_shape(_columns(report, 'bf', 'comments'))
    if shape in ('ambiguous', 'unknown'):
        errors.append(f'bf.comments: {shape} parent shape')
    return errors


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    try:
        connection = DbConnection(os.environ.get('BF_DATABASE_URL') or getpass.getpass('DB connection: '))
        report = inventory(connection)
        report['validation_errors'] = validate_inventory(report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return bool(report['validation_errors'])
    except (ValueError, RuntimeError) as exc:
        print(str(exc))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
