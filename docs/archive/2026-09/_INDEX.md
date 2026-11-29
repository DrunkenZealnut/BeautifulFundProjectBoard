# 2026-09 아카이브 인덱스

완료된 PDCA 사이클 문서 보관소.

| Feature | 설명 | Match Rate | 완료일 | 문서 |
|---------|------|:----------:|--------|------|
| [홍보콘텐츠-생성시스템](홍보콘텐츠-생성시스템/) | 사업 원천 문서(신청서·사업계획·예산·변경신청서·수행가이드) → `facts.yaml` 지식베이스 + `/promo` 스킬 + HTML→PNG/PDF 렌더 + HWPX 변환. 로컬 전용 홍보물·문서 생성 체계 | 95.6% | 2026-09-14 | plan · design · analysis · report |
| [입금확인증-PDF-집행등록](입금확인증-PDF-집행등록/) (F-14) | 신한은행 입금확인증 PDF를 브라우저 내 pdf.js로 파싱해 예산 집행내역(일괄등록/단건 등록)에 자동 등록하고 PDF를 이체 증빙으로 자동 첨부. 이체수수료는 본 행 예산항목에 연동된 별도 집행 건으로 자동 생성 | 94% | 2026-09-21 | plan · design · analysis · report |

---

## 홍보콘텐츠-생성시스템

- **개요**: `data/` 원천 문서 5건을 `content/kb/`(facts.yaml 단일 진실 원천 + 13개 md, 2026-08-23 변경 후 기준)로 정제하고, `/promo brief→draft→visual→render→check` 워크플로로 카드뉴스·포스터·리플릿(PNG/PDF)과 공문·보고서·제안서(HWPX/DOCX) 초안을 반복 생산. 서버·API 키 없음
- **산출물**: `content/tools/promo.py`(fill·render·check·index·kb-extract·selftest) · `content/tools/md2hwpx.py` · `content/kb/` · `content/brand/tokens.css`+Pretendard · 비주얼 템플릿 6종 · 문서 골격 6종 · `.claude/skills/promo/`(SKILL + references 4) · 시범 산출물 4건(열아홉 토론회 포스터+카드 4장+OG / 커피차 포스터 3종+인스타 / 교사용 리플릿 / 협력제안서 HWPX) · CLAUDE.md 절
- **PDCA**: Plan → Design → Do(11단계) → Check(92.0%) → Act-1(R3 파일별·credit_sentences, R5 M.D 날짜, 공문 크레딧, 07 supersedes, selftest+픽스처) → Report(95.6%) → Archived
- **후속**: 설계서 v0.2 갱신(11건), 캠페인·지역협력 kb 섹션 보강, 단체·재단 로고 배치, `06-메시지.md` 슬로건 검수, 카탈로그 잔여 8종 제작. 홍보물 배포 전 재단 담당자 문의(지원처 명기)·보도자료 재단 검수

---

## 입금확인증-PDF-집행등록 (F-14)

- **개요**: 신한은행 입금확인증 PDF를 브라우저 내 pdf.js(3.11.174)로 텍스트 추출 후 라벨 스캔 파서로 집행일·금액(실지급액)·수취인·집행내용(출금통장표시내용)·수수료를 추출. 일괄등록 탭(다중 업로드/드롭)과 단건 등록 폼 양쪽에서 사용, 등록과 동시에 PDF를 이체 증빙으로 자동 첨부. 계좌번호는 파싱 중 라벨 소비에만 쓰이고 결과·DB·로그 어디에도 남지 않음
- **산출물**: `index.html` 파서 유틸 8종(`extractPdfTextLines`/`DEPOSIT_PDF_LABELS`/`parseDepositConfirmation`/`findDuplicateExecution` 등) · 증빙 업로드 공용 헬퍼(`uploadExecutionDoc`/`insertExecutionDocs`/`mergeExecutionDocs`) · 일괄등록 탭 PDF/엑셀 이원화 · 단건 폼 자동입력 버튼 · `vercel.json` CSP `worker-src` · PR [#38](https://github.com/DrunkenZealnut/BeautifulFundProjectBoard/pull/38)
- **PDCA**: Plan(샘플 PDF 구조 분석, 결정 5건) → Design(파서 실제 코드 v0.3까지 갱신) → Do(10단계 구현, Babel+Playwright E2E) → Check(gap-detector 94%, 🟡2·🟢7 결함 즉시 수정) → Simplify(재사용·단순화·효율·고도 4관점, 21+9+2+4건 반영) → 외부 리뷰(CodeRabbit 🟠1·🟡2, 전부 반영·확인) → Report(94%) → Archived
- **후속**: PR #38 머지, Vercel 배포 후 CSP 콘솔 확인(worker-src), 실제 등록 1건 검증(T4), 스캔본 PDF 수동 입력 경로 검증(T6)
