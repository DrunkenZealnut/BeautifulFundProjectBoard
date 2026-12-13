# 사업관리 시스템 감사 후속 작업 — 인증·개인정보 보호 1단계

작성: 2026-10-07. 작업 브랜치: `feat/auth-privacy`. 원본 작업 폴더의 미커밋 수정은 보존하고 별도 worktree에서 구현했다. 이 문서는 **로컬 구현·가상 데이터 검증** 결과다. 운영 DB·Storage·배포는 변경하지 않았다.

## 종합 판정

기능 범위는 사업·예산 집행·일정·게시판·갤러리·학교·뉴스레터·문서 생성까지 넓다. 그러나 전체 업무 시스템의 운영 적합성은 인증뿐 아니라 재정 원천의 일관성, 승인 절차, 문서 수치 대사, 실제 재단 제출 양식까지 확인해야 한다. 1단계 구현만으로 전체 감사 개선 완료를 판정할 수 없다.

| 감사 축 | 이번에 확인·개선한 내용 | 남은 확인·개선 |
|---|---|---|
| 시스템 설계·구현 | 실제 Auth 신원·활성 역할 검증, 사업 배정, DB/API/Storage 권한, 계정 연결 복구 | 운영 실제 스키마·public 복제 소유 대조, 정책·파일 적용, preview 패키징 |
| 사용자 편의성 | 배정 사업 선택, 열람자 요약 화면, 실패 입력 보존, 파일 재시도, 미귀속 검토 목록, 최신 설명서 | 전체 모바일 화면, 업무 탐색 구조, 사업별 성과지표·출석 관리의 완결성 |
| 산출물 다양성 | 기존 급여·영수증빙·회의일지 HWPX와 일반 HWPX 생성 유지, 요약 엑셀·열람용 인쇄 보고서, 뉴스레터 공개 사진 제한 | 재단 제출 양식 매핑, 편성/변경 버전, 문서·홍보 산출물의 통합 생성과 배포 검수 |
| 산출물 품질 | 개인정보가 포함된 원문과 열람용 요약 분리, 비공개 증빙 다운로드, 승인된 공개 사진 사용 | 집행 상태별 합계·정산 대사, 원천징수 합산 기준, 하드코딩된 연도·편성·지표 제거, 문서 페이지·서식·내용의 실제 제출 검수 |

## 주요 구현

- localStorage에 저장된 업무 사용자 정보를 인증 근거로 사용하지 않는다. 로그인된 Auth 계정과 활성 업무 계정을 연결한다.
- 관리자·직원·열람자·참여자의 권한 및 사업 배정을 DB와 API에서 확인한다. 열람자에게 수취인·증빙·수급자·직인을 보내지 않는다.
- 관리자 계정 관리 요청을 검증하고 마지막 활성 관리자의 강등·비활성화를 막는다. 계정 연결/이메일 변경 실패를 복구 가능한 작업으로 남긴다.
- 증빙·일반 첨부·직인을 비공개 버킷으로 분리한다. 파일 이관은 해시 검증, 참조 변경, 원본 삭제의 순서로 진행한다. 공유 참조가 남으면 원본을 보존한다.
- 파일 metadata를 먼저 등록하고 업로드 실패 시 재시도한다. 화면·사업·세션이 바뀔 때 이전 응답과 미리보기의 사용을 제한한다.
- 미승인·영수증·재정 증빙 사진의 뉴스레터 공개 사용을 차단한다. 기존 저장본의 사진은 승인 사진으로 다시 선택한다.
- 임의 SQL/DDL 관리 API와 서버·브라우저의 NEIS 기본 키를 제거한다. 서버 환경 키를 사용한다.
- 서비스 워커는 지정된 정적 자원만 캐시한다. localhost가 운영 API로 자동 연결하지 않는다.

## 검증 기록

최종 검토 수정 후 기준:

| 검사 | 결과 | 범위 |
|---|---:|---|
| Python 단위·권한·복구·이관·배포 구조 | 65/65 통과 | 모의 전송 및 실제 템플릿 생성 |
| JavaScript 인증·UI 가드·파일·서비스 워커 | 21/21 통과 | Node 테스트 |
| PostgreSQL 권한·함수·Storage 정책 | 76/76 통과 | 분리된 로컬 가상 DB, pgTAP |
| 브라우저 | 11/11 통과 | 실제 React/Supabase SDK, localhost 가상 전송, 1440/390px |
| 실제 로컬 Auth 읽기 검증 | 통과 33, 실패 0, 미실행 9 | 전체 판정 not_run; API/Storage/브라우저/소유 확인은 별도 조건 필요 |
| 실제 로컬 Storage | 통과 | 복사·익명 거부·배정 직원 다운로드·정리·재개 |
| 기존 HWPX | 통과 | 급여·영수증빙·회의일지 및 lxml 환경의 일반 생성 |
| 매뉴얼 | selftest 46/46, 오류 0·경고 0 | 라벨·링크·화면 맥락 검사 |
| 홍보 CLI | 통과 | 기존 사용자의 수정본을 보존한 회귀 selftest |
| 문법 | 통과 | Python AST, JavaScript 문법, 실제 JSX 변환 |
| 실제 Vercel build/preview | **미실행** | 로컬 프로젝트 설정 없음: project_settings_required |
| 운영 정책·파일 이관·실제 사용자 로그인 | **미실행** | 승인된 운영 목록·백업·환경 준비 필요 |

## 운영 적용과 후속 작업

[인증·권한 보호 전환](auth-rollout.md)의 백업 → 계정 연결 → 사업/파일 승인 → 정책/새 앱 전환 → 파일 이관 → 역할별 검증 순서를 따른다. 모든 운영 계정의 로그인 검증 전에는 옛 password_hash를 비우지 않는다. 과거 저장소에 포함된 NEIS 키는 폐기·교체한다. 이미 다운로드된 파일은 계정 비활성화로 회수할 수 없다.

- **2단계:** 재정 데이터 원천 통합, 승인·취소의 원자성, 편성/사업변경 버전, 정산·출력 합계 대사.
- **3단계:** 재단 제출 문서/홍보 산출물의 양식·내용·페이지 검수, 생성부터 공개 승인까지 이어지는 흐름.

두 후속 단계와 운영 전환은 이번 로컬 1단계 작업의 완료 범위에 포함하지 않는다.

## 전체 변경 검토와 수정

별도의 새 검토자가 683f249..07dfb58의 승인된 9개 작업을 읽기 전용으로 검토했다. Critical은 없었으며 다음 항목은 실패 재현 테스트를 먼저 실행한 뒤 수정했다. 두 번째 검토 요청은 수행하지 않았다.

| 지적 | 조치·검증 |
|---|---|
| Auth 생성 후 응답 유실을 rolled_back으로 잘못 기록 | needs_recovery 유지, 작업 metadata 복구; 기존/새 업무 계정 모두 실패 주입 RED→GREEN |
| 배포 제외 목록에 회계·사업 원본과 생성물 누락 | 알려진 비공개 경로 제외, 무해한 가상 경로 검사 RED→GREEN |
| 신규 계정의 사업 배정 경로 없음 | 관리자 배정 화면·API 및 서비스 전용 원자적 RPC, API/DB/브라우저 RED→GREEN |
| 다른 파일로 증빙 재시도 가능 | 최초 파일 SHA-256·이름·크기·종류 비교; 같은 이름/크기의 다른 바이트 거부 RED→GREEN |
| 신규 사진의 공개 승인 경로 연결 끊김 | 별도 비공개 대표 이미지와 canonical 경로 승인 연결; 단위·브라우저 RED→GREEN, 실제 로컬 공개 복사·비공개 첨부 보존 확인 |
| manifest의 서버·버전 검사가 선택적 | 효과를 고려해 Important로 재평가; 동일 서버/version=1 필수 검사 RED→GREEN |

## 보류한 경미한 항목

사용자 설명서의 개인정보 절에 옛 「열람자도 집행 등록·수정·일괄 작업 가능」 문장 한 곳이 남아 있다. 실제 DB/API/UI 및 새 권한표는 열람자 쓰기를 막는다. 이 문장은 후속 문서 수정 대상이며 운영 권한 판정에 사용하지 않는다. 매뉴얼의 라벨·링크 검사 통과가 모든 문장의 의미 일치를 보증하지 않는다.

## 검토 판단 범위

운영 DB/Storage 보호와 실제 preview는 미실행이므로 판정하지 않았다. 재정 승인 원자성·전체 보고서 집계·편성 버전은 2단계, 포괄적 HWPX/홍보 품질 검수는 후속 단계다. 기존 Google Calendar 동의/데이터 정책과 미커밋 사용자 기준선은 이번 커밋 검토에서 변경하지 않았다. 각 판단의 비용과 적용 경계는 아래 기록에 남긴다.

## 구현 중 판단 기록

- Ruling: Carry existing modified tracked files as an uncommitted worktree baseline — ensures current promo/manual behavior is tested; costs patch-aware staging when editing CLAUDE.md.
- Ruling: Protect auth session and read-only local tools first; no production DB/storage or publication changes during implementation — credentials and reviewed rollout inventory are not yet available; costs a separate operational application step.
- Task 1: Ruling: use local ports 56320–56329 and CLI mailpit exclusion — 55322 is owned by another running project and installed CLI renamed inbucket; no other container stopped; costs updating the documented test ports.
- Task 3: Ruling: separate administrator password and profile changes; email updates record a private recoverable operation and re-read authoritative DB state on failure — Auth and PostgREST cannot share one transaction; costs explicit partial-success UI handling in Task 8.
- Task 4: Ruling: protect school contacts with a safe school_directory(uuid) RPC; support known comment layouts through app_capabilities() — direct school rows contain personal contact fields and repository has two comment schemas; costs two small frontend read adapters in Task 8.
- Task 4: Ruling: public legacy tables require an explicitly reviewed session allowlist bf.security_legacy_tables; test wrapper approves only public.users in its virtual fixture — same-name tables may belong to other applications; costs an operational ownership review before legacy protection is complete.
- Task 5: Ruling: remove the committed NEIS fallback credential and require NEIS_API_KEY — the proxy should keep its key only in server configuration; costs provisioning that environment value before NEIS production use.
- Task 6: Ruling: local migration application uses --include-all — storage 003 was intentionally implemented after admin inspection 004; costs preserving reviewed deployment ordering in the rollout guide.
- Task 6: Ruling: legacy mixed storage becomes private with administrator-only registered reads until migration; publication needs a separate hash-bound active administrator approval — legacy keys cannot prove project/record ownership and receipts must stay private; costs a maintenance window and reviewed replacements for old newsletter links.
- Task 7: Ruling: verified AuthGate mounts the business component only after current_profile succeeds, and unmounts it on signout or role changes; transport generation fences discard previous-session responses — app has many initial effects and sensitive states; costs remounting business views after a security identity change.
- Task 7: Ruling: explicitly configure Babel classic React runtime with compact output and an application closure — current standalone preset defaults emitted imports and collided with the Supabase UMD global; costs a small preset initialization while retaining the existing no-build application.
- Task 8: Ruling: introduce a small private-files adapter shared by evidence, attachments and gallery previews — UUID metadata must exist before record-linked storage can accept upload; costs a session retry queue for failed uploads and private blob URL disposal on logout.
- Task 8: Ruling: ordinary queries exclude NULL projects; administrators receive a separate unassigned work list and every assigned role gets a local project selector — unassigned records cannot be counted as if owned by the active project; costs operational ownership review rather than guessed assignment.
- Task 8: Ruling: newsletter image exports resolve only currently approved public_assets; old snapshot image URLs are reset — stored legacy public URLs may contain evidence; costs reselecting approved images in existing drafts pending phase 3 output review.
- Task 8: Ruling: remove the browser NEIS fallback credential and direct fallback; use the verified same-origin proxy — a credential remained in the client in addition to the previously removed server fallback; costs configuring NEIS_API_KEY and rotating the previously committed provider credential before use.
- Task 9: Ruling: verification accepts optional separate API origin and explicit browser/inventory attestations; CLI leaves the latter not_run — DB HTTP responses cannot prove deployment UI behavior or public-table ownership; costs a separate operator verification record before production completion.
- Task 9: Ruling: add deployment route checks, configure auth/admin-users and rename the pre-existing HWPX helper folder with underscore — Vercel would otherwise detect helper scripts as routes; costs updating the helper import path and checking real preview packaging when project settings become available.
- Task 9: Ruling: actual Vercel build/preview is not_run (project_settings_required); do not auto-link or download deployment credentials — local imports and file checks passed but cannot establish deployed packaging; costs a protected preview gate before production rollout.
- Final: Ruling: reviewer classified optional manifest origin/version as Minor; regrade Important — an older/cross-instance artifact can mutate the wrong server, so enforce exact origin and version before all writes; costs recreating unsupported manifests through a reviewed plan.
- Final: Ruling: operational DB/Storage protection and actual Vercel preview remain not_run — implementation cannot establish deployed protection without reviewed inventory, backups and preview settings; costs a separate operational gate before claiming production completion.
- Final: Ruling: finance atomic approval/report aggregation/budget versions and comprehensive HWPX/promo QA remain phase 2/3 — the approved phase 1 protects access and preserves generators, without attesting all accounting or submitted pages; costs follow-up work before full system audit closure.
- Final: Ruling: existing Google Calendar consent/data policy remains outside this unchanged integration — phase 1 changes did not alter that transport; costs separate external-integration review if rollout scope expands.
- Final: Ruling: pre-existing uncommitted user baseline remains outside commit review — copied solely for regression checks and preserved; costs testing those user changes independently before integrating them.
- Final: Ruling: connect explicit account project assignment through a service-only atomic RPC and gallery primary photos through a dedicated private canonical object — new users and new photo approvals must have executable paths; costs one additional migration and storage for private originals plus gallery primary copies.
- Final: Ruling: whitespace verification is restricted to owned changed files and the committed review range — copied user baseline has an existing blank line at EOF in content/kb/07-변경이력.md, which must be preserved; costs separate formatting review of the user's uncommitted baseline.
