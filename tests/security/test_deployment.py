import ast
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
EXPECTED={'auth','admin-users','supabase-admin','hwpx','hwpx-fill','rewrite','neis'}

class DeploymentTests(unittest.TestCase):
    def test_only_seven_http_routes_and_helpers_are_private(self):
        exposed={p.stem for p in (ROOT/'api').rglob('*.py') if not any(part.startswith('_') for part in p.relative_to(ROOT/'api').parts)}
        self.assertEqual(exposed,EXPECTED)
        config=json.loads((ROOT/'vercel.json').read_text())
        self.assertEqual(set(config['functions']),{'api/'+n+'.py' for n in EXPECTED})

    def test_common_modules_and_hwpx_resources_resolve_without_external_credentials(self):
        for name in EXPECTED:
            tree=ast.parse((ROOT/'api'/f'{name}.py').read_text())
            self.assertTrue(any(isinstance(n,ast.ClassDef) and n.name=='handler' for n in tree.body))
        for name in ('_auth.py','_account.py','_supabase.py','_hwpxskill_scripts/build_hwpx.py'):
            self.assertTrue((ROOT/'api'/name).is_file(),name)
        self.assertTrue((ROOT/'api/hwpxskill_templates/base/Contents/header.xml').is_file())
        self.assertTrue((ROOT/'api/hwpxfill_templates/salary').is_dir())
        self.assertIn('_hwpxskill_scripts',(ROOT/'api/hwpx.py').read_text())

    def test_known_private_data_paths_are_excluded_from_cli_upload(self):
        from fnmatch import fnmatchcase
        patterns=[s.strip() for s in (ROOT/'.vercelignore').read_text().splitlines() if s.strip() and not s.startswith('#')]
        for path in ('account/virtual.xlsx','data/virtual.pdf','content/out/example/report.html','content/brand/photos/virtual.jpg','content/kb/_raw/virtual.json','content/templates/visual/_samples/virtual.pdf'):
            self.assertTrue(any(fnmatchcase(path,p) for p in patterns),path)
