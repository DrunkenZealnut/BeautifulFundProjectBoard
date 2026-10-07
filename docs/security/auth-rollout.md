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
