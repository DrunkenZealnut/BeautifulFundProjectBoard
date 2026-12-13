# 인증·권한 보호 전환

현재 문서는 구현 중인 적용 절차다. 이 문서만으로 운영 DB가 보호된 것은 아니다.

## 읽기 전용 사전 점검

`python3 scripts/security_inventory.py`는 DB 연결을 숨김 입력 또는 `BF_DATABASE_URL` 환경에서 받는다. psql이 필요하다. 스키마·열·정책·권한·버킷만 수집하며 사용자 행·비밀번호·직인은 조회하지 않는다. `validation_errors`가 있으면 적용을 중단하고 실제 구조를 먼저 대조한다.

`legacy_candidates`는 같은 이름과 기본 구조를 갖는 옛 앱 테이블의 후보 목록이다. 다른 앱 소유인지 확인한 승인 목록 없이는 public 스키마를 변경하지 않는다.

## 가상 데이터 검증

`python3 scripts/security_db.py reset`은 운영 연결을 복사하지 않는 별도 임시 폴더와 `bf-security-audit` 프로젝트를 사용한다. Docker와 Supabase CLI가 필요하다. 로컬 포트 56320–56329를 비워 둔다. 초기화는 이 테스트 DB의 가상 데이터만 지운다. 계획의 55322 포트가 다른 프로젝트에서 사용 중이어서 별도 포트를 선택했다.

`python3 scripts/security_db.py test`는 새 migration을 로컬에 적용하고 pgTAP을 실행한다. `stop`은 이 로컬 프로젝트만 종료한다. 운영 DB URL·서비스 키를 테스트 환경에 입력하지 않는다.

## 적용 전 확인

- DB와 증빙의 복구 가능한 백업과 관리자 Auth 연결 성공을 확인한다.
- 미귀속 프로젝트·불명확한 댓글/첨부 구조는 추정하지 않고 검토 목록으로 남긴다.
- 새 앱/API/정책은 함께 전환한다. 정책만 적용하면 기존 해시 로그인 앱은 접근하지 못한다.
- 장애 복구는 새 인증 체계의 관리자 연결과 배포 복구로 한다. 공개 허용 정책을 복원하지 않는다.

## 기존 계정 연결

`202610070001_auth_prepare.sql`은 확인된 bf 구조에 적용하는 추가 migration이다. 기존 사용자·집행 ID를 바꾸거나 프로젝트를 추정 배정하지 않는다. 새 테이블은 서비스 역할 외 접근이 차단된다.

서버 환경의 `VITE_SUPABASE_URL`을 확인하고 `python3 scripts/bootstrap_auth.py USER_UUID --dry-run`으로 연결 여부부터 확인한다. 서비스 키는 환경 또는 숨김 입력으로 전달한다. 실제 연결은 `--dry-run`을 빼고 현재 운영 비밀번호 또는 새 비밀번호를 두 번 숨김 입력한다. 비밀번호를 명령줄에 넣지 않는다. 새 인증 정책은 최소 8자이며 기존 기본 비밀번호를 사용할 수 없다.

Auth 생성 후 업무 사용자 연결에 실패하면 새로 만든 Auth 계정만 정리한다. 이 정리도 실패한 작업은 `bf.account_operations`의 `needs_recovery`에 남는다. `python3 scripts/bootstrap_auth.py --recover OPERATION_UUID`로 연결이 이미 완료됐으면 유지하고, 완료되지 않았다면 새 계정만 정리한다. 같은 복구를 반복할 수 있다. 기존 Auth 계정은 연결 재시도 때문에 삭제하지 않는다.

모든 운영 계정의 실제 로그인 검증 전에는 기존 password_hash를 비우지 않는다. 파일 전환과 최종 권한 검증은 해당 구현 결과에 맞춰 추가한다.

## 인증 API 환경

서버에 `VITE_SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `AUTH_RATE_LIMIT_SECRET`을 설정한다. 마지막 값은 최소 32자의 독립적인 무작위 비밀이며 브라우저에 전달하지 않는다. `ALLOWED_ORIGINS`는 허용할 웹 origin의 쉼표 구분 목록이다. CORS와 별도로 업무 요청의 토큰·역할을 검사한다.

아이디당 15분 구간 10회, 출처당 30회까지 비밀번호 시도를 허용한다. 존재하지 않는 계정도 계산한다. 계정·출처는 서버 HMAC만 저장하며 비밀번호는 기록하지 않는다. Vercel의 [요청 출처 헤더](https://vercel.com/docs/headers/request-headers)를 배포 환경에서만 사용한다.

`/api/auth`는 로그인·본인 일반 프로필·현재 비밀번호 재인증 후 비밀번호 변경을 제공한다. `/api/admin-users`는 활성 관리자의 생성·수정·비활성·복구·비밀번호 변경만 허용한다. 비밀번호 변경은 일반 정보 수정과 별도 요청이다. 이메일 변경은 Auth와 DB 연결을 유지하고 DB 응답이 불확실하면 DB의 실제 이메일을 다시 읽어 복구한다. 마지막 활성 관리자는 비활성화하거나 강등할 수 없다.

## DB 권한 전환

`202610070002_access_enforce.sql`은 기존 공개 정책을 제거하고 활성 Auth 연결·프로젝트 배정을 기준으로 보호한다. 관리자의 원본 사용자 조회도 비밀번호 해시·Auth 연결 열은 포함하지 않는다. 사용자 변경은 서버 계정 API로 처리한다. 열람자는 직접 집행 조회가 0행이며 `execution_summaries`로 배정 사업의 날짜·예산항목·금액·상태만 조회한다. 기관 직인·수급자 원문은 전달하지 않는다.

일정·게시물·갤러리·학교·뉴스레터의 과거 project_id는 임의로 채우지 않았다. 배정 작업 전에는 관리자만 미귀속 자료를 확인한다. 학교의 담당교사 연락처·메모는 열람자 원본 조회에 포함되지 않으며 학교 디렉터리는 학교의 공개 정보만 제공한다. 뉴스레터 초안은 관리자·직원만 조회한다.

옛 public 복제 테이블은 `security_inventory.py`의 후보와 실제 소유를 대조한 뒤, 같은 SQL 세션에서 `SET bf.security_legacy_tables='["public.users", "public.budget_executions"]';`처럼 검토한 목록을 설정하고 migration을 실행한다. 이 예시의 목록을 확인 없이 그대로 쓰지 않는다. 목록 밖의 다른 앱 테이블은 수정하지 않는다. 기본 목록은 비어 있으므로 운영 완료 검증에서 잔여 공개 복제가 없는지 반드시 확인한다.

## 증빙 파일 전환

`202610070003_storage_protect.sql`은 혼합된 기존 attachments 버킷의 공개 플래그를 바꾸지 않는다. 같은 Supabase 프로젝트를 쓰는 다른 앱이 이 버킷의 최상위 월 폴더(`YYYY-MM/파일`) 원본을 공개 URL로 외부에 알렸고, 버킷을 비공개로 바꾸면 그 링크가 모두 깨지기 때문이다. 대신 RLS(목록·인증 다운로드·서명 URL 발급·쓰기)를 명령별 RESTRICTIVE 정책(`bf_storage_guard_select/insert/update/delete`)으로 막는다. 누구나 읽을 수 있는 것은 그 월 폴더 원본뿐이고(읽기 전용, RLS로는 누구도 쓰거나 지울 수 없다), 기존 BFPB 키는 사업·자료 소유를 보장하지 않아 전환 전에는 관리자만 등록된 파일을 읽는다. 다른 앱의 storage 정책 정의는 고치지 않는다. **공개 URL 다운로드는 RLS를 거치지 않으므로** attachments에 남은 BFPB 파일(`board/`·`gallery/`·`execution/`)은 정확한 주소를 아는 사람에게 계속 열린다. 아래 비공개 파일 전환(copy → switch → cleanup)으로 옮겨야 비로그인 읽기가 막힌다. 0003의 이전 판(버킷 비공개 전환과 모든 storage 정책에 조건을 덧붙이는 루프)을 적용한 DB가 있으면 이 판을 다시 적용해도 되돌아가지 않는다. 적용 전에 `SELECT public FROM storage.buckets WHERE id='attachments'`가 true인지, 다른 앱 정책의 조건에 `NOT (bucket_id = ANY`가 없는지 확인하고, 있으면 백업의 정책 정의로 먼저 복원한다. 전환 기간을 공지하고 사업 귀속을 먼저 검토한다. 새 증빙은 `execution-evidence`, 일반 사업 첨부는 `project-files`, 직인은 `organization-private`에 보관한다. 공개 사진은 별도 `newsletter-assets`만 사용한다. 다른 앱 버킷의 정책은 유지한다.

`python3 scripts/migrate_evidence.py --manifest /보호된경로/evidence.json`은 기본적으로 계획만 만든다. 서비스 키는 숨김 입력 또는 서버 환경으로 받는다. manifest는 0600으로 저장되며 서버 URL, 원본·대상 경로, 레코드 ID, 바이트·해시와 상태를 담는다. 계획을 확인한 뒤 같은 명령의 첫 인자로 `copy`, `switch`, `cleanup`을 차례로 지정한다. 각 단계는 중단 후 반복할 수 있다. 검증된 복사본과 현재 원본의 해시가 일치해야 참조를 변경하고, 다른 자료나 뉴스레터 스냅샷이 원본을 참조하면 삭제하지 않는다. `blocked` 또는 `reason`이 남은 항목은 검토 대상으로 취급한다.

공개 사진 승인은 plan 단계의 `--approved-assets 승인목록.json`으로 명시한다. JSON 배열의 항목은 `gallery_id`, `reference_column`(image_path 또는 thumbnail_path), `sha256`, `approved_by`를 포함한다. 실제 공개 플래그가 켜진 일반 사진과 활성 관리자만 인정한다. 영수증·집행 연결 사진·직인·미귀속 자료는 공개할 수 없다. 승인 후 사진 바이트나 귀속이 바뀌면 전환을 차단한다. 기존 뉴스레터의 공개 URL은 승인 사진으로 교체하는 별도 검토가 필요하며, 참조가 남은 원본은 삭제하지 않는다.

로컬 실제 Storage 검증: `python3 tests/security/local_storage_smoke.py`는 56321의 분리된 가상 DB에만 쓰며 복사·익명 거부·직원 다운로드·해시 일치·정리·재개를 확인하고 생성 자료를 제거한다. 운영 환경에서는 이 명령을 사용하지 않는다.

## 운영 적용 순서와 완료 기준

운영 DB·Storage·Vercel에는 이 작업에서 변경을 적용하지 않았다. 담당 운영자가 아래 목록과 백업을 확인하고 유지보수 시간을 정한 뒤 실행한다. 기존 root SQL은 `public`용 이력이 섞여 있으므로 일괄 재실행하지 않는다.

1. `security_inventory.py` 결과의 bf 열·댓글 구조·모든 공개 복제 후보·함수 권한·버킷을 대조한다. 다른 앱 소유를 확인한다. DB와 파일을 복구 가능한 별도 위치에 백업한다.
2. 아래 로컬 검증을 통과시킨다. 운영 자격증명을 가상 테스트 환경에 넣지 않는다.
3. `202610070001_auth_prepare.sql`을 적용하고 기존 업무 UUID를 유지해 계정을 Auth에 연결한다. 계정 연결 전에 `202611290008_account_change_guard.sql`(마지막 관리자 보호를 저장할 값과 Auth 연결 여부로 검사)도 적용한다. 관리자 실제 로그인과 활성 프로필 조회를 새 API 환경에서 확인한다. `account_operations`의 복구 필요 건을 처리한다.
4. 직원·열람자·참여자의 `project_members` 배정을 검토한다. NULL project_id는 실제 자료를 확인하여 배정하며 추정하지 않는다. 파일 이관 목록과 공개 사진의 해시·승인자를 검토한다. 공유된 재정 증빙은 공개 사진으로 승인하지 않는다.
5. 유지보수 구간에 승인한 public 복제 목록을 같은 SQL 세션에 설정하고 `202610070002_access_enforce.sql`, `202610070003_storage_protect.sql`, `202610070004_admin_inspect.sql`, `202610070005_project_members.sql` 순서로 적용한다. 새 앱과 보호된 API를 함께 배포한다. 로컬 CLI에서는 과거 번호 migration 적용에 `--include-all`을 사용한다. 운영은 실제 migration 이력과 대조하여 중복 적용을 피한다.
6. 비공개 파일의 plan → copy → switch → cleanup을 진행한다. 각 단계의 blocked 항목은 보류한다. 이전 뉴스레터와 외부 공개 자료의 링크를 승인 사진으로 바꾸고, 참조가 남은 원본은 삭제하지 않는다. 일반 다운로드는 인증된 요청을 사용하며 공개 URL 또는 장기간 서명 URL로 우회하지 않는다.
7. 배정 사업과 타 사업, 익명·관리자·직원·열람자·참여자·비활성 계정의 DB/API/Storage를 검증한다. 새 배포에서 인증되지 않은 API가 401, 권한 없는 역할이 403인지 확인한다. 서비스 키는 브라우저 소스·네트워크에 없어야 한다. 미실행 항목이 있으면 운영 전환 완료로 판정하지 않는다.
8. 모든 운영 계정의 실제 로그인과 기존 업무 UUID 연결을 확인한 후에만 연결된 계정의 옛 `password_hash`를 비운다. 실패 계정의 해시는 유지하고 계정 복구를 먼저 한다. 일괄 삭제 SQL을 추정해서 실행하지 않는다.

장애 시 유지보수 상태를 유지하고 관리자 Auth 연결·새 배포·이관 manifest를 복구한다. 공개 정책 복원 또는 공용 기본 관리자 생성으로 복구하지 않는다. 복사 검증 실패 시 원본과 참조를 유지한다.

## 권한 검증 도구

`python3 scripts/verify_access.py --url https://대상.supabase.co --api-url https://격리된미리보기.example --own 배정사업UUID --foreign 타사업UUID --evidence-bucket execution-evidence --evidence-path 사업UUID/자료UUID/파일명 --foreign-evidence-bucket execution-evidence --foreign-evidence-path 타사업UUID/자료UUID/파일명`은 기본적으로 읽기 요청만 한다. 타 사업 증빙 경로를 주지 않으면 직원의 타 사업 증빙 거부 검사는 `not_run`으로 남는다. 키와 각 역할의 유효한 access token을 숨김 입력한다. 계정 비밀번호와 키를 명령줄에 넣지 않는다. 실제 로그인으로 받은 토큰을 사용한다. 만료 토큰의 거부만으로 전체 계정 권한이 검증됐다고 판단하지 않는다.

선택적으로 `--session-file /보호된경로/sessions.json`에 0600 권한의 JSON 객체를 전달할 수 있다. 키는 anonymous/admin/staff/viewer/participant/inactive이며 값은 `access_token`, `api_key`다. 이 파일과 파일 이관 manifest는 배포·저장소·스크린샷에 포함하지 않는다. 결과에는 검사명과 pass/fail/not_run만 나온다. 200 응답의 민감 행·열도 실패로 판정한다. 배정 사업/타 사업에는 비교 가능한 가상 또는 승인된 기존 집행이 있어야 한다.

브라우저와 잔여 public 복제 소유 검사는 HTTP 도구가 자동 증명하지 않는다. CLI는 해당 검사를 `not_run`으로 유지한다. 별도 검증 기록과 함께 최종 적용 체크리스트를 완성한다. `--local-write-checks`는 정확히 `http://127.0.0.1:56321`에서만 별도 가상 pgTAP 검사를 실행하며 원격 호스트에서는 요청 전에 거부한다.

## 배포 패키지와 환경 점검

`vercel.json`에 auth/admin-users를 포함한 7개 함수가 지정되어 있다. 공통 `_auth.py`, `_account.py`, `_supabase.py`와 `_hwpxskill_scripts/`는 HTTP 함수로 노출하지 않고 패키지 의존 파일로 포함한다. 기존 HWPX 템플릿 세 디렉터리와 도구의 파일 경로를 유지한다. Python 런타임과 파일 포함 규칙은 [Vercel Python 문서](https://vercel.com/docs/functions/runtimes/python)를 기준으로 실제 preview 산출물을 확인한다. 로컬 테스트의 파일 존재/handler import 검사는 배포 성공을 대신하지 않는다.

`.vercelignore`는 `.env*`, 테스트·scratch, 로컬 venv를 제외한다. 업로드할 작업 경로에 별도 비밀 manifest나 운영 데이터가 없는지 확인한다. `VITE_SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `AUTH_RATE_LIMIT_SECRET`, `ALLOWED_ORIGINS`를 서버 환경에 설정한다. AI 재작성에는 `ANTHROPIC_API_KEY`, NEIS에는 `NEIS_API_KEY`가 필요하다. 과거 저장소에 포함된 NEIS 기본 키는 폐기·교체한 뒤 사용한다. 프런트엔드의 공개 키는 서비스 키와 구분한다.

`python -m http.server`는 정적 화면만 제공한다. 인증 API까지 확인하려면 격리된 환경의 `vercel dev` 또는 preview를 사용한다. localhost에서 운영 API로 자동 연결하지 않는다. 현재 작업 폴더는 Vercel 프로젝트 설정이 없어 `vercel build --non-interactive`가 project_settings_required로 중단됐다. 프로젝트 연결·운영 환경 다운로드·배포는 실행하지 않았다. **실제 preview import/환경/인증 검사는 미실행**이다.

## 로컬 검증 명령

```bash
python3 -m unittest discover -s tests/security -p 'test_*.py' -v
node --test tests/security/*.test.cjs
python3 scripts/security_db.py test
python3 tests/security/local_storage_smoke.py
python3 scripts/prepare_browser_assets.py
content/.venv/bin/python -m unittest discover -s tests/browser -p test_auth.py -v
python3 scripts/check_manual.py --selftest
python3 scripts/check_manual.py
content/.venv/bin/python content/tools/promo.py selftest
```

브라우저 검사는 가상 데이터와 localhost로 제한하고 데스크톱·휴대폰을 확인한다. 호스트 Python에 lxml이 없으면 HWPX 생성 검사는 lxml이 설치된 별도 가상 환경을 사용한다. 운영 성공으로 확대 해석하지 않는다. 인증 갱신·현재 역할 확인은 고정 24시간 localStorage 로그인과 다르며, 계정 비활성화가 이미 내려받은 파일을 회수하지는 못한다.

2단계 재정 원천·승인 원자성·정산 대사와 3단계 문서/홍보 출력물 품질 개선은 별도 작업이다. 이번 1단계로 전체 감사 지적이 모두 해결됐다고 주장하지 않는다.

## 최종 검토에서 보완한 사용 흐름

관리자 사용자 목록의 「사업 배정」에서 사업을 명시적으로 선택한 뒤 「사업 배정 저장」을 누른다. 신규 비관리자 계정 생성 후에는 이 창이 열리며, 배정을 마치기 전에는 사업을 볼 수 없다. 모두 해제하여 저장하면 기존 토큰의 다음 DB 요청부터 배정 접근을 회수한다. `202610070005_project_members.sql`의 서비스 전용 함수는 존재하는 사업만 원자적으로 교체한다. 일반 브라우저는 이 함수에 직접 쓰기 요청을 할 수 없다.

Auth 계정 생성 결과가 불명확하면 needs_recovery를 유지한다. 복구는 작업 metadata를 조회하여 실제로 생성된 계정을 확인한 뒤 진행한다. 업무 사용자 UUID를 추정 변경하거나 완료로 오기록하지 않는다.

파일 재시도 정보에는 최초 파일의 SHA-256·이름·크기·종류를 현재 세션에 보존한다. 다른 파일은 재시도로 올릴 수 없다. 새 갤러리의 대표 이미지는 갤러리 UUID 경로에 따로 등록하고, 원본 첨부는 비공개로 유지한다. 명시적으로 승인된 경우에만 대표 이미지를 공개 자산으로 복사한다. 대표 이미지와 원본 첨부를 함께 보존하므로 저장 용량이 추가로 필요하다.

.vercelignore는 회계 원본(account/), 사업 원본(data/), 생성물(content/out/), 원본 사진·추출 자료·미검수 샘플도 제외한다. 제외 검사는 무해한 가상 경로로 수행하며 [Vercel의 업로드 제외 규칙](https://vercel.com/docs/deployments/vercel-ignore)을 따른다. 파일 이관의 쓰기 단계는 version=1과 동일한 server_url이 없는 manifest를 거부한다.
