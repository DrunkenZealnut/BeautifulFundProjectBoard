"""Exercise real app/SDK with only virtual local API and DB responses."""
import base64
import json
from pathlib import Path
import sys
import time
import unittest
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright,expect
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from scripts.prepare_browser_assets import ASSETS,asset_path

ORIGIN='http://127.0.0.1:8877'
DB='http://127.0.0.1:56321'
UID='10000000-0000-0000-0000-000000000001'
AID='90000000-0000-0000-0000-000000000001'
PID='20000000-0000-0000-0000-000000000001'
def token():
    encode=lambda value:base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip('=')
    return encode({'alg':'HS256','typ':'JWT'})+'.'+encode({'sub':AID,'aud':'authenticated','role':'authenticated','exp':int(time.time())+3600})+'.c2lnbmF0dXJl'

class AuthBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        missing=[url for url in ASSETS if not asset_path(url).exists()]
        if missing:raise RuntimeError('Run scripts/prepare_browser_assets.py first; browser tests never access the internet')
        cls.playwright=sync_playwright().start();cls.browser=cls.playwright.chromium.launch(headless=True)
    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.playwright.stop()
    def setup_page(self,width=1440,role='admin',inactive=False,forged=False):
        self.context=self.browser.new_context(viewport={'width':width,'height':900 if width>400 else 844},service_workers='block')
        self.addCleanup(self.context.close)
        self.page=self.context.new_page();self.errors=[];self.external=[];self.calls=[]
        self.page.on('pageerror',lambda error:self.errors.append(str(error)))
        self.page.on('console',lambda message:self.errors.append(message.text) if message.type=='error' else None)
        self.profile=dict(id=UID,username='virtual-admin',name='가상 관리자',email='virtual@example.test',role=role,phone='',organization='가상 기관',position='')
        self.inactive=inactive
        self.session=dict(access_token=token(),refresh_token='virtual-refresh',expires_in=3600,token_type='bearer',user={'id':AID,'email':'virtual@example.test','aud':'authenticated','role':'authenticated'})
        init="window.BF_LOCAL_CONFIG={supabaseUrl:'"+DB+"',supabaseKey:'local-test-anon-key'};"
        if forged:init+="localStorage.setItem('bf_user_session',JSON.stringify({id:'forged',role:'admin',expiresAt:9999999999999}));"
        self.page.add_init_script(init)
        self.page.route('**/*',self.route)
        self.page.goto(ORIGIN+'/index.html')
    def route(self,route):
        request=route.request;url=request.url;parsed=urlsplit(url)
        if url in ASSETS:
            route.fulfill(status=200,content_type='application/javascript',body=asset_path(url).read_bytes());return
        if parsed.netloc not in ('127.0.0.1:8877','127.0.0.1:56321'):
            if 'supabase.co' in parsed.netloc or 'vercel.app' in parsed.netloc:self.external.append(url)
            route.fulfill(status=200,content_type='application/javascript',body='');return
        if parsed.netloc=='127.0.0.1:56321':
            self.calls.append((parsed.path,request.method,request.post_data,request.headers))
            if parsed.path.startswith('/auth/v1/'):
                value=self.session if parsed.path.endswith('/token') else self.session['user']
            elif parsed.path=='/rest/v1/rpc/current_profile':value=None if self.inactive else self.profile
            elif parsed.path=='/rest/v1/rpc/app_capabilities':value={'comments':'typed','comment_author_name':False}
            elif parsed.path=='/rest/v1/projects':value=[dict(id=PID,name='가상 사업',organization='가상 기관',year=2026,is_active=True)]
            else:value=[]
            singular='application/vnd.pgrst.object+json' in request.headers.get('accept','')
            if singular and isinstance(value,list):value=value[0] if value else None
            route.fulfill(status=200,json=value,headers={'Access-Control-Allow-Origin':ORIGIN,'Access-Control-Allow-Headers':'*','content-range':'0-0/0'});return
        if parsed.path=='/api/auth':
            data=json.loads(request.post_data or '{}')
            if data.get('action')=='login':route.fulfill(status=200,json={'session':self.session,'profile':self.profile})
            else:route.fulfill(status=200,json={'profile':self.profile})
            return
        path=ROOT/parsed.path.lstrip('/')
        if path.is_file():
            mime='text/html' if path.suffix=='.html' else 'application/javascript' if path.suffix=='.js' else 'text/plain'
            route.fulfill(status=200,content_type=mime,body=path.read_bytes())
        else:route.fulfill(status=200,body='')
    def login(self):
        self.page.get_by_placeholder('아이디를 입력하세요').fill('virtual-admin')
        self.page.get_by_placeholder('비밀번호를 입력하세요').fill('virtual-password-87')
        self.page.get_by_role('button',name='로그인',exact=True).click()
        expect(self.page.get_by_role('button',name='로그아웃',exact=True)).to_be_visible(timeout=15000)
    def assert_clean(self):
        self.assertEqual(self.external,[],'Production network request attempted')
        self.assertEqual(self.errors,[])
    def test_forged_legacy_session_cannot_load_business_data(self):
        self.setup_page(forged=True)
        expect(self.page.get_by_role('button',name='로그인',exact=True)).to_be_visible(timeout=15000)
        self.assertFalse(any(path.startswith('/rest/') for path,*_ in self.calls));self.assert_clean()
    def test_desktop_login_restore_and_logout_clear_business_view(self):
        self.setup_page();self.login();self.page.reload()
        expect(self.page.get_by_role('button',name='로그아웃',exact=True)).to_be_visible(timeout=15000)
        self.page.get_by_role('button',name='로그아웃',exact=True).click()
        expect(self.page.get_by_role('button',name='로그인',exact=True)).to_be_visible()
        self.assertEqual(self.page.locator('.header-user-info').count(),0);self.assert_clean()
    def test_mobile_login_logout(self):
        self.setup_page(width=390);self.login()
        self.page.get_by_role('button',name='로그아웃',exact=True).click()
        expect(self.page.get_by_role('button',name='로그인',exact=True)).to_be_visible();self.assert_clean()
    def test_inactive_profile_does_not_load_business_data(self):
        self.setup_page(inactive=True)
        self.page.get_by_placeholder('아이디를 입력하세요').fill('virtual-admin')
        self.page.get_by_placeholder('비밀번호를 입력하세요').fill('virtual-password-87')
        self.page.get_by_role('button',name='로그인',exact=True).click()
        expect(self.page.locator('.login-error')).to_be_visible(timeout=15000)
        self.assertFalse(any(path.startswith('/rest/') and not path.endswith('current_profile') for path,*_ in self.calls));self.assert_clean()

if __name__=='__main__':unittest.main()
