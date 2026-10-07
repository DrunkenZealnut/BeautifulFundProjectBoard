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

`202610070003_storage_protect.sql`은 혼합된 기존 attachments 버킷을 비공개로 만든다. 기존 키는 사업·자료 소유를 보장하지 않아 전환 전에는 관리자만 등록된 파일을 읽는다. 전환 기간을 공지하고 사업 귀속을 먼저 검토한다. 새 증빙은 `execution-evidence`, 일반 사업 첨부는 `project-files`, 직인은 `organization-private`에 보관한다. 공개 사진은 별도 `newsletter-assets`만 사용한다. 다른 앱 버킷의 정책은 유지한다.

`python3 scripts/migrate_evidence.py --manifest /보호된경로/evidence.json`은 기본적으로 계획만 만든다. 서비스 키는 숨김 입력 또는 서버 환경으로 받는다. manifest는 0600으로 저장되며 서버 URL, 원본·대상 경로, 레코드 ID, 바이트·해시와 상태를 담는다. 계획을 확인한 뒤 같은 명령의 첫 인자로 `copy`, `switch`, `cleanup`을 차례로 지정한다. 각 단계는 중단 후 반복할 수 있다. 검증된 복사본과 현재 원본의 해시가 일치해야 참조를 변경하고, 다른 자료나 뉴스레터 스냅샷이 원본을 참조하면 삭제하지 않는다. `blocked` 또는 `reason`이 남은 항목은 검토 대상으로 취급한다.

공개 사진 승인은 plan 단계의 `--approved-assets 승인목록.json`으로 명시한다. JSON 배열의 항목은 `gallery_id`, `reference_column`(image_path 또는 thumbnail_path), `sha256`, `approved_by`를 포함한다. 실제 공개 플래그가 켜진 일반 사진과 활성 관리자만 인정한다. 영수증·집행 연결 사진·직인·미귀속 자료는 공개할 수 없다. 승인 후 사진 바이트나 귀속이 바뀌면 전환을 차단한다. 기존 뉴스레터의 공개 URL은 승인 사진으로 교체하는 별도 검토가 필요하며, 참조가 남은 원본은 삭제하지 않는다.

로컬 실제 Storage 검증: `python3 tests/security/local_storage_smoke.py`는 56321의 분리된 가상 DB에만 쓰며 복사·익명 거부·직원 다운로드·해시 일치·정리·재개를 확인하고 생성 자료를 제거한다. 운영 환경에서는 이 명령을 사용하지 않는다.
