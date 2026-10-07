# 인증·권한·증빙 보호 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 기존 사용자·집행·증빙 ID를 유지하면서 비로그인 접근, 열람자의 변경, 개인정보·증빙 원본 노출을 서버와 DB에서 차단한다.

**Architecture:** Supabase Auth 세션을 기존 정적 React 앱에 연결한다. DB는 활성 사용자와 프로젝트 배정을 매 요청 확인하고, Python API는 공통 토큰 검증을 사용한다. 계정과 공개 파일은 검증 가능한 준비·전환 도구로 이관한다.

**Tech Stack:** React 18/CDN, Supabase Auth/PostgreSQL/RLS/Storage, Vercel Python, Python unittest, Node 내장 test, 로컬 Supabase/pgTAP, 기존 Playwright 환경.

**Spec:** `docs/superpowers/specs/2026-10-07-audit-remediation-design.md` §4, §9–12. 재정 트랜잭션·편성·보고서 원천은 2단계, 문서·홍보 출력 품질은 3단계의 별도 계획으로 진행한다.

## Global Constraints

- `bf.users.id`는 유지하고 `auth_user_id`를 추가해 `auth.users.id`와 연결한다.
- 기존 `bf_user_session`을 인증 근거로 쓰지 않는다.
- 로그인 전 업무 데이터를 미리 불러오지 않는다.
- 계정 비활성화·역할 변경은 다음 데이터 요청부터 적용한다.
- 열람자는 재정 원본 테이블을 직접 읽는 정책을 갖지 않는다.
- 댓글과 첨부는 부모 자료의 접근권한을 따른다.
- 비밀번호·서비스 키를 명령줄 인자나 로그에 출력하지 않는다.
- 테스트는 가상 데이터와 격리한 테스트 환경에서 수행한다.
- 데이터베이스 보호를 되돌려 공개 접근을 다시 허용하는 방식으로 복구하지 않는다.
- 현재 작업 트리의 사용자 수정은 보존한다. React 훅은 루트 또는 모듈 수준 컴포넌트에서만 사용한다. 과거 HTML 프로토타입은 수정하지 않는다.

## Review Focus

1. 과거 `localStorage.role=admin` 또는 만료 세션으로 접속: 업무 요청을 시작하지 않음 → Task 7 브라우저 테스트.
2. 로그인 직후 관리자 비활성화·viewer 변경: 기존 토큰의 다음 요청도 거부하거나 축소된 범위만 반환 → Task 4/5 통합 테스트.
3. 미귀속·다른 프로젝트 자료와 여러 부모를 가진 첨부: 권한을 추측해 노출하지 않음 → Task 4/6 DB 테스트.
4. Auth 계정 생성 후 앱 연결 실패: 기존 사용자 ID 보존, 고아 계정 정리 또는 명시적 복구 기록 → Task 2/3 실패 주입 테스트.
5. 파일 복사·참조 변경 도중 중단: 재실행해 중복·누락 없이 이어가며 검증 전 원본 삭제 금지 → Task 6 실패 주입 테스트.

---

## 파일 경계와 공통 인터페이스

새 코드는 기능별로 분리하고 `index.html`은 연결·기존 UI 수정에 집중한다.

| 파일 | 책임 |
|---|---|
| `supabase/migrations/202610070001_auth_prepare.sql` | 사용자 연결, 프로젝트 배정, 자료 귀속, 로그인 제한·계정 복구 상태 준비 |
| `supabase/migrations/202610070002_access_enforce.sql` | 앱 테이블 권한, 공개 정책 제거, 안전한 프로필·디렉터리·요약 함수 |
| `supabase/migrations/202610070003_storage_protect.sql` | 비공개 버킷·파일 정책 |
| `scripts/security_inventory.py`, `scripts/security_db.py`, `scripts/bootstrap_auth.py` | 읽기 전용 점검, 격리 테스트 DB, 안전한 기존 계정 연결 |
| `scripts/migrate_evidence.py` | 파일 전환의 검증·재개·정리 |
| `api/_supabase.py`, `api/_auth.py`, `api/_account.py` | 서버 통신, 요청자 인증, Auth/업무 계정 정합성 |
| `api/auth.py`, `api/admin-users.py` | 로그인·본인 프로필, 관리자 계정 관리 |
| `assets/js/auth-client.js`, `assets/js/access.js` | 세션 수명, API 호출, 역할별 UI·조회 경로 |
| `tests/security/`, `tests/browser/test_auth.py`, `supabase/tests/` | 단위·DB·브라우저 권한 검증 |
| `docs/security/auth-rollout.md` | 적용 전제·검증 명령·복구 절차 |

공통 자료형을 처음 정의하는 Task 2/3에서 이후 작업이 그대로 사용한다.

- `Principal(user_id: str, auth_user_id: str, role: str)`; ID는 UUID 문자열, role은 `admin|staff|participant|viewer`.
- `Profile = {id, username, name, email, role, phone, organization, position}`; 해시·Auth 연결·활성 상태는 브라우저에 반환하지 않는다.
- `Session = {access_token, refresh_token, expires_in, token_type, user}`: Supabase Auth의 세션 응답 필드. 클라이언트 `setSession`에는 두 토큰만 전달한다.
- 오류 JSON: `{error: {code, message}}`. 인증 실패 `401/AUTH_REQUIRED`, 권한 부족 `403/FORBIDDEN`, 로그인 실패 `401/LOGIN_FAILED`, 제한 `429/LOGIN_RATE_LIMITED`, 서비스 장애 `503/SERVICE_UNAVAILABLE`.
- 로그인 실패 문구: `아이디 또는 비밀번호를 확인해 주세요.` 계정 존재 여부를 드러내지 않는다.
- 모든 변경 커밋은 해당 Task 파일만 포함한다. 이미 수정된 `CLAUDE.md` 등은 해당 작업에서 만든 hunk만 별도로 검토한다.

## Task 1: 실제 구조 점검과 재현 가능한 테스트 DB

**Files:** Create `scripts/security_inventory.py`, `scripts/security_db.py`, `tests/security/supabase/config.toml`, `tests/security/fixtures/bf_baseline.sql`, `tests/security/test_inventory.py`, `docs/security/auth-rollout.md`.

**Interfaces:** Produces `DbConnection.query(sql: str) -> list[dict]`, `inventory(connection: DbConnection) -> dict` (schema/table/column/policy/grant/function/bucket metadata만), `validate_inventory(report: dict) -> list[str]` (차이·중단 사유). `DbConnection`은 DB 연결 문자열을 환경 또는 숨김 입력으로 받고 SQL을 stdin으로 PostgreSQL CLI에 전달한다. 행 내용·비밀번호 해시·키는 보고서에 없다. 테스트 도구의 CLI는 `python3 scripts/security_db.py reset|test|stop`이다. `test`는 새 migration/test 파일을 격리 폴더에 동기화하고 `supabase migration up --local` 후 `supabase test db`를 실행한다. 테스트는 트랜잭션 롤백으로 서로 격리한다.

- [ ] **Step 1: 실패 테스트 작성.** 알려진 `bf` 구조, 과거 `public` 복제, 모르는 추가 테이블, 댓글의 두 스키마 변형을 fixture로 정의한다. `assert 'public.users' in report['legacy_candidates']`; `assert 'public.other_app' not in report['legacy_candidates']`; 누락된 `bf.users.id`에서 `assert validate_inventory(report)`; 직인·해시·키 값이 출력에 없음을 검사한다.
- [ ] **Step 2: 실패 확인.** `python3 -m unittest discover -s tests/security -p test_inventory.py -v` → 새 모듈 부재로 FAIL.
- [ ] **Step 3: 점검기와 로컬 baseline 구현.** 알려진 앱 테이블만 목록화하고 FK·댓글·첨부 변형을 기록한다. baseline은 가상 계정/두 프로젝트/대표 집행·증빙을 사용하며 과거 SQL의 실제 열을 `bf`로 재현한다. `security_db.py`는 권한 0700의 임시 작업 폴더에 테스트 config와 baseline을 최초 migration으로 복사한 뒤 기능 migration/pgTAP을 복사한다. project_id는 `bf-security-audit`, 로컬 포트는 55321–55329를 사용한다. Supabase 명령은 그 폴더에서 `--local`로만 실행하고 `.temp` 운영 연결·환경의 운영 DB URL은 읽지 않는다. 예상하지 않은 구조는 자동 변경 대신 중단한다. 로컬 테스트 설정은 [Supabase CLI 설정](https://supabase.com/docs/guides/local-development/cli/config)을 기준으로 한다.
- [ ] **Step 4: 검증.** 단위 테스트 PASS; `python3 scripts/security_db.py reset`은 격리 폴더에서 start/reset을 수행하고 PASS. Docker 실행 불가면 단위 검증만 표시하고 DB 검증 완료라고 주장하지 않는다. 원격 점검은 psql 설치 여부를 확인하며 미설치 시 안전한 설치 안내를 출력한다.
- [ ] **Step 5: 해당 파일만 커밋.** `test: add isolated schema inventory and security fixtures`.

## Task 2: 사용자 ID를 유지하는 Auth 준비·복구

**Files:** Create `supabase/migrations/202610070001_auth_prepare.sql`, `api/_supabase.py`, `api/_account.py`, `scripts/bootstrap_auth.py`, `tests/security/test_accounts.py`, `supabase/tests/auth_prepare.test.sql`; Modify rollout guide.

**Interfaces:** Produces `SupabaseServer(url: str, service_key: str)`의 `request(method: str, path: str, *, body: dict | None = None, schema: str | None = None, bearer: str | None = None) -> dict | list`; `AccountService(server: SupabaseServer)`의 `link_existing(user_id: str, password: str) -> Profile`, `create(fields: dict, password: str) -> Profile`, `recover(operation_id: str) -> dict`. HTTP timeout은 15초, 설정은 `VITE_SUPABASE_URL`과 `SUPABASE_SERVICE_ROLE_KEY`다. `bf.account_operations`는 서비스 전용 재개 기록이며 비밀을 저장하지 않는다.

- [ ] **Step 1: 실패 테스트 작성.** `assert linked['id'] == existing_user_id`; 이미 연결된 사용자의 재실행에서 Auth 생성이 0회; Auth 성공 뒤 연결 실패에서 새 Auth 계정을 삭제함; 삭제도 실패하면 `assert operation['state'] == 'needs_recovery'`; 기존 Auth 계정은 보상 삭제하지 않는다. 중복 이메일·잘못된 UUID·빈 비밀번호 입력은 변경 전에 거부한다.
- [ ] **Step 2: 실패 확인.** `python3 -m unittest discover -s tests/security -p test_accounts.py -v` → FAIL.
- [ ] **Step 3: 준비 migration·서비스·CLI 구현.** `auth_user_id` unique FK, `project_members(project_id,user_id)` unique, 일정/게시물/갤러리/뉴스레터/학교에 nullable `project_id`, 문서/첨부에 `bucket_id` 추가. 기존 행은 추정 귀속하지 않는다. Auth 계정은 생성 전 검증하고 작업 상태를 기록해 복구한다. 비밀번호는 getpass, 키는 환경/숨김 입력, 기존 기본 비밀번호는 거부한다. `--dry-run`은 데이터 변경 없이 연결 계획만 출력한다.
- [ ] **Step 4: 검증.** 단위 PASS; `python3 scripts/security_db.py reset` 후 `python3 scripts/security_db.py test` → FK/ID 유지·중복 연결 거부 pgTAP PASS. Auth 통신 성공/실패는 로컬 Auth 또는 주입한 HTTP 응답으로 검증한다.
- [ ] **Step 5: 해당 파일만 커밋.** `feat: prepare recoverable Supabase Auth account linking`.

## Task 3: 실제 토큰 검증·로그인·관리자 계정 API

**Files:** Create `api/_auth.py`, `api/auth.py`, `api/admin-users.py`, `tests/security/test_auth_api.py`; Modify `_account.py`, 준비 migration.

**Interfaces:** Consumes Task 2 서버·계정 서비스. Produces `authenticate(headers: Mapping[str,str], server: SupabaseServer) -> Principal`; `require_role(principal: Principal, roles: set[str]) -> None`; `login(username: str, password: str, source: str, server: SupabaseServer) -> {session: Session, profile: Profile}`; `update_self(principal: Principal, fields: dict, server: SupabaseServer) -> Profile`; `manage_user(principal: Principal, action: str, fields: dict, accounts: AccountService) -> Profile`.

- [ ] **Step 1: 실패 테스트 작성.** 위조 토큰에서 `assert response.status == 401`; Auth가 토큰을 인정해도 앱 연결 없음/비활성에서 401; viewer 관리자 작업에서 403; profile의 `role/auth_user_id/is_active/password_hash` 제출에서 400. 존재하지 않는 아이디와 잘못된 비밀번호의 본문 동일. 계정 연결 실패·비밀번호 변경 후 앱 정보 변경 실패가 성공으로 반환되지 않음을 검사한다.
- [ ] **Step 2: 실패 확인.** `python3 -m unittest discover -s tests/security -p test_auth_api.py -v` → FAIL.
- [ ] **Step 3: API 구현.** `/auth/v1/user` 검증 후 `bf.users`의 현재 연결·역할·활성 상태를 읽는다. POST `/api/auth`의 `action=login|profile|password`; POST `/api/admin-users`의 `action=create|update|disable|restore|password`를 고정한다. 프로필 입력 허용 필드는 name/phone/organization/position; Auth 이메일 변경은 관리자 서비스에서만 처리한다. 요청은 8KiB, 아이디는 trim한 1–50자, 비밀번호는 최대 1024바이트로 제한한다. 새 비밀번호의 최소 길이는 8자이며 로컬·운영 Auth 설정도 일치시킨다. 입력이 없는 필드와 비워 달라는 필드를 구분한다.
- [ ] **Step 4: 로그인 제한 구현.** DB 원자적 카운터로 정규화 아이디당 15분 10회, 요청 출처당 15분 30회까지 비밀번호 시도를 허용한다. 11/31번째는 429. 없는 아이디에도 적용하며 키는 서버 HMAC(`AUTH_RATE_LIMIT_SECRET`)으로 해시한다. 전달 헤더는 Vercel 배포에서만 신뢰하고 로컬은 연결 IP를 사용한다. service 전용 함수 `bf.consume_login_attempt(identifier_hash text, source_hash text) returns boolean`; 보관 만료 24시간, 서버 UTC 기준. service 전용 `bf.apply_account_change(user_uuid uuid, fields jsonb) returns jsonb`가 잠금 후 관리자 수를 검사해 최종 활성 관리자 비활성·강등을 거부한다. `_account.py`에서 role/is_active 변경은 이 함수로만 처리한다.
- [ ] **Step 5: 검증.** 단위 PASS; `python3 scripts/security_db.py test` → 동시 제한·만료 뒤 재시도·마지막 관리자 보호 PASS. HTTP 장애는 503, 비밀번호/토큰/원문 서비스 오류는 응답·로그에 없음.
- [ ] **Step 6: 해당 파일만 커밋.** `feat: authenticate requests and manage linked accounts securely`.

## Task 4: 역할·프로젝트별 DB 권한과 안전한 조회 함수

**Files:** Create `supabase/migrations/202610070002_access_enforce.sql`, `supabase/tests/access.test.sql`; Modify baseline fixture, rollout guide.

**Interfaces:** Produces `bf.current_profile() returns jsonb`; `bf.user_directory(project_uuid uuid) returns table(id uuid,name text)`; `bf.execution_summaries(project_uuid uuid) returns table(id uuid,project_id uuid,execution_date date,category_name text,subcategory_id text,subcategory_name text,budget_item_id text,budget_item_name text,type text,amount integer,status text)`; `bf.project_settings(project_uuid uuid) returns jsonb`. DB helpers `bf.active_user_id() returns uuid`, `bf.has_project_access(project_uuid uuid) returns boolean`; 역할은 매번 users에서 읽는다.

- [ ] **Step 1: 실패 테스트 작성.** anon의 users/집행/수급자/documents SELECT와 변경은 0행 또는 권한 오류; viewer 직접 집행 SELECT는 거부하고 배정된 프로젝트 요약 합계는 정확함. `recipient/description/notes` 필드는 요약에 없음. 다른 프로젝트/NULL 귀속은 0행. 사용자 역할·활성 상태 변경 뒤 동일 JWT claims 재사용에서도 권한 변경 적용. staff가 남의 pending 수정·status 변경·created_by 위조 시 거부. 참가자는 공개 부모에 자신의 댓글만 작성 가능.
- [ ] **Step 2: 실패 확인.** `python3 scripts/security_db.py test` → 현재 허용 정책에 대해 pgTAP FAIL.
- [ ] **Step 3: 정책 구현.** 대상별 기존 정책을 모두 제거하고 명시적 GRANT를 재설정한다. users 원본 접근은 관리자만, 본인·작성자 정보는 위 함수로 제공한다. 관리자 전체/직원 배정/열람자 배정/참여자 공개 자료 정책을 적용한다. 직원 원본 집행 SELECT는 배정 프로젝트, INSERT는 본인 pending, UPDATE는 본인 pending 업무 열만 허용하고 상태·승인자·프로젝트 이동은 DB 트리거로 제한한다. 개인정보 수급자·직인은 admin/staff만; viewer 설정은 사업명·단체명·공개 목표만 반환한다.
- [ ] **Step 4: 기타 테이블·함수 정리.** participants의 개인정보는 admin/staff만; schools/textbooks/newsletters/거래처 규칙/로그도 알려진 목록에서 역할별 보호한다. 부모 댓글·첨부의 혼합/불명확 참조는 거부한다. 관리 함수는 최소 실행 권한, SECURITY DEFINER는 빈 search_path+완전한 테이블 이름과 직접 권한 검사를 사용한다. public 잔존 보호는 Task 1에서 확인한 앱 테이블 목록에만 적용한다. 웹 SQL 실행 함수의 anon/authenticated 실행 권한은 회수한다.
- [ ] **Step 5: 검증.** `python3 scripts/security_db.py reset` 후 `python3 scripts/security_db.py test` → 네 역할·익명·비활성·정책 공존 회귀 모두 PASS. migration 두 번 적용해도 보호와 기존 ID/건수 유지.
- [ ] **Step 6: 해당 파일만 커밋.** `fix: enforce live role and project access in the database`.

## Task 5: 기존 Python API와 웹 관리 기능 보호

**Files:** Modify `api/hwpx.py`, `api/hwpx-fill.py`, `api/rewrite.py`, `api/neis.py`, `api/supabase-admin.py`; Create `supabase/migrations/202610070004_admin_inspect.sql`, `tests/security/test_existing_api_access.py`.

**Interfaces:** Consumes `authenticate`, `require_role`. Produces `inspect_bf(principal: Principal, operation: str, table: str | None, server: SupabaseServer) -> dict | list`; 고정 DB RPC `bf.admin_inspect(operation text, table_name text default null) returns jsonb` (service role 전용). 허용 operation은 `list_tables|table_structure|list_rls_policies|table_row_counts|list_indexes|storage_buckets`다.

- [ ] **Step 1: 실패 테스트 작성.** 무토큰의 모든 업무 API 401; viewer의 fill/rewrite 403; 비활성 기존 토큰 401. admin이라도 `create_schema/move_table/rename_table`는 400이고 서버 SQL 호출 0회. `schema=public` 또는 SQL 조각을 table로 보내면 400. upstream 오류 문자열/개인정보를 포함한 오류가 응답에 반사되지 않음.
- [ ] **Step 2: 실패 확인.** `python3 -m unittest discover -s tests/security -p test_existing_api_access.py -v` → FAIL.
- [ ] **Step 3: 보호 적용.** 생성기·재작성은 admin/staff, NEIS는 로그인한 admin/staff/viewer, 관리 조회는 admin으로 제한한다. viewer HWPX 생성은 원천 데이터 검증을 갖추는 2단계까지 숨긴다. 요청 헤더 검증을 본문·외부 API 처리 전에 수행한다. 웹 DDL과 임의 SQL 문자열 실행을 제거하고 고정 RPC로 bf 메타데이터만 조회한다. OPTIONS는 데이터/토큰을 반환하지 않으며 CORS 출처는 `ALLOWED_ORIGINS`(쉼표 구분, 정확한 origin 목록) 설정으로 제한한다. CORS와 별도로 모든 업무 요청의 인증을 검사한다.
- [ ] **Step 4: 검증.** 단위 PASS; 기존 세 가지 HWPX fill fixture가 인증된 admin에서 생성 성공; `python3 scripts/security_db.py test` → admin_inspect 서비스 이외 호출 거부 PASS.
- [ ] **Step 5: 해당 파일만 커밋.** `fix: authorize document and administration APIs`.

## Task 6: 비공개 증빙과 재시도 가능한 파일 전환

**Files:** Create `supabase/migrations/202610070003_storage_protect.sql`, `scripts/migrate_evidence.py`, `tests/security/test_evidence_migration.py`, `supabase/tests/storage.test.sql`; Modify rollout guide.

**Interfaces:** Produces `plan_evidence(server: SupabaseServer) -> list[dict]`; `copy_and_verify(entry: dict, server: SupabaseServer) -> dict`; `switch_reference(entry: dict, server: SupabaseServer) -> dict`; `cleanup_source(entry: dict, server: SupabaseServer) -> dict`; `resume_manifest(path: Path, server: SupabaseServer, phase: str) -> dict`. manifest 필드: source_bucket/path, target_bucket/path, reference_table/id, sha256, bytes, state. state=`planned|copied_verified|referenced|cleaned|blocked`.

- [ ] **Step 1: 실패 테스트 작성.** 내용 불일치 시 `assert entry['state'] == 'blocked'`와 원본 삭제 0회; 복사·참조 변경 직후 각각 중단 후 재실행해 중복 없이 완료; 원본을 쓰는 두 참조 중 하나만 변경하면 삭제 금지. NULL/여러 부모/영수증 갤러리/직인 파일은 공개 자산으로 분류하지 않음. private direct URL/타 프로젝트/비활성/viewer download 모두 거부.
- [ ] **Step 2: 실패 확인.** 단위 명령 `python3 -m unittest discover -s tests/security -p test_evidence_migration.py -v`와 `python3 scripts/security_db.py test` → FAIL.
- [ ] **Step 3: 파일 정책 구현.** private `execution-evidence`, private `project-files`, admin/staff용 `organization-private`, 승인 자산만 public `newsletter-assets`로 구분한다. 경로는 project UUID와 원본 레코드 UUID를 포함한다. Storage SELECT/INSERT/DELETE는 실제 문서·부모·project 배정에 연결하며 임의 경로는 거부한다. 메타데이터 등록 후 업로드, 실패 시 복구 대상으로 남긴다. 짧은 서명 URL은 60초; 즉시 비활성 차단이 필요한 일반 다운로드는 인증된 Storage 요청을 사용한다.
- [ ] **Step 4: 전환 CLI 구현.** 기본은 plan만, copy/switch/cleanup 단계는 명시적으로 선택한다. manifest는 작업 외부의 mode 0600 파일에 원자 저장한다. 바이트와 SHA-256 검증·모든 참조의 전환 확인 뒤에만 원본을 정리한다. 공개 gallery 자산은 관리자의 자산 승인 목록이 있어야 이동한다. 미분류·실패 항목이 남으면 완료로 표시하지 않는다.
- [ ] **Step 5: 검증.** 단위·DB PASS; 로컬 Storage에 가상 파일을 업로드하고 private 복사→비회원 다운로드 거부→정상 다운로드 해시 일치→재시도→공개 원본 제거 확인.
- [ ] **Step 6: 해당 파일만 커밋.** `fix: protect evidence storage and add resumable migration`.

## Task 7: Auth 세션·로그인·본인 프로필 연결

**Files:** Create `assets/js/auth-client.js`, `tests/security/auth-client.test.cjs`, `tests/browser/test_auth.py`; Modify `index.html`의 Supabase 초기화/LoginPage/초기 currentUser/프로필/로그아웃/API_BASE/문서·rewrite 호출, `service-worker.js`.

**Interfaces:** Produces `BF.auth.createClient(supabase, fetchImpl) -> {login(username,password), restore(), subscribe(listener), updateProfile(fields), changePassword(currentPassword,newPassword), logout(), apiFetch(path,options)}`. login/restore/updateProfile은 `Promise<Profile|null>`, subscribe는 해제 함수, logout은 `Promise<void>`, apiFetch는 `Promise<Response>`. Node 테스트를 위해 동일 모듈 CommonJS export 제공. 서버 action=password는 현재 비밀번호 재인증 후 Auth 변경.

- [ ] **Step 1: 실패 테스트 작성.** `await client.restore()` 결과가 Auth 없는 경우 null; 위조 bf_user_session만 있으면 로그인 UI이며 업무 DB 요청 0회. Auth 복원 실패 시 데이터 로딩 0회; signout 뒤 민감 state 비움. 만료 토큰 갱신 1회 후 Authorization 사용, logout 중 진행 요청의 결과는 이전 사용자 화면에 반영하지 않음. API 응답은 SW cache에 쓰이지 않음.
- [ ] **Step 2: 실패 확인.** `node --test tests/security/auth-client.test.cjs` → FAIL.
- [ ] **Step 3: 연결 구현.** 로그인 API 결과를 Supabase setSession에 전달하고 current_profile로 활성 프로필을 복원한다. 기존 bf_user_session·hash 로그인 코드를 제거하되 게시판 비밀번호 기능은 보존한다. Auth 준비 완료 후에만 업무 loading effect를 시작하고 auth generation 번호/abort로 이전 세션 결과를 폐기한다. API는 동일 출처 `/api/*`와 bearer를 사용한다. localhost→운영 API 자동 전송을 제거하고 API 개발은 vercel dev로 안내한다.
- [ ] **Step 4: SW 보호 구현.** 캐시 버전 갱신·옛 캐시 제거. non-GET, Authorization 포함 요청, `/api/`, Supabase 요청은 캐시를 우회한다. 정적 파일만 저장하고 업무 오류는 offline 성공으로 표시하지 않는다.
- [ ] **Step 5: 검증.** Node PASS; `content/.venv/bin/python -m unittest discover -s tests/browser -p test_auth.py -v` → mock된 로컬 요청만 사용하는 desktop 1440×900/mobile 390×844 로그인·복원·비활성·로그아웃 PASS, console/pageerror 0. 네트워크 테스트는 운영 호스트 요청 발견 시 실패한다.
- [ ] **Step 6: 해당 파일만 커밋.** `feat: connect the application to verified Auth sessions`.

## Task 8: 역할별 화면·조회·계정 관리와 증빙 UI

**Files:** Create `assets/js/access.js`, `tests/security/access.test.cjs`; Modify `index.html`의 load 함수/초기 effect/게시물 작성자/변경 handlers/사용자관리/수급자·직인·증빙/메뉴, 브라우저 테스트.

**Interfaces:** Produces `BF.access.can(profile: Profile, action: string) -> boolean`; `BF.access.executionSource(profile: Profile) -> 'raw'|'summary'|'none'`; `BF.access.normalizeSummary(row: SummaryRow) -> ExecutionDisplayRow` (민감 필드는 빈 값, `privacyScope='summary'` 포함). action은 `business.write|execution.create|execution.editOwnPending|execution.approve|users.manage|pii.read|evidence.read|report.read`로 고정한다.

- [ ] **Step 1: 실패 테스트 작성.** viewer 원본 테이블 요청 0회와 RPC `execution_summaries` 사용; recipients/org_seal 원천 요청 0회; 임의 메뉴 state의 등록·관리 화면 접근 거부. staff 본인 pending만 수정 버튼 활성, 승인 불가. summary의 `recipient/notes/description`이 화면·내보내기에 없음. 관리자 create/disable/restore는 새 API 사용, 오류 시 성공 메시지와 입력 초기화 없음.
- [ ] **Step 2: 실패 확인.** `node --test tests/security/access.test.cjs` → FAIL.
- [ ] **Step 3: 역할별 연결 구현.** 배정 프로젝트 목록과 해당 자료만 로딩; author join 대신 안전 디렉터리; viewer 설정은 안전 RPC 사용. 원본 데이터 없는 summary UI는 민감 필드 열·증빙 버튼을 렌더링하지 않는다. 모든 변경 handler 입구와 메뉴/버튼에 권한 검사 추가, 실제 최종 차단은 RLS/API 유지. localStorage에서 작성자 ID를 다시 읽는 경로를 제거한다. 미귀속 자료는 관리자 별도 작업 목록에서만 제공한다.
- [ ] **Step 4: 계정·증빙 연결 구현.** user admin은 admin-users API, 자기 role/상태 변경 후 프로필 재검증. uploads/downloads는 record bucket_id와 Task 6 정책을 사용한다. URL에서 public/private를 추측하지 않는다. 오류는 입력을 유지하고 필요한 메시지를 표시한다. 전체 업무 데이터 console 로그를 제거한다.
- [ ] **Step 5: 검증.** Node·브라우저 PASS; 로컬 DB 실제 네 역할로 원본 직접 요청 및 UI 우회 거부 확인. 기존 admin 일정/게시물/갤러리/집행/문서 등록 흐름 PASS. 지식베이스·홍보 CLI는 기존 동작 유지.
- [ ] **Step 6: 해당 파일만 커밋.** `fix: scope application data and controls to verified permissions`.

## Task 9: 전환 안내·통합 검증·운영 적용 패키지

**Files:** Modify `docs/security/auth-rollout.md`, `CLAUDE.md`의 실행·환경·DB 안내, `docs/manual/관리시스템.md`의 로그인/역할/증빙 안내; Create `scripts/verify_access.py`, `tests/security/test_verify_access.py`; Modify 브라우저 테스트.

**Interfaces:** Produces `verify_access(base_url: str, sessions: dict[str,Session], project_ids: dict[str,str]) -> dict` (pass/fail/not_run와 검사명만, 토큰·행 본문 없음). CLI 기본은 읽기 검증; 쓰기 우회 검증은 로컬 가상 fixture 환경에서만 실행한다.

- [ ] **Step 1: 실패 테스트 작성.** 검증 요청이 200이지만 민감 행을 반환하면 `assert report['status'] == 'fail'`; 미실행 DB·브라우저 검증은 `not_run`이며 완료로 표시하지 않음. 잘못된 대상 호스트에서 쓰기 테스트 요청 0회.
- [ ] **Step 2: 실패 확인.** `python3 -m unittest discover -s tests/security -p test_verify_access.py -v` → FAIL.
- [ ] **Step 3: 전환 문서 완성.** 점검/백업→가상 테스트→Auth 연결과 관리자 로그인 검증→프로젝트/파일 승인 목록→DB 정책/새 앱의 유지보수 전환→파일 copy/switch/cleanup→권한 검증→모든 계정 검증 후 password_hash 비우기의 순서를 적는다. migration 파일명·실제 스키마 적용 전제·새 환경 변수·Vercel Python 공통모듈 포함 여부를 명시한다. 실패 복구는 관리자 연결/새 배포 복구로 제한하고 공개 정책 복원은 제공하지 않는다.
- [ ] **Step 4: 검증 패키지 구현.** anonymous/admin/staff/viewer/participant 및 비활성·타 프로젝트의 DB/API/Storage 읽기를 검증한다. 운영용 로그인은 숨김 입력/환경으로 제공하고 출력·스크린샷에 비밀번호·키·개인정보를 남기지 않는다. 역할별 테스트 범위와 운영 미적용 사항을 결과에 기록한다.
- [ ] **Step 5: 최종 검증.** `python3 -m unittest discover -s tests/security -p 'test_*.py' -v`; `node --test tests/security/*.test.cjs`; `python3 scripts/security_db.py test`; 브라우저 명령(Task 7); `python3 scripts/check_manual.py --selftest`; `python3 scripts/check_manual.py`; `content/.venv/bin/python content/tools/promo.py selftest` 모두 PASS 또는 구체적 미실행 사유 기록. 정적 문법·Vercel preview에서 API import/환경/인증 확인. preview와 운영은 자격증명·데이터를 혼용하지 않는다.
- [ ] **Step 6: 해당 파일만 커밋.** `docs: document and verify the secure authentication rollout`.

## 적용 경계와 완료 판정

이 계획의 구현 승인으로 로컬 코드·도구·가상 검증을 진행한다. 운영 자격증명은 현재 확인되지 않았으므로 운영 DB/파일 전환과 배포는 적용할 목록·백업·검증 결과를 완성한 뒤 구체적으로 제시한다. 기존 운영 익명 읽기는 코드 작성만으로 사라지지 않으며 DB와 Storage 적용 여부를 별도로 보고한다.

1단계 완료는 계정 연결, 활성 권한 검사, 네 역할의 DB/API/UI 차단, 비공개 파일의 이관·다운로드, 관리자 기존 업무 회귀가 검증됐을 때다. 운영 검증이 없으면 로컬 구현 완료와 운영 미적용을 구분한다. viewer 안전 보고서의 HWPX·새 재정 원천, 원자적 승인·취소, 편성 버전, 홍보 배포 검수는 후속 단계이며 전체 감사 개선 완료로 주장하지 않는다.

## 자체 검토

- 설계 §4의 계정/로그인/RLS/API/파일 요구는 Tasks 2–8, §9/11/12는 Tasks 1/9에 대응한다.
- Review Focus 다섯 항목은 위 지정 Task의 실패 테스트에서 검증한다.
- Auth·Profile·Principal·RPC·JS 모듈의 이름과 입력/출력은 해당 소유 Task와 이후 소비 Task가 일치한다.
- 기존 데이터의 추정 배정·사용자 수정 덮어쓰기·비밀 출력·운영 자동 호출을 금지하는 검증을 포함했다.
- 테스트나 자격증명이 준비되지 않은 항목은 완료 대신 미검증으로 보고한다.
