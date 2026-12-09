-- attachments 버킷: 로그인하지 않은 요청(anon 키만 가진 요청)의 업로드·삭제를 막는다.
--
-- 공유 Supabase 프로젝트의 public 버킷 'attachments'에는 role public 정책 두 개가 있어
-- anon 키만으로 아무 경로에 파일을 올리고 지울 수 있었다.
--   "Allow upload to attachments"   INSERT  WITH CHECK (bucket_id = 'attachments')
--   "Allow delete from attachments" DELETE  USING      (bucket_id = 'attachments')
--
-- 이 마이그레이션은 두 정책만 지운다. 나머지는 그대로 둔다.
--   - 공개 읽기(버킷 public=true, "attachments public read",
--     "Public read access for attachments")는 바꾸지 않는다. 기존 공개 URL은 계속 열린다.
--   - 지혜복이 만든 "attachments auth insert/update/delete"(로그인 사용자)는 남긴다.
--     지혜복 관리자 화면은 Supabase Auth 로그인 세션으로 올리고 지우므로 영향이 없다.
--   - service_role은 RLS를 거치지 않으므로 로컬 관리 화면(서버가 service role로 Storage 호출)은
--     영향이 없다.
--
-- 영향: anon 키로 브라우저에서 직접 Storage를 쓰는 화면(main 브랜치 index.html의 웹 배포)은
-- attachments 업로드·삭제가 거부된다. 읽기·다운로드는 그대로 된다.
--
-- 버킷 비공개 전환과 앱별 권한(202610070003_storage_protect.sql)은 이 범위가 아니다.
-- 되돌리기: 아래 두 CREATE POLICY를 그대로 다시 실행한다 (PR 설명에 같은 SQL).
--   CREATE POLICY "Allow upload to attachments" ON storage.objects
--     FOR INSERT TO public WITH CHECK (bucket_id = 'attachments');
--   CREATE POLICY "Allow delete from attachments" ON storage.objects
--     FOR DELETE TO public USING (bucket_id = 'attachments');

BEGIN;

-- 지울 public 정책이 남아 있는데 지혜복의 로그인 사용자 정책이 없으면, 지우는 순간 지혜복
-- 업로드·삭제가 깨지므로 적용을 멈춘다. (이미 지웠거나 정책이 없는 DB — 재실행·테스트 픽스처 —
-- 에서는 확인하지 않는다.)
DO $$
DECLARE missing text;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'storage' AND tablename = 'objects'
      AND policyname IN ('Allow upload to attachments', 'Allow delete from attachments')
  ) THEN
    RETURN;
  END IF;
  SELECT string_agg(name, ', ') INTO missing
  FROM unnest(ARRAY['attachments auth insert', 'attachments auth delete']) AS name
  WHERE NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'storage' AND tablename = 'objects' AND policyname = name
  );
  IF missing IS NOT NULL THEN
    RAISE EXCEPTION 'attachments: authenticated policies missing (%); not dropping public write policies', missing;
  END IF;
END $$;

DROP POLICY IF EXISTS "Allow upload to attachments" ON storage.objects;
DROP POLICY IF EXISTS "Allow delete from attachments" ON storage.objects;

-- 남은 정책 가운데 anon이 attachments에 쓸 수 있는 INSERT/UPDATE/DELETE 정책이 있으면 멈춘다.
-- 식을 해석하지 않고, 안전하다고 확인되는 두 형태만 통과시킨다(그 밖은 모두 멈춤 — 오탐이면
-- 정책을 확인한 뒤 따로 처리한다). USING과 WITH CHECK는 따로 판정하고, 정책에 있는 절이
-- 모두 안전해야 통과한다(INSERT는 WITH CHECK, DELETE는 USING, UPDATE·ALL은 둘 다 쓰인다).
-- OR·NOT이 들어 있는 절은 어느 형태로도 인정하지 않는다.
--   1) 다른 버킷 하나로 묶인 절: bucket_id = '<attachments 아닌 버킷>'::text
--   2) 로그인 사용자로 묶인 절: ... AND (auth.role() = 'authenticated'::text)  (지혜복 형태)
-- 그래서 USING (true), bucket_id = ANY (ARRAY['attachments', ...]),
-- bucket_id = 'attachments' OR auth.role() = 'authenticated',
-- FOR ALL USING (bucket_id = 'uploads') WITH CHECK (true) 같은 정책은 모두 걸린다.
DO $$
DECLARE leftover text;
BEGIN
  SELECT string_agg(DISTINCT p.policyname, ', ') INTO leftover
  FROM pg_policies p
  CROSS JOIN LATERAL unnest(ARRAY[p.qual, p.with_check]) AS c(expr)
  WHERE p.schemaname = 'storage' AND p.tablename = 'objects'
    AND p.permissive = 'PERMISSIVE'
    AND p.cmd IN ('INSERT', 'UPDATE', 'DELETE', 'ALL')
    AND (p.roles @> ARRAY['public']::name[] OR p.roles @> ARRAY['anon']::name[])
    AND c.expr IS NOT NULL
    AND (
      c.expr ~* '\m(OR|NOT)\M'
      OR NOT (
        (c.expr ~ 'bucket_id = ''[^'']+''::text' AND c.expr !~ 'bucket_id = ''attachments''::text')
        OR c.expr LIKE '%AND (auth.role() = ''authenticated''::text)%'
      )
    );
  IF leftover IS NOT NULL THEN
    RAISE EXCEPTION 'attachments: anon-writable policies remain (%)', leftover;
  END IF;
END $$;

COMMIT;
