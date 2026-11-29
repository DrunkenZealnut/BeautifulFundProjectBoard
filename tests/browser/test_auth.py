"""Exercise real app/SDK with only virtual local API and DB responses."""
import base64
import json
import re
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
    def setup_page(self,width=1440,role='admin',inactive=False,forged=False,local=False,extra_init=''):
        self.context=self.browser.new_context(viewport={'width':width,'height':900 if width>400 else 844},service_workers='block')
        self.addCleanup(self.context.close)
        self.page=self.context.new_page();self.errors=[];self.external=[];self.calls=[]
        self.page.on('pageerror',lambda error:self.errors.append(str(error)))
        self.page.on('console',lambda message:self.errors.append(message.text) if message.type=='error' and not (getattr(self,'admin_failure',False) and message.text=='Failed to load resource: the server responded with a status of 400 (Bad Request)') and not any(message.text.startswith('Failed to load resource: the server responded with a status of '+code) for code in self.expected_status) else None)
        self.profile=dict(id=UID,username='virtual-admin',name='가상 관리자',email='virtual@example.test',role=role,phone='',organization='가상 기관',position='')
        self.inactive=inactive;self.local=local;self.missing_key=[]
        self.admin_failure=False;self.admin_calls=[];self.fail_writes=set()
        # Statuses a test injects on purpose; the browser logs them as resource errors.
        self.expected_status={'503'} if local and inactive else set()
        self.capabilities={'comment_shape':'typed_parent','comment_author_name':False}
        self.rows={'users':[dict(self.profile,is_active=True),dict(id='10000000-0000-0000-0000-000000000002',username='virtual-staff',name='가상 직원',email='staff@example.test',role='staff',is_active=True)],'projects':[dict(id=PID,name='가상 사업',organization='가상 기관',year=2026,is_active=True)]}
        self.session=dict(access_token=token(),refresh_token='virtual-refresh',expires_in=3600,token_type='bearer',user={'id':AID,'email':'virtual@example.test','aud':'authenticated','role':'authenticated'})
        init="window.BF_LOCAL_CONFIG={supabaseUrl:'"+(ORIGIN if local else DB)+"',supabaseKey:'local-test-anon-key',autoLogin:"+('true' if local else 'false')+(",localKey:'virtual-local-key'" if local else '')+"};"
        if forged:init+="localStorage.setItem('bf_user_session',JSON.stringify({id:'forged',role:'admin',expiresAt:9999999999999}));"
        init+=extra_init
        self.page.add_init_script(init)
        self.page.route('**/*',self.route)
        self.page.goto(ORIGIN+'/index.html')
    def route(self,route):
        request=route.request;url=request.url;parsed=urlsplit(url)
        if url in ASSETS:
            route.fulfill(status=200,content_type='application/javascript',body=asset_path(url).read_bytes());return
        if parsed.netloc not in ('127.0.0.1:8877','127.0.0.1:56321'):
            if 'supabase.co' in parsed.netloc or 'vercel.app' in parsed.netloc or request.resource_type not in ('script','stylesheet','font'):self.external.append(url)
            route.fulfill(status=200,content_type='application/javascript',body='');return
        # The local server accepts its launch key only as a header; every local data request must carry it.
        if self.local and parsed.netloc=='127.0.0.1:8877' and (parsed.path.startswith(('/rest/','/storage/','/api/'))) and request.headers.get('x-bf-local-key')!='virtual-local-key':
            self.missing_key.append(parsed.path);route.fulfill(status=403,json={'error':{'message':'missing local key'}});return
        if parsed.netloc=='127.0.0.1:56321' or parsed.path.startswith(('/rest/','/storage/')):
            if parsed.path.startswith('/storage/'):
                # Uploads are binary; only the JSON body of a removal is recorded.
                self.calls.append((parsed.path,request.method,request.post_data if request.method=='DELETE' else None,request.headers))
                if request.method=='GET':
                    if parsed.path.endswith('.png'):
                        from base64 import b64decode
                        route.fulfill(status=200,content_type='image/png',body=b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a3AAAAABJRU5ErkJggg=='))
                    else:route.fulfill(status=200,content_type='text/plain',body='virtual evidence')
                else:route.fulfill(status=200,json={'Key':parsed.path,'Id':'virtual-object'})
                return
            self.calls.append((parsed.path,request.method,request.post_data,request.headers))
            if parsed.path.startswith('/auth/v1/'):
                value=self.session if parsed.path.endswith('/token') else self.session['user']
            elif parsed.path=='/rest/v1/rpc/current_profile':value=None if self.inactive else self.profile
            elif parsed.path=='/rest/v1/rpc/app_capabilities':value=self.capabilities
            elif parsed.path=='/rest/v1/rpc/execution_summaries':value=[dict(id='30000000-0000-0000-0000-000000000001',project_id=PID,execution_date='2026-10-01',budget_item_name='가상 항목',amount=12000,status='pending',recipient='PRIVATE_PAYEE',description='PRIVATE_DESCRIPTION',notes='PRIVATE_NOTES')]
            else:
                table=parsed.path.rsplit('/',1)[-1];values=self.rows.setdefault(table,[])
                if request.method!='GET' and table in self.fail_writes:
                    route.fulfill(status=403,json={'code':'42501','message':'permission denied'},headers={'Access-Control-Allow-Origin':ORIGIN,'Access-Control-Allow-Headers':'*'});return
                query=parse_qs(parsed.query)
                filtered=values
                for key,terms in query.items():
                    if terms[0].startswith('eq.'):filtered=[row for row in filtered if str(row.get(key))==terms[0][3:]]
                if request.method=='POST':
                    body=json.loads(request.post_data or '{}');created=body if isinstance(body,list) else [body]
                    for row in created:row.setdefault('id','70000000-0000-0000-0000-'+str(len(values)+1).zfill(12));row.setdefault('created_at','2026-10-07T00:00:00Z')
                    values.extend(created);value=created
                elif request.method=='PATCH':
                    body=json.loads(request.post_data or '{}')
                    for row in filtered:row.update(body)
                    value=filtered
                else:
                    # Return only selected columns like PostgREST so a missing column reaches the app.
                    value=filtered;columns=query.get('select',['*'])[0]
                    if not any(mark in columns for mark in '*(:'):
                        keep=columns.split(',');value=[{key:row[key] for key in keep if key in row} for row in filtered]
            singular='application/vnd.pgrst.object+json' in request.headers.get('accept','')
            if singular and isinstance(value,list):value=value[0] if value else None
            route.fulfill(status=200,json=value,headers={'Access-Control-Allow-Origin':ORIGIN,'Access-Control-Allow-Headers':'*','content-range':'0-0/0'});return
        if parsed.path=='/api/local-session':
            if self.inactive:route.fulfill(status=503,json={'error':{'message':'가상 로컬 연결 실패'}});return
            route.fulfill(status=200,json={'profile':self.profile});return
        if parsed.path=='/api/auth':
            data=json.loads(request.post_data or '{}')
            if data.get('action')=='login':route.fulfill(status=200,json={'session':self.session,'profile':self.profile})
            else:route.fulfill(status=200,json={'profile':self.profile})
            return
        if parsed.path=='/api/admin-users':
            data=json.loads(request.post_data or '{}');self.admin_calls.append(data)
            fields=data['fields'];action=data['action']
            if self.admin_failure or (action=='create' and 'is_active' in fields):
                route.fulfill(status=400,json={'error':{'message':'가상 계정 작업 실패'}});return
            if action=='create':
                profile={key:value for key,value in fields.items() if key!='password'}
                profile.update(id='10000000-0000-0000-0000-000000000005',is_active=True);self.rows['users'].append(profile)
            else:
                profile=next(row for row in self.rows['users'] if row['id']==fields['id'])
                if action in ('disable','restore'):profile['is_active']=action=='restore'
                elif action=='update':profile.update(fields)
            route.fulfill(status=200,json={'profile':profile});return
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
        self.assertEqual(self.missing_key,[],'Local request without the launch key header')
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

    def test_viewer_uses_summary_and_safe_settings_without_private_sources(self):
        self.setup_page(role='viewer');self.login();self.page.wait_for_timeout(250)
        forbidden={'budget_executions','recipients','system_settings','documents','schools','newsletters','payee_budget_rules'}
        self.assertFalse(any(path.rsplit('/',1)[-1] in forbidden for path,*_ in self.calls))
        self.assertTrue(any(path.endswith('/execution_summaries') for path,*_ in self.calls))
        self.page.get_by_role('button',name='💰 예산관리',exact=True).click()
        self.assertEqual(self.page.get_by_role('button',name='📝 집행등록',exact=True).count(),0)
        self.assertNotIn('PRIVATE_',self.page.locator('#root').inner_text());self.assert_clean()

    def test_participant_has_no_finance_or_admin_controls(self):
        self.setup_page(role='participant');self.login();self.page.wait_for_timeout(250)
        self.assertEqual(self.page.get_by_role('button',name='💰 예산관리',exact=True).count(),0)
        self.assertEqual(self.page.get_by_role('button',name='⚙️ 관리자',exact=True).count(),0)
        self.assertFalse(any(path.endswith('/budget_executions') or path.endswith('/execution_summaries') for path,*_ in self.calls));self.assert_clean()

    def open_new_user(self):
        self.page.get_by_role('button',name='⚙️ 관리자',exact=True).click()
        self.page.get_by_role('button',name='+ 새 사용자 추가',exact=True).click()
        self.page.get_by_placeholder('영문 아이디').fill('virtual-new')
        self.page.get_by_placeholder('사용자 이름').fill('가상 새 직원')
        self.page.get_by_placeholder('비밀번호 입력',exact=True).fill('virtual-password-88')
        self.page.get_by_placeholder('email@example.com').fill('virtual-new@example.test')
    def test_admin_create_disable_restore_use_api_without_hash_writes(self):
        self.setup_page();self.login();self.open_new_user()
        self.page.get_by_role('button',name='사용자 추가',exact=True).click()
        expect(self.page.locator('.success-message')).to_contain_text('추가되었습니다')
        row=self.page.get_by_role('row').filter(has_text='virtual-new');self.page.on('dialog',lambda dialog:dialog.accept())
        row.get_by_role('button',name='삭제',exact=True).click()
        expect(self.page.locator('.success-message')).to_contain_text('비활성화')
        row.get_by_role('button',name='복원',exact=True).click()
        expect(self.page.locator('.success-message')).to_contain_text('복원')
        self.assertEqual([call['action'] for call in self.admin_calls],['create','disable','restore'])
        self.assertFalse(any(path.endswith('/users') and method!='GET' for path,method,*_ in self.calls));self.assert_clean()
    def test_failed_admin_create_preserves_input_and_shows_no_success(self):
        self.setup_page();self.login();self.open_new_user();self.admin_failure=True
        self.page.get_by_role('button',name='사용자 추가',exact=True).click()
        expect(self.page.locator('.error-message')).to_contain_text('실패')
        expect(self.page.get_by_placeholder('영문 아이디')).to_have_value('virtual-new')
        self.assertEqual(self.page.locator('.success-message').count(),0);self.assert_clean()

    def test_staff_history_edits_only_own_pending_and_has_no_approval(self):
        self.setup_page(role='staff')
        self.rows['budget_executions']=[dict(id='30000000-0000-0000-0000-'+str(i).zfill(12),project_id=PID,created_by=owner,status=status,execution_date='2026-10-01',subcategory_name='가상 분류',budget_item_name='가상 항목',amount=12000,type='기타',description='가상 집행') for i,(owner,status) in enumerate([(UID,'pending'),('other','pending'),(UID,'approved')],1)]
        self.login();self.page.get_by_role('button',name='💰 예산관리',exact=True).click()
        self.page.get_by_role('button',name='📋 집행내역',exact=True).click()
        expect(self.page.get_by_role('button',name='✏️ 수정',exact=True)).to_have_count(1)
        self.assertEqual(self.page.get_by_role('button',name='✅ 승인',exact=True).count(),0)
        self.assertEqual(self.page.get_by_role('button',name='일괄 승인',exact=True).count(),0);self.assert_clean()

    def test_admin_assigns_projects_explicitly_from_user_list(self):
        self.setup_page();self.login()
        self.page.get_by_role('button',name='⚙️ 관리자',exact=True).click()
        button=self.page.get_by_role('button',name='사업 배정',exact=True).nth(1)
        expect(button).to_be_visible(timeout=3000);button.click()
        self.page.get_by_role('checkbox',name='가상 사업',exact=True).check()
        self.page.get_by_role('button',name='사업 배정 저장',exact=True).click()
        expect(self.page.get_by_text('사업 배정을 저장했습니다.',exact=True)).to_be_visible()
        self.assertEqual(self.admin_calls[-1],{'action':'projects','fields':{'id':'10000000-0000-0000-0000-000000000002','project_ids':[PID]}})
        self.assert_clean()

    def test_admin_schedule_board_gallery_and_evidence_registration(self):
        self.setup_page();self.login();self.page.on('dialog',lambda dialog:dialog.accept())
        self.page.get_by_role('button',name='📅 일정관리',exact=True).click()
        self.page.get_by_role('button',name='+ 일정 추가',exact=True).click()
        self.page.get_by_placeholder('일정 제목',exact=True).fill('가상 일정 등록')
        self.page.get_by_role('button',name='등록',exact=True).click()
        self.page.get_by_role('button',name='📋 게시판',exact=True).click()
        self.page.get_by_role('button',name='✏️ 글쓰기',exact=True).click()
        self.page.get_by_placeholder('제목을 입력하세요',exact=True).fill('가상 게시글 등록')
        self.page.locator('[contenteditable=true]').fill('가상 게시글 내용')
        self.page.get_by_placeholder('비밀번호를 입력하세요',exact=True).fill('virtual-post-password')
        self.page.locator('.content-area input[type=file]').set_input_files({'name':'board.txt','mimeType':'text/plain','buffer':b'virtual attachment'})
        self.page.get_by_role('button',name='등록',exact=True).click()
        expect(self.page.get_by_text('가상 게시글 등록',exact=True)).to_be_visible()
        self.page.get_by_role('button',name='📸 갤러리',exact=True).click()
        self.page.get_by_role('button',name='✏️ 글쓰기',exact=True).click()
        self.page.get_by_placeholder('사진 제목을 입력하세요',exact=True).fill('가상 갤러리 등록')
        self.page.get_by_placeholder('비밀번호를 입력하세요',exact=True).fill('virtual-photo-password')
        from base64 import b64decode
        self.page.locator('.content-area input[type=file]').set_input_files({'name':'photo.png','mimeType':'image/png','buffer':b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a3AAAAABJRU5ErkJggg==')})
        self.page.get_by_role('button',name='등록',exact=True).click()
        expect(self.page.get_by_text('가상 갤러리 등록',exact=True)).to_be_visible()
        self.page.get_by_role('button',name='💰 예산관리',exact=True).click()
        self.page.get_by_role('button',name='📝 집행등록',exact=True).click()
        self.page.locator('.form-group').filter(has=self.page.locator('label',has_text='예산 분류')).locator('select').select_option(index=1)
        self.page.locator('.form-group').filter(has=self.page.locator('label',has_text='예산 항목')).locator('select').select_option(index=1)
        self.page.get_by_placeholder('금액 입력',exact=True).fill('12000')
        self.page.locator('.form-group').filter(has=self.page.locator('label',has_text='결제 방법')).locator('select').select_option(label='카드')
        self.page.get_by_placeholder('집행 내용 상세 설명',exact=True).fill('가상 집행 등록')
        self.page.get_by_role('button',name='💾 등록하기',exact=True).click()
        self.page.get_by_role('button',name='📋 집행내역',exact=True).click()
        expect(self.page.get_by_text('가상 집행 등록',exact=True)).to_be_visible()
        with self.page.expect_file_chooser() as chooser:
            self.page.get_by_role('button',name='📎 첨부하기',exact=True).first.click()
        chooser.value.set_files({'name':'evidence.txt','mimeType':'text/plain','buffer':b'virtual evidence'})
        expect(self.page.get_by_role('button',name='⬇️ evidence.txt',exact=True)).to_be_visible()
        self.assertNotEqual(self.rows['galleries'][0]['image_path'],'placeholder')
        for table in ['schedules','boards','galleries','budget_executions']:
            self.assertEqual(self.rows[table][0]['project_id'],PID)
        # Without the F-18 columns the app must not send them (insert would fail upstream).
        self.assertNotIn('income_type',self.rows['budget_executions'][0])
        self.assertEqual(self.page.get_by_text('🧾 세금·공제 (원천징수)').count(),0)
        uploads=[path for path,method,*_ in self.calls if method=='POST' and path.startswith('/storage/')]
        self.assertTrue(any('/execution-evidence/'+PID+'/' in path for path in uploads))
        self.assertTrue(any('/project-files/'+PID+'/' in path for path in uploads));self.assert_clean()


    def field(self,label):
        return self.page.locator('.form-group').filter(has=self.page.locator('label',has_text=re.compile('^'+re.escape(label)+'$')))
    def test_admin_records_withholding_tax_with_guide_and_tax_evidence(self):
        self.setup_page();self.capabilities['execution_tax']=True;self.login();self.page.on('dialog',lambda dialog:dialog.accept())
        self.page.get_by_role('button',name='💰 예산관리',exact=True).click()
        self.page.get_by_role('button',name='📝 집행등록',exact=True).click()
        self.field('예산 분류').locator('select').select_option(index=1)
        self.field('예산 항목').locator('select').select_option(index=1)
        self.page.get_by_placeholder('금액 입력',exact=True).fill('182400')
        self.field('결제 방법').locator('select').select_option(label='계좌이체')
        self.page.get_by_placeholder('집행 내용 상세 설명',exact=True).fill('가상 강사비')
        panel=self.page.get_by_role('button',name=re.compile('세금·공제'))
        if panel.get_attribute('aria-expanded')!='true':panel.click()
        expect(self.page.get_by_text('강사비·자문비·인건비처럼',exact=False)).to_be_visible()
        self.field('소득 종류').locator('select').select_option('other')
        self.field('지급총액 (세전)').locator('input').fill('200000')
        self.page.get_by_role('button',name='🧮 자동 계산',exact=True).click()
        expect(self.field('소득세').locator('input')).to_have_value('16,000')
        expect(self.field('지방소득세').locator('input')).to_have_value('1,600')
        expect(self.page.get_by_text('실지급액 182,400원',exact=False)).to_be_visible()
        expect(self.page.get_by_text('집행 금액이 실지급액입니다',exact=False)).to_be_visible()
        expect(self.page.get_by_text('지급액의 8.8%',exact=False)).to_be_visible()
        expect(self.page.get_by_text('📄 원천세 납부영수증 (국세·지방세)',exact=True)).to_be_visible()
        expect(self.page.get_by_role('button',name='❓ 자세한 안내',exact=True)).to_be_visible()
        self.page.get_by_role('button',name='💾 등록하기',exact=True).click()
        row=self.rows['budget_executions'][-1]
        self.assertEqual({k:row[k] for k in ('amount','income_type','gross_amount','income_tax','local_tax','insurance_employee','work_days')},
                         {'amount':182400,'income_type':'other','gross_amount':200000,'income_tax':16000,'local_tax':1600,'insurance_employee':None,'work_days':None})
        self.page.get_by_role('button',name='📋 집행내역',exact=True).click()
        expect(self.page.get_by_text('🧾 기타소득 (일시 강의·자문·원고)',exact=True)).to_be_visible()
        expect(self.page.get_by_text('📄 원천징수이행상황신고서',exact=True)).to_be_visible()
        self.page.get_by_role('button',name='✏️ 수정',exact=True).first.click()
        self.field('소득 종류').locator('select').select_option('')
        self.page.get_by_role('button',name='저장',exact=True).click()
        expect(self.page.get_by_text('수정되었습니다.',exact=True)).to_be_visible()
        self.assertIsNone(row['income_type']);self.assertIsNone(row['income_tax'])
        self.assert_clean()

    def test_local_desktop_opens_dashboard_without_login(self):
        self.setup_page(local=True)
        expect(self.page.get_by_role('button',name='💰 예산관리',exact=True)).to_be_visible(timeout=15000)
        self.assertEqual(self.page.get_by_role('button',name='로그인',exact=True).count(),0)
        self.assertEqual(self.page.get_by_role('button',name='로그아웃',exact=True).count(),0)
        expect(self.page.get_by_text('로컬 · Supabase 연결',exact=True)).to_be_visible()
        self.page.reload()
        expect(self.page.get_by_role('button',name='💰 예산관리',exact=True)).to_be_visible(timeout=15000)
        self.assert_clean()

    def test_local_mobile_opens_without_login(self):
        self.setup_page(width=390,local=True)
        expect(self.page.get_by_role('button',name='💰 예산관리',exact=True)).to_be_visible(timeout=15000)
        self.assertEqual(self.page.get_by_placeholder('아이디를 입력하세요').count(),0)
        self.assert_clean()

    def test_local_profile_has_no_password_form(self):
        self.setup_page(local=True)
        expect(self.page.get_by_text('로컬 · Supabase 연결',exact=True)).to_be_visible(timeout=15000)
        self.page.locator('.user-name').click()
        self.assertEqual(self.page.locator('input[type=password]').count(),0)
        self.assert_clean()

    def test_local_connection_failure_has_retry_without_login(self):
        self.setup_page(local=True,inactive=True)
        expect(self.page.get_by_role('button',name='다시 연결',exact=True)).to_be_visible(timeout=15000)
        self.assertEqual(self.page.get_by_placeholder('아이디를 입력하세요').count(),0)
        self.assert_clean()

    def test_admin_without_project_can_open_project_management(self):
        self.setup_page();self.rows['projects']=[];self.login()
        expect(self.page.get_by_text('배정된 사업이 없습니다',exact=False)).to_be_visible()
        self.page.get_by_role('button',name='⚙️ 관리자',exact=True).click()
        self.page.get_by_role('button',name='📂 프로젝트 관리',exact=True).click()
        expect(self.page.get_by_text('등록된 프로젝트가 없습니다.',exact=True)).to_be_visible()
        self.assert_clean()

    def gallery_rows(self,cover=False):
        gid='50000000-0000-0000-0000-000000000001';aid='60000000-0000-0000-0000-000000000001'
        self.rows['galleries']=[dict(id=gid,project_id=PID,title='가상 사진첩',category='현장사진',created_at='2026-10-07T00:00:00Z',
                                     bucket_id='project-files' if cover else 'attachments',image_path=PID+'/'+gid+'/photo.png' if cover else 'placeholder')]
        self.rows['attachments']=[dict(id=aid,gallery_id=gid,bucket_id='project-files',file_path=PID+'/'+aid+'/photo.png',
                                       original_filename='photo.png',file_type='image/png',file_size=68,created_at='2026-10-07T00:00:00Z')]
        return gid,aid

    def test_gallery_zip_downloads_private_photos(self):
        self.setup_page(extra_init="window.__zipped=[];window.JSZip=class{file(path){window.__zipped.push(path)}async generateAsync(){return new Blob(['zip'])}};")
        self.gallery_rows();self.login();dialogs=[]
        self.page.on('dialog',lambda dialog:(dialogs.append(dialog.message),dialog.accept()))
        self.page.get_by_role('button',name='📸 갤러리',exact=True).click()
        self.page.get_by_role('button',name='📦 전체 다운로드',exact=True).click()
        expect(self.page.get_by_role('button',name='📦 전체 다운로드',exact=True)).to_be_enabled()
        self.assertEqual(dialogs,[])
        zipped=self.page.evaluate('window.__zipped')
        self.assertEqual(len(zipped),1);self.assertTrue(zipped[0].endswith('photo.png'))
        self.assert_clean()

    def removed_objects(self):
        return [(path,json.loads(body)['prefixes']) for path,method,body,_ in self.calls if path.startswith('/storage/') and method=='DELETE']

    def test_deleting_cover_attachment_or_gallery_removes_separate_cover(self):
        self.setup_page();gid,aid=self.gallery_rows(cover=True);self.login();dialogs=[]
        self.page.on('dialog',lambda dialog:(dialogs.append(dialog.message),dialog.accept()))
        self.page.get_by_role('button',name='📸 갤러리',exact=True).click()
        self.page.get_by_text('가상 사진첩',exact=True).first.click()
        self.page.get_by_role('button',name='✏️ 수정',exact=True).click()
        self.page.get_by_alt_text('photo.png').locator('xpath=..').get_by_role('button',name='×').click()
        expect(self.page.get_by_text('📎 기존 첨부파일',exact=False)).to_have_count(0)
        cover=PID+'/'+gid+'/photo.png'
        self.assertIn(('/storage/v1/object/project-files',[PID+'/'+aid+'/photo.png']),self.removed_objects())
        self.assertIn(('/storage/v1/object/project-files',[cover]),self.removed_objects())
        self.assertEqual(self.rows['galleries'][0]['image_path'],'placeholder')
        # A gallery deleted with its separate cover copy leaves no private photo behind.
        self.calls.clear();self.rows['galleries'][0].update(image_path=cover,bucket_id='project-files')
        self.page.get_by_role('button',name='📸 갤러리',exact=True).click()
        self.page.get_by_text('가상 사진첩',exact=True).first.click()
        self.page.get_by_role('button',name='🗑️ 삭제',exact=True).click()
        for _ in range(50):
            if '갤러리 항목이 삭제되었습니다.' in dialogs:break
            self.page.wait_for_timeout(100)
        self.assertIn('갤러리 항목이 삭제되었습니다.',dialogs)
        self.assertIn(('/storage/v1/object/project-files',[cover]),self.removed_objects())
        self.assert_clean()

    def test_failed_comment_save_keeps_the_draft(self):
        self.setup_page();self.gallery_rows();self.fail_writes.add('comments');self.expected_status.add('403');self.login();dialogs=[]
        self.page.on('dialog',lambda dialog:(dialogs.append(dialog.message),dialog.accept()))
        self.page.get_by_role('button',name='📸 갤러리',exact=True).click()
        self.page.get_by_text('가상 사진첩',exact=True).first.click()
        box=self.page.get_by_placeholder('댓글을 입력하세요...')
        box.fill('저장 안 될 댓글')
        self.page.get_by_role('button',name='등록',exact=True).click()
        for _ in range(50):
            if dialogs:break
            self.page.wait_for_timeout(100)
        self.assertEqual(dialogs,['댓글을 저장하지 못했습니다. 입력한 내용은 그대로 두었습니다.'])
        expect(box).to_have_value('저장 안 될 댓글')
        self.assert_clean()

if __name__=='__main__':unittest.main()
