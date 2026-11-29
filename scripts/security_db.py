"""Run security fixtures in a local Supabase project; never load a linked project."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = Path(tempfile.gettempdir()) / ('bf-security-audit-' + hashlib.sha256(str(ROOT).encode()).hexdigest()[:10])
EXCLUDE = 'studio,realtime,mailpit,imgproxy,edge-runtime,logflare,vector,supavisor,postgres-meta'


def prepare():
    LOCAL.mkdir(mode=0o700, exist_ok=True)
    os.chmod(LOCAL, 0o700)
    local_supabase = LOCAL / 'supabase'
    migrations = local_supabase / 'migrations'
    migrations.mkdir(parents=True, exist_ok=True)
    # Files from an earlier checkout must not be applied or tested again.
    for stale in [*migrations.glob('*.sql'), *(local_supabase / 'tests').glob('*.sql')]:
        stale.unlink()
    shutil.copyfile(ROOT / 'tests/security/supabase/config.toml', local_supabase / 'config.toml')
    shutil.copyfile(ROOT / 'tests/security/fixtures/bf_baseline.sql', migrations / '20261006000000_baseline.sql')
    for source in (ROOT / 'supabase/migrations').glob('*.sql'):
        if source.name=='202610070002_access_enforce.sql':
            # This approval is specific to the virtual legacy table in bf_baseline.sql.
            (migrations/source.name).write_text("SET bf.security_legacy_tables='[\"public.users\"]';\n"+source.read_text())
        else:
            shutil.copyfile(source, migrations / source.name)
    tests = local_supabase / 'tests'
    tests.mkdir(exist_ok=True)
    for source in (ROOT / 'supabase/tests').glob('*.sql'):
        shutil.copyfile(source, tests / source.name)


def run(*args):
    env = {k: v for k, v in os.environ.items()
           if not any(word in k for word in ('SUPABASE', 'DATABASE', 'PGPASSWORD', 'PGHOST', 'PGPORT'))}
    process = subprocess.run(['supabase', '--workdir', str(LOCAL), *args],
                             env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    # CLI status may print development keys. Only print errors after redacting token-like words.
    import re
    safe = re.sub(r'eyJ[A-Za-z0-9_.-]+|sb_(?:secret|publishable)_[A-Za-z0-9_-]+', '[REDACTED]', process.stdout)
    if args[:2] == ('test', 'db') or process.returncode:
        print(safe[-12000:])
    if process.returncode:
        raise RuntimeError('Local security DB command failed; no remote project was used.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['reset', 'test', 'stop'])
    args = parser.parse_args()
    prepare()
    try:
        if args.action == 'reset':
            run('start', '-x', EXCLUDE)
            run('db', 'reset', '--local', '--no-seed')
        elif args.action == 'test':
            # Reset reapplies every current migration; `migration up` skips an edited file whose version already ran.
            run('db', 'reset', '--local', '--no-seed')
            run('test', 'db')
        else:
            run('stop')
        print(f'Local security DB {args.action}: PASS')
        return 0
    except (RuntimeError, FileNotFoundError) as exc:
        print(str(exc))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
