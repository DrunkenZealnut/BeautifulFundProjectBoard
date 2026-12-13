-- LOCAL TEST FIXTURE ONLY; never apply to production.
CREATE SCHEMA bf;
GRANT USAGE ON SCHEMA bf TO anon,authenticated,service_role;
-- ===============================================
-- 아름다운재단 2026 공익단체 인큐베이팅 지원사업
-- Supabase 데이터베이스 스키마 (안전 버전)
-- ===============================================

-- 기존 테이블을 삭제하지 않고 새로 생성
-- 이미 존재하는 경우 오류가 발생할 수 있습니다

-- 사용자 및 권한 관리
CREATE TABLE IF NOT EXISTS bf.users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255),
    name VARCHAR(100) NOT NULL,
    role TEXT CHECK (role IN ('admin', 'staff', 'participant', 'viewer')) DEFAULT 'participant',
    phone VARCHAR(20),
    organization VARCHAR(100),
    position VARCHAR(50),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    is_active BOOLEAN DEFAULT TRUE
);

-- 예산 집행 관리
CREATE TABLE IF NOT EXISTS bf.budget_executions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    subcategory_id VARCHAR(50) NOT NULL,
    subcategory_name VARCHAR(100) NOT NULL,
    category_name VARCHAR(100) NOT NULL,
    budget_item_id VARCHAR(50),
    budget_item_name VARCHAR(100) NOT NULL,
    type VARCHAR(50) NOT NULL,
    description TEXT NOT NULL,
    amount INTEGER NOT NULL,
    payment_method TEXT CHECK (payment_method IN ('카드', '계좌이체')) NOT NULL,
    execution_date DATE NOT NULL,
    recipient VARCHAR(100),
    status TEXT CHECK (status IN ('pending', 'approved', 'executed', 'completed')) DEFAULT 'pending',
    created_by UUID REFERENCES bf.users(id),
    approved_by UUID REFERENCES bf.users(id),
    approved_at TIMESTAMP WITH TIME ZONE,
    notes TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 증빙서류 관리
CREATE TABLE IF NOT EXISTS bf.documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_id UUID NOT NULL REFERENCES bf.budget_executions(id) ON DELETE CASCADE,
    document_name VARCHAR(255) NOT NULL,
    document_type TEXT CHECK (document_type IN ('required', 'optional')) DEFAULT 'required',
    file_path VARCHAR(500),
    file_name VARCHAR(255),
    file_size INTEGER,
    uploaded_by UUID REFERENCES bf.users(id),
    is_checked BOOLEAN DEFAULT FALSE,
    checked_by UUID REFERENCES bf.users(id),
    checked_at TIMESTAMP WITH TIME ZONE,
    notes TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 사업 일정 관리
CREATE TABLE IF NOT EXISTS bf.schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title VARCHAR(200) NOT NULL,
    description TEXT,
    category TEXT CHECK (category IN ('교육', '캠페인', '회의', '평가', '기타')) NOT NULL,
    subcategory VARCHAR(100),
    start_date DATE NOT NULL,
    end_date DATE,
    start_time TIME,
    end_time TIME,
    location VARCHAR(200),
    max_participants INTEGER,
    current_participants INTEGER DEFAULT 0,
    status TEXT CHECK (status IN ('planned', 'ongoing', 'completed', 'cancelled')) DEFAULT 'planned',
    responsible_person UUID REFERENCES bf.users(id),
    created_by UUID NOT NULL REFERENCES bf.users(id),
    is_public BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 참여자 관리 및 출석 체크
CREATE TABLE IF NOT EXISTS bf.participants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    schedule_id UUID NOT NULL REFERENCES bf.schedules(id) ON DELETE CASCADE,
    user_id UUID REFERENCES bf.users(id),
    name VARCHAR(100) NOT NULL,
    email VARCHAR(100),
    phone VARCHAR(20),
    organization VARCHAR(100),
    registration_type TEXT CHECK (registration_type IN ('internal', 'external')) DEFAULT 'external',
    status TEXT CHECK (status IN ('registered', 'confirmed', 'attended', 'absent', 'cancelled')) DEFAULT 'registered',
    attendance_time TIMESTAMP WITH TIME ZONE,
    feedback TEXT,
    rating INTEGER CHECK (rating >= 1 AND rating <= 5),
    registered_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 갤러리 관리 (사업 현장 사진, 결과물 등)
CREATE TABLE IF NOT EXISTS bf.galleries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title VARCHAR(200) NOT NULL,
    description TEXT,
    category TEXT CHECK (category IN ('현장사진', '결과물', '교육자료', '캠페인', '행사', '영수증', '기타')) NOT NULL,
    subcategory VARCHAR(100),
    image_path VARCHAR(500) NOT NULL,
    thumbnail_path VARCHAR(500),
    original_filename VARCHAR(255),
    file_size INTEGER,
    image_width INTEGER,
    image_height INTEGER,
    post_password VARCHAR(255),
    taken_date DATE,
    location VARCHAR(200),
    photographer VARCHAR(100),
    schedule_id UUID REFERENCES bf.schedules(id),
    execution_id UUID REFERENCES bf.budget_executions(id),
    uploaded_by UUID NOT NULL REFERENCES bf.users(id),
    is_public BOOLEAN DEFAULT TRUE,
    view_count INTEGER DEFAULT 0,
    tags JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 자료실 및 게시판
CREATE TABLE IF NOT EXISTS bf.boards (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    board_type TEXT CHECK (board_type IN ('notice', 'materials', 'report', 'free')) NOT NULL,
    title VARCHAR(300) NOT NULL,
    content TEXT NOT NULL,
    post_password VARCHAR(255),
    category VARCHAR(100),
    subcategory VARCHAR(100),
    author_id UUID NOT NULL REFERENCES bf.users(id),
    is_pinned BOOLEAN DEFAULT FALSE,
    is_public BOOLEAN DEFAULT TRUE,
    view_count INTEGER DEFAULT 0,
    download_count INTEGER DEFAULT 0,
    status TEXT CHECK (status IN ('draft', 'published', 'archived')) DEFAULT 'published',
    published_at TIMESTAMP WITH TIME ZONE,
    tags JSONB,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 첨부파일 관리
CREATE TABLE IF NOT EXISTS bf.attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    board_id UUID REFERENCES bf.boards(id) ON DELETE CASCADE,
    gallery_id UUID REFERENCES bf.galleries(id) ON DELETE CASCADE,
    execution_id UUID REFERENCES bf.budget_executions(id) ON DELETE CASCADE,
    file_path VARCHAR(500) NOT NULL,
    original_filename VARCHAR(255) NOT NULL,
    file_size INTEGER NOT NULL,
    file_type VARCHAR(50) NOT NULL,
    uploaded_by UUID NOT NULL REFERENCES bf.users(id),
    download_count INTEGER DEFAULT 0,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 댓글 시스템
CREATE TABLE IF NOT EXISTS bf.comments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_type TEXT NOT NULL CHECK (parent_type IN ('board','gallery')),
    parent_id UUID NOT NULL,
    author_id UUID NOT NULL REFERENCES bf.users(id),
    content TEXT NOT NULL,
    is_deleted BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 시스템 로그 및 활동 기록
CREATE TABLE IF NOT EXISTS bf.activity_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES bf.users(id),
    user_name TEXT,
    action TEXT NOT NULL,
    target_type VARCHAR(50),
    target_id UUID,
    details TEXT,
    ip_address INET,
    user_agent TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 시스템 설정
CREATE TABLE IF NOT EXISTS bf.system_settings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    setting_key VARCHAR(100) UNIQUE NOT NULL,
    setting_value TEXT,
    description VARCHAR(500),
    updated_by UUID REFERENCES bf.users(id),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);


-- Migration: projects table for multi-project support
-- Run in Supabase SQL Editor

-- 1. Create projects table
CREATE TABLE IF NOT EXISTS bf.projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(200) NOT NULL,
    organization VARCHAR(100) NOT NULL,
    year INTEGER NOT NULL,
    period VARCHAR(50),
    total_budget INTEGER NOT NULL,
    budget_data JSONB NOT NULL,
    config JSONB DEFAULT '{}',
    modules JSONB DEFAULT '["dashboard","budget","schedule","board","gallery","newsletter","guide"]',
    module_config JSONB DEFAULT '{}',
    is_active BOOLEAN DEFAULT false,
    created_by UUID REFERENCES bf.users(id),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
);

-- 2. RLS
ALTER TABLE bf.projects ENABLE ROW LEVEL SECURITY;

CREATE POLICY "projects_select" ON bf.projects FOR SELECT USING (true);
CREATE POLICY "projects_insert" ON bf.projects FOR INSERT WITH CHECK (true);
CREATE POLICY "projects_update" ON bf.projects FOR UPDATE USING (true);
CREATE POLICY "projects_delete" ON bf.projects FOR DELETE USING (true);

-- 3. Index
CREATE INDEX IF NOT EXISTS idx_projects_active ON bf.projects (is_active) WHERE is_active = true;
CREATE INDEX IF NOT EXISTS idx_projects_year ON bf.projects (year DESC);

-- ============================================================
-- 수급자 프로필 & 기관 정보 사전등록 마이그레이션
-- 실행 순서: Supabase SQL Editor에서 전체 선택 후 실행
-- ============================================================

-- 1. recipients 테이블 생성
CREATE TABLE IF NOT EXISTS bf.recipients (
    id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name       text NOT NULL,
    birth_date text,          -- 자유 형식 (예: 850101 또는 1985-01-01)
    address    text,
    phone      text,
    notes      text,
    is_active  boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE bf.recipients ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "recipients_select" ON bf.recipients;
CREATE POLICY "recipients_select" ON bf.recipients
    FOR SELECT USING (true);

DROP POLICY IF EXISTS "recipients_insert" ON bf.recipients;
CREATE POLICY "recipients_insert" ON bf.recipients
    FOR INSERT WITH CHECK (true);

DROP POLICY IF EXISTS "recipients_update" ON bf.recipients;
CREATE POLICY "recipients_update" ON bf.recipients
    FOR UPDATE USING (true) WITH CHECK (true);

-- 2. system_settings INSERT 정책 추가 (upsert 신규 행 삽입 허용)
DROP POLICY IF EXISTS "Public insert access for system_settings" ON bf.system_settings;
CREATE POLICY "Public insert access for system_settings" ON bf.system_settings
    FOR INSERT WITH CHECK (true);

-- 3. 기관 정보용 system_settings 초기 삽입 (있으면 무시)
INSERT INTO bf.system_settings (setting_key, setting_value, description) VALUES
    ('org_representative',      '', '대표자명'),
    ('org_address',             '', '기관주소'),
    ('org_registration_number', '', '사업자등록번호(고유번호)')
ON CONFLICT (setting_key) DO NOTHING;

-- Migration: schools + school_textbooks tables
-- Run in Supabase SQL Editor after supabase-schema-safe.sql

-- Schools table
CREATE TABLE IF NOT EXISTS bf.schools (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    -- NEIS API auto-fill fields
    name TEXT NOT NULL,
    short_name TEXT,
    address TEXT,
    phone TEXT,
    fax TEXT,
    website TEXT,
    education_office TEXT,
    neis_code TEXT,
    neis_office_code TEXT,
    foundation_type TEXT,
    coeducation TEXT,
    founded_date TEXT,
    -- Manual input fields
    principal TEXT,
    contact_teacher TEXT,
    contact_teacher_phone TEXT,
    contact_teacher_email TEXT,
    departments TEXT[] DEFAULT '{}',
    student_count INTEGER DEFAULT 0,
    student_count_by_grade JSONB DEFAULT '{}',
    notice_url TEXT,
    memo TEXT,
    status TEXT DEFAULT 'active' CHECK (status IN ('active', 'inactive')),
    partnership_date DATE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- School textbooks table
CREATE TABLE IF NOT EXISTS bf.school_textbooks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    school_id UUID REFERENCES bf.schools(id) ON DELETE CASCADE,
    textbook_name TEXT NOT NULL,
    subject TEXT,
    publisher TEXT,
    year INTEGER,
    is_safety_related BOOLEAN DEFAULT false,
    our_textbook BOOLEAN DEFAULT false,
    distribution_status TEXT DEFAULT 'planned' CHECK (distribution_status IN ('planned', 'distributed', 'in_use')),
    quantity INTEGER DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_schools_status ON bf.schools(status);
CREATE INDEX IF NOT EXISTS idx_schools_neis_code ON bf.schools(neis_code);
CREATE INDEX IF NOT EXISTS idx_textbooks_school_id ON bf.school_textbooks(school_id);

-- RLS
ALTER TABLE bf.schools ENABLE ROW LEVEL SECURITY;
ALTER TABLE bf.school_textbooks ENABLE ROW LEVEL SECURITY;

CREATE POLICY "schools_select" ON bf.schools FOR SELECT USING (true);
CREATE POLICY "schools_insert" ON bf.schools FOR INSERT WITH CHECK (true);
CREATE POLICY "schools_update" ON bf.schools FOR UPDATE USING (true);
CREATE POLICY "schools_delete" ON bf.schools FOR DELETE USING (true);

CREATE POLICY "textbooks_select" ON bf.school_textbooks FOR SELECT USING (true);
CREATE POLICY "textbooks_insert" ON bf.school_textbooks FOR INSERT WITH CHECK (true);
CREATE POLICY "textbooks_update" ON bf.school_textbooks FOR UPDATE USING (true);
CREATE POLICY "textbooks_delete" ON bf.school_textbooks FOR DELETE USING (true);

-- ============================================================
-- 뉴스레터 저장·불러오기 마이그레이션 (bf.newsletters)
-- 실행 순서: Supabase SQL Editor에서 전체 선택 후 실행
-- 주의: bf 스키마 전환(014b8bb) 이후 — bf 스키마에 생성
-- ============================================================

-- 1. newsletters 테이블 생성
CREATE TABLE IF NOT EXISTS bf.newsletters (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id   uuid REFERENCES bf.projects(id) ON DELETE SET NULL,
    title        text NOT NULL DEFAULT '',
    issue_number text DEFAULT '',
    template     text NOT NULL DEFAULT 'modern',
    config       jsonb NOT NULL DEFAULT '{}',   -- newsletterConfig 전체 + custom(색상/폰트)
    sections     jsonb NOT NULL DEFAULT '[]',   -- orderedSections 스냅샷 (items 포함)
    assets       jsonb NOT NULL DEFAULT '{}',   -- boardImageUrls, rewrittenContents, galleryThumbUrls, itemLinks, editedItems
    selection    jsonb NOT NULL DEFAULT '{}',   -- { scheduleIds:[], boardIds:[], galleryIds:[] } — Step 1 복원용
    status       text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- 2. RLS (기존 테이블과 동일한 공개 정책 패턴)
ALTER TABLE bf.newsletters ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "newsletters_select" ON bf.newsletters;
CREATE POLICY "newsletters_select" ON bf.newsletters
    FOR SELECT USING (true);

DROP POLICY IF EXISTS "newsletters_insert" ON bf.newsletters;
CREATE POLICY "newsletters_insert" ON bf.newsletters
    FOR INSERT WITH CHECK (true);

DROP POLICY IF EXISTS "newsletters_update" ON bf.newsletters;
CREATE POLICY "newsletters_update" ON bf.newsletters
    FOR UPDATE USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "newsletters_delete" ON bf.newsletters;
CREATE POLICY "newsletters_delete" ON bf.newsletters
    FOR DELETE USING (true);

-- 3. 인덱스
CREATE INDEX IF NOT EXISTS idx_newsletters_updated ON bf.newsletters (updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_newsletters_project ON bf.newsletters (project_id);

-- ============================================================
-- 거래처(이체대상) → 예산항목 자동배정 규칙 (F-15)
-- 실행 순서: Supabase SQL Editor에서 전체 선택 후 실행
-- 주의: bf 스키마 전환(014b8bb) 이후 — bf 스키마에 생성
-- 개인정보 없음: 이름(정규화)·사업자번호만 저장
-- 요구: PostgreSQL 15+ (UNIQUE NULLS NOT DISTINCT). 버전 확인: SELECT version();
-- ============================================================

-- 1. payee_budget_rules 테이블 생성
CREATE TABLE IF NOT EXISTS bf.payee_budget_rules (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id      uuid REFERENCES bf.projects(id) ON DELETE CASCADE,
    match_type      text NOT NULL CHECK (match_type IN ('biz_no', 'exact', 'contains')),
    pattern         text NOT NULL,              -- biz_no: 숫자 10자리 / exact·contains: normalizePayee() 결과
    display_name    text NOT NULL DEFAULT '',   -- 화면 표시용 원래 표기 (예: "(주)한빛인쇄")
    subcategory_id  text NOT NULL,
    budget_item_id  text NOT NULL,
    payment_method  text CHECK (payment_method IN ('카드', '계좌이체')),  -- NULL = 증빙에서 온 값 유지
    notes           text DEFAULT '',
    is_active       boolean NOT NULL DEFAULT true,
    hit_count       integer NOT NULL DEFAULT 0,
    last_used_at    timestamptz,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT payee_rules_pattern_len CHECK (char_length(pattern) >= 2),
    -- project_id NULL(하드코딩 예산 환경)끼리도 중복 금지 → NULLS NOT DISTINCT (PostgreSQL 15+)
    CONSTRAINT payee_rules_uniq UNIQUE NULLS NOT DISTINCT (project_id, match_type, pattern)
);

-- 2. RLS (기존 테이블과 동일한 공개 정책 패턴)
ALTER TABLE bf.payee_budget_rules ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "payee_budget_rules_select" ON bf.payee_budget_rules;
CREATE POLICY "payee_budget_rules_select" ON bf.payee_budget_rules
    FOR SELECT USING (true);

DROP POLICY IF EXISTS "payee_budget_rules_insert" ON bf.payee_budget_rules;
CREATE POLICY "payee_budget_rules_insert" ON bf.payee_budget_rules
    FOR INSERT WITH CHECK (true);

DROP POLICY IF EXISTS "payee_budget_rules_update" ON bf.payee_budget_rules;
CREATE POLICY "payee_budget_rules_update" ON bf.payee_budget_rules
    FOR UPDATE USING (true) WITH CHECK (true);

DROP POLICY IF EXISTS "payee_budget_rules_delete" ON bf.payee_budget_rules;
CREATE POLICY "payee_budget_rules_delete" ON bf.payee_budget_rules
    FOR DELETE USING (true);

-- 3. 인덱스
CREATE INDEX IF NOT EXISTS idx_payee_rules_project ON bf.payee_budget_rules (project_id);

-- 4. 권한 (bf 스키마 기본 권한이 없는 환경 대비 — 이미 있으면 무해)
GRANT SELECT, INSERT, UPDATE, DELETE ON bf.payee_budget_rules TO anon, authenticated;

ALTER TABLE bf.budget_executions ADD COLUMN project_id uuid REFERENCES bf.projects(id);
GRANT ALL ON ALL TABLES IN SCHEMA bf TO service_role;
GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA bf TO anon,authenticated;
DO $$ DECLARE t text; BEGIN
FOR t IN SELECT tablename FROM pg_tables WHERE schemaname='bf' LOOP
EXECUTE format('ALTER TABLE bf.%I ENABLE ROW LEVEL SECURITY',t);
EXECUTE format('CREATE POLICY baseline_allow_all ON bf.%I FOR ALL USING (true) WITH CHECK (true)',t);
END LOOP; END $$;

INSERT INTO bf.users(id,username,email,name,role,is_active) VALUES ('10000000-0000-0000-0000-000000000001','admin','admin@example.test','가상 admin','admin',true);
INSERT INTO bf.users(id,username,email,name,role,is_active) VALUES ('10000000-0000-0000-0000-000000000002','staff','staff@example.test','가상 staff','staff',true);
INSERT INTO bf.users(id,username,email,name,role,is_active) VALUES ('10000000-0000-0000-0000-000000000003','viewer','viewer@example.test','가상 viewer','viewer',true);
INSERT INTO bf.users(id,username,email,name,role,is_active) VALUES ('10000000-0000-0000-0000-000000000004','participant','participant@example.test','가상 participant','participant',true);
INSERT INTO bf.projects(id,name,organization,year,total_budget,budget_data,is_active) VALUES ('20000000-0000-0000-0000-000000000001','가상 사업 1','테스트 단체',2026,70000000,'{}',true);
INSERT INTO bf.projects(id,name,organization,year,total_budget,budget_data,is_active) VALUES ('20000000-0000-0000-0000-000000000002','가상 사업 2','테스트 단체',2027,70000000,'{}',false);
INSERT INTO bf.budget_executions(id,project_id,subcategory_id,subcategory_name,category_name,budget_item_name,type,description,amount,payment_method,execution_date,recipient,created_by) VALUES ('30000000-0000-0000-0000-000000000001','20000000-0000-0000-0000-000000000001','sub-a','소분류','사업비','교육','교육','가상 민감 원문',12000,'계좌이체','2026-06-30','가상 수취인','10000000-0000-0000-0000-000000000002');
INSERT INTO bf.budget_executions(id,project_id,subcategory_id,subcategory_name,category_name,budget_item_name,type,description,amount,payment_method,execution_date,recipient,created_by) VALUES ('30000000-0000-0000-0000-000000000002','20000000-0000-0000-0000-000000000002','sub-a','소분류','사업비','교육','교육','가상 민감 원문',34000,'계좌이체','2026-06-30','가상 수취인','10000000-0000-0000-0000-000000000001');
INSERT INTO bf.budget_executions(id,project_id,subcategory_id,subcategory_name,category_name,budget_item_name,type,description,amount,payment_method,execution_date,recipient,created_by) VALUES ('30000000-0000-0000-0000-000000000003',NULL,'sub-a','소분류','사업비','교육','교육','가상 민감 원문',56000,'계좌이체','2026-06-30','가상 수취인','10000000-0000-0000-0000-000000000001');
INSERT INTO bf.documents(id,execution_id,document_name,file_path) VALUES ('40000000-0000-0000-0000-000000000001','30000000-0000-0000-0000-000000000001','가상 증빙','execution/30000000-0000-0000-0000-000000000001/test.txt');
INSERT INTO storage.buckets(id,name,public) VALUES ('attachments','attachments',true);
-- Another app sharing the project keeps public month-folder originals in attachments with its own policies.
CREATE POLICY other_app_attachments_read ON storage.objects FOR SELECT USING(bucket_id='attachments');
CREATE POLICY other_app_attachments_delete ON storage.objects FOR DELETE USING(bucket_id='attachments' AND auth.role()='authenticated');
CREATE POLICY other_app_attachments_insert ON storage.objects FOR INSERT WITH CHECK(bucket_id='attachments' AND auth.role()='authenticated');
CREATE POLICY other_app_attachments_update ON storage.objects FOR UPDATE USING(bucket_id='attachments' AND auth.role()='authenticated');
INSERT INTO storage.buckets(id,name,public) VALUES ('other-app-files','other-app-files',true);
CREATE POLICY other_app_files_insert ON storage.objects FOR INSERT TO authenticated WITH CHECK(bucket_id='other-app-files');
-- A known old app copy and an unrelated app sharing public must be distinguished.
CREATE TABLE public.users (LIKE bf.users INCLUDING ALL);
INSERT INTO public.users SELECT * FROM bf.users;
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
CREATE POLICY old_public_allow ON public.users FOR ALL USING(true) WITH CHECK(true);
CREATE TABLE public.other_app(id integer PRIMARY KEY);
INSERT INTO public.other_app VALUES(1);
GRANT SELECT ON public.users,public.other_app TO anon,authenticated;
GRANT SELECT(password_hash) ON bf.users TO authenticated;
